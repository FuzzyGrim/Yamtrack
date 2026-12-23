"""Gameplay: modes, Warframe profile, achievements, analyzer, page."""

from datetime import date
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from catalog.models import Kind, Work
from gameplay import achievements, analyzer, warframe
from gameplay.models import Achievement, PlayMode, RankSnapshot, Run

PROFILE = {
    "Results": [
        {
            "PlatformNames": ["Tenno" + chr(0xE005)],
            "PlayerLevel": 13,
            "Created": {"$date": {"$numberLong": "1617179951833"}},
            "Missions": [{"Tag": "SolNode1"}] * 3,
            "Affiliations": [{}] * 2,
        }
    ],
    "Stats": {"TimePlayedSec": 497372.5, "MissionsCompleted": 880},
}


class GameplayTests(TestCase):
    """Importers are idempotent; the page forms validate."""

    def setUp(self):
        """Create a user and a game."""
        self.user = get_user_model().objects.create_user("g", password="p")  # noqa: S106
        self.work = Work.objects.create(kind=Kind.GAME, title="Warframe")

    def test_hand_made_achievements(self):
        """Add, edit and delete by hand; an import of the same name leaves it alone."""
        self.client.force_login(self.user)
        post = {"work": self.work.pk, "name": "First", "unlocked_on": "2025-01-02"}
        self.client.post(reverse("gp_achievement_add"), post)
        row = Achievement.objects.get()
        achievements.achievements(self.user, self.work, [{"name": "First"}], "file")
        row.refresh_from_db()
        self.assertEqual((row.source, row.unlocked_at.year), ("manual", 2025))
        url = reverse("gp_achievement_edit", args=[row.pk])
        self.client.post(url, {"name": "Second", "image": "javascript:alert(1)"})
        self.assertEqual(Achievement.objects.get(pk=row.pk).name, "First")
        self.client.post(url, {"name": "Second"})
        self.assertEqual(Achievement.objects.get(pk=row.pk).name, "Second")
        other = get_user_model().objects.create_user("o", password="p")  # noqa: S106
        self.client.force_login(other)
        self.assertEqual(self.client.post(url, {"delete": "1"}).status_code, 404)
        self.client.force_login(self.user)
        imported = Achievement.objects.get(source="file")
        self.assertEqual(
            self.client.post(
                reverse("gp_achievement_edit", args=[imported.pk]), {"delete": "1"}
            ).status_code,
            404,
        )
        self.client.post(url, {"delete": "1"})
        self.assertFalse(Achievement.objects.filter(source="manual").exists())

    def test_warframe_profile(self):
        """Identity, mastery snapshot and totals are stored; repeat adds no copy."""
        day = date(2026, 12, 14)
        warframe.warframe(self.user, self.work, PROFILE, today=day)
        warframe.warframe(self.user, self.work, PROFILE, today=day)
        snap = RankSnapshot.objects.get()
        self.assertEqual((snap.identity.handle, snap.rank), ("Tenno", 13))
        run = Run.objects.get()
        self.assertEqual(str(run.hours), "138.2")
        self.assertEqual(run.summary["MissionsCompleted"], 880)
        warframe.warframe(self.user, self.work, PROFILE, today=date(2026, 12, 15))
        self.assertEqual(RankSnapshot.objects.count(), 2)
        with self.assertRaises(ValueError):
            warframe.warframe(self.user, self.work, {"Results": [{}]})

    def test_steam_and_retro_achievements(self):
        """Both services map to the same table and are safe to repeat."""
        steam = mock.Mock()
        steam.return_value.json.return_value = {
            "playerstats": {
                "success": True,
                "achievements": [
                    {
                        "apiname": "A",
                        "achieved": 1,
                        "unlocktime": 1700000000,
                        "name": "First",
                    },
                    {"apiname": "B", "achieved": 0, "unlocktime": 0, "name": "Second"},
                ],
            }
        }
        with override_settings(STEAM_API_KEY="k"):
            for _ in range(2):
                achievements.steam_achievements(self.user, self.work, 1, "7656", steam)
        self.assertEqual(Achievement.objects.filter(source="steam").count(), 2)
        self.assertEqual(Achievement.objects.exclude(unlocked_at=None).count(), 1)
        retro = mock.Mock()
        retro.return_value.json.return_value = {
            "NumDistinctPlayers": 100,
            "Achievements": {
                "9": {
                    "ID": 9,
                    "Title": "Easy",
                    "Points": 3,
                    "NumAwarded": 50,
                    "DateEarned": "2016-03-12 17:47:29",
                }
            },
        }
        achievements.retro_achievements(self.user, self.work, 1, "u", "k", retro)
        row = Achievement.objects.get(source="retroachievements")
        self.assertEqual((row.points, row.rarity), (3, 50.0))
        with override_settings(STEAM_API_KEY=""), self.assertRaises(ValueError):
            achievements.steam_achievements(self.user, self.work, 1, "7656", steam)

    def test_analyzer_summary_updates_in_place(self):
        """The same save updates its run instead of adding another."""
        analyzer.analyzer_summary(
            self.user, self.work, {"save": "a.sl2", "hours": 12.5}
        )
        analyzer.analyzer_summary(self.user, self.work, {"save": "a.sl2", "hours": 13})
        self.assertEqual(Run.objects.count(), 1)
        self.assertEqual(str(Run.objects.get().hours), "13.0")
        with self.assertRaises(ValueError):
            analyzer.run_analyzer(self.user, self.work, "a.sl2")

    def test_page_forms(self):
        """Modes validate per kind; the game page shows the section; imports work."""
        self.client.login(username="g", password="p")  # noqa: S106
        url = reverse("gp_mode", args=[self.work.id])
        self.client.post(
            url, {"kind": "story", "status": "Finished", "completion": "platinum"}
        )
        self.client.post(url, {"kind": "live", "status": "Playing"})
        self.assertEqual(PlayMode.objects.count(), 1)
        page = self.client.get(reverse("ml_work", args=[self.work.id]))
        self.assertContains(page, "How you play it")
        self.client.post(
            reverse("gp_import", args=[self.work.id]),
            {
                "what": "achievements",
                "file": SimpleUploadedFile("a.json", b'[{"name": "Hand made"}]'),
            },
        )
        self.assertEqual(Achievement.objects.count(), 1)
