"""The ml command line: describe, ls, edit (plan), apply, undo.

Every subcommand takes --user and prints a JSON envelope {ok, command, data}.
Set ML_TOKEN to an API key to limit a call to its scopes; every call is logged.
Exit codes: 0 ok, 3 not found, 5 denied, 6 conflict, 8 needs --yes, 10 invalid.
"""

import json
import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apikeys import access
from apikeys.models import AccessLog
from ledger import plans
from ledger.models import Plan

CONTRACT = {
    "commands": {
        "describe": "Print this contract.",
        "ls": "ml ls --user U --select 'kind=game status=Planning'",
        "edit": "ml edit --user U --select '...' --set status=Backlog: makes a plan",
        "apply": "ml apply --user U PLAN_ID [--yes]: one transaction",
        "undo": "ml undo --user U PLAN_ID: restores the old values",
        "audit": "ml audit --user U: the last 50 ml and MCP calls",
    },
    "selector": ["kind=", "status=", "title~", "rating>=", "rating<=", "rating="],
    "settable": list(plans.FIELDS),
    "batch_limit": plans.LIMIT,
    "exit_codes": {
        "0": "ok",
        "3": "not found",
        "5": "denied",
        "6": "conflict",
        "8": "needs --yes",
        "10": "invalid",
    },
}


class Command(BaseCommand):
    """Plan and apply bulk edits with a JSON envelope."""

    help = "Bulk edits with a preview: describe, ls, edit, apply, undo."

    def add_arguments(self, parser):
        """Add the subcommand and its options."""
        parser.add_argument("action", choices=list(CONTRACT["commands"]))
        parser.add_argument("plan_id", nargs="?")
        parser.add_argument("--user")
        parser.add_argument("--select", default="")
        parser.add_argument("--set", action="append", default=[])
        parser.add_argument("--yes", action="store_true")

    def _out(self, action, data, *, ok=True):
        self.stdout.write(json.dumps({"ok": ok, "command": action, "data": data}))

    def handle(self, *args, **o):  # noqa: ARG002
        """Run one subcommand."""
        action = o["action"]
        if action == "describe":
            return self._out(action, CONTRACT)
        user = get_user_model().objects.filter(username=o["user"]).first()
        if user is None:
            return self._fail(action, "User not found", 3)
        key = None
        try:
            key = access.resolve(user, os.environ.get(access.TOKEN_ENV))
            writes = action in ("edit", "apply", "undo")
            access.check(key, access.WRITE if writes else access.READ)
            self._run(action, user, o)
        except access.AccessError as e:
            access.record(user, key, "ml", action, ok=False, detail=str(e))
            self._fail(action, str(e), 5)
        except plans.PlanError as e:
            access.record(user, key, "ml", action, ok=False, detail=str(e))
            self._fail(action, str(e), e.code)
        else:
            detail = o["plan_id"] or o["select"]
            access.record(user, key, "ml", action, ok=True, detail=detail)
        return None

    def _fail(self, action, message, code):
        self._out(action, {"error": message}, ok=False)
        raise CommandError(message, returncode=code)

    def _plan(self, user, plan_id):
        plan = Plan.objects.filter(user=user, pk=plan_id or 0).first()
        if plan is None:
            msg = "Plan not found"
            raise plans.PlanError(msg, 3)
        return plan

    def _run(self, action, user, o):
        if action == "audit":
            self._out(
                action,
                [
                    [
                        r.created_at.isoformat(),
                        r.surface,
                        r.action,
                        r.key.key_id if r.key else None,
                        r.ok,
                        r.detail,
                    ]
                    for r in AccessLog.objects.filter(user=user).select_related("key")[
                        :50
                    ]
                ],
            )
        elif action == "ls":
            rows = plans.select(user, o["select"])
            self._out(
                action,
                [
                    {
                        "id": r.work_id,
                        "title": r.work.title,
                        "kind": r.work.kind,
                        "status": r.status,
                    }
                    for r in rows
                ],
            )
        elif action == "edit":
            plan = plans.make_plan(user, o["select"], plans.parse_assignments(o["set"]))
            self._out(action, {"plan_id": plan.id, "changes": plan.changes})
        elif action == "apply":
            plan = plans.apply_plan(self._plan(user, o["plan_id"]), confirmed=o["yes"])
            self._out(action, {"plan_id": plan.id, "applied": len(plan.changes)})
        else:
            plan = plans.undo_plan(self._plan(user, o["plan_id"]))
            self._out(action, {"plan_id": plan.id, "restored": len(plan.changes)})
