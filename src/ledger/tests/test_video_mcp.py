"""Video links and the MCP server."""

import json

from django.contrib.auth import get_user_model
from django.test import TestCase

from catalog.models import ExternalId, Kind, Work
from ledger import mcp_rpc, video
from ledger.models import Progress
from relations.models import Relation

INFO = {
    "title": "A talk",
    "author_name": "Some Channel",
    "author_url": "https://www.youtube.com/@some",
    "thumbnail_url": "https://i.ytimg.com/x.jpg",
}


class VideoTests(TestCase):
    """Parsing and adding."""

    def test_ids(self):
        """Known link shapes give the id; others are refused."""
        for url in (
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ?t=3",
            "https://www.youtube.com/shorts/dQw4w9WgXcQ",
        ):
            self.assertEqual(video.video_id(url), "dQw4w9WgXcQ")
        for url in (
            "https://evil.example/watch?v=dQw4w9WgXcQ",
            "ftp://youtu.be/x",
            "https://youtu.be/short",
        ):
            with self.assertRaises(video.VideoError):
                video.video_id(url)

    def test_add_is_idempotent_and_links_channel(self):
        """One work, one channel container, planned, fetched once."""
        user = get_user_model().objects.create_user("v", password="x")  # noqa: S106
        calls = []

        def fetch(vid):
            calls.append(vid)
            return INFO

        url = "https://youtu.be/dQw4w9WgXcQ"
        one = video.add_video(user, url, fetch)
        two = video.add_video(user, url, fetch)
        self.assertEqual(one.id, two.id)
        self.assertEqual(calls, ["dQw4w9WgXcQ"])
        self.assertEqual(one.kind, Kind.VIDEO)
        channel = ExternalId.objects.get(namespace="youtube_channel").work
        self.assertTrue(
            Relation.objects.filter(
                from_work=channel, to_work=one, type="contains"
            ).exists()
        )
        self.assertEqual(Progress.objects.get(user=user, work=one).status, "Planning")
        self.assertEqual(Work.objects.count(), 2)


class McpTests(TestCase):
    """JSON-RPC behaviour and approval gating."""

    def setUp(self):
        """Create a user with one planned game."""
        self.user = get_user_model().objects.create_user("m", password="x")  # noqa: S106
        work = Work.objects.create(kind=Kind.GAME, title="Hades")
        Progress.objects.create(user=self.user, work=work, status="Planning")

    def rpc(self, method, params=None, rid=1):
        """Call the server and return the result object."""
        reply = mcp_rpc.handle(
            self.user,
            {"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}},
        )
        return reply.get("result", reply)

    def tool(self, name, args):
        """Call a tool and return (is_error, decoded text)."""
        res = self.rpc("tools/call", {"name": name, "arguments": args})
        text = res["content"][0]["text"]
        return res.get("isError", False), text if res.get("isError") else json.loads(
            text
        )

    def test_handshake_and_list(self):
        """Initialize and list the five tools; notifications get no reply."""
        self.assertEqual(self.rpc("initialize")["protocolVersion"], "2024-11-05")
        names = {t["name"] for t in self.rpc("tools/list")["tools"]}
        self.assertEqual(
            names,
            {"library_search", "work_get", "plan_create", "plan_apply", "plan_undo"},
        )
        self.assertIsNone(
            mcp_rpc.handle(self.user, {"method": "notifications/initialized"})
        )
        self.assertEqual(
            mcp_rpc.handle(self.user, {"id": 3, "method": "nope"})["error"]["code"],
            -32601,
        )

    def test_apply_needs_approval(self):
        """Preview writes nothing; apply refuses without approve; undo restores."""
        err, plan = self.tool(
            "plan_create", {"selector": "kind=game", "set": ["status=Backlog"]}
        )
        self.assertFalse(err)
        self.assertEqual(Progress.objects.get().status, "Planning")
        err, text = self.tool(
            "plan_apply", {"plan_id": plan["plan_id"], "approve": False}
        )
        self.assertTrue(err)
        self.assertIn("Approval", text)
        self.assertEqual(Progress.objects.get().status, "Planning")
        err, _ = self.tool("plan_apply", {"plan_id": plan["plan_id"], "approve": True})
        self.assertFalse(err)
        self.assertEqual(Progress.objects.get().status, "Backlog")
        self.tool("plan_undo", {"plan_id": plan["plan_id"], "approve": True})
        self.assertEqual(Progress.objects.get().status, "Planning")

    def test_other_users_plan_is_invisible(self):
        """A plan belongs to its user."""
        _, plan = self.tool("plan_create", {"selector": "", "set": ["status=Backlog"]})
        other = get_user_model().objects.create_user("n", password="x")  # noqa: S106
        reply = mcp_rpc.handle(
            other,
            {
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "plan_apply",
                    "arguments": {"plan_id": plan["plan_id"], "approve": True},
                },
            },
        )
        self.assertTrue(reply["result"]["isError"])
        self.assertEqual(Progress.objects.get().status, "Planning")
