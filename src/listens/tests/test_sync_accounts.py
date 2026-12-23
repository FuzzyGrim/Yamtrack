import sqlite3
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from listens import tasks
from listens.models import Listen


def navidrome_db(path):
    """Write a tiny Navidrome database with one play for each of two people."""
    db = sqlite3.connect(path)
    db.executescript(
        "CREATE TABLE media_file (id TEXT, mbz_recording_id TEXT, duration REAL,"
        " title TEXT, album TEXT, artist TEXT);"
        "CREATE TABLE user (id TEXT, user_name TEXT);"
        "CREATE TABLE scrobbles (media_file_id TEXT, user_id TEXT,"
        " submission_time INTEGER);"
        "INSERT INTO media_file VALUES ('1', '', 200, 'Song', '', 'A');"
        "INSERT INTO user VALUES ('u1', 'ann'), ('u2', 'bob');"
        "INSERT INTO scrobbles VALUES ('1', 'u1', 1000), ('1', 'u2', 5000);"
    )
    db.commit()
    db.close()


class SyncAccountTests(TestCase):
    """Each account gets its own Navidrome plays."""

    def test_plays_go_to_the_mapped_account(self):
        """Plays go to the mapped account."""
        users = get_user_model().objects
        first = users.create_user(username="one", password="p")  # noqa: S106
        second = users.create_user(username="two", password="p")  # noqa: S106
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "navidrome.db"
            navidrome_db(path)
            with override_settings(
                ML_NAVIDROME_DB=str(path), ML_NAVIDROME_USERS="ann:one,bob:two"
            ):
                tasks.sync_navidrome_job()

        self.assertEqual(Listen.objects.filter(user=first).count(), 1)
        self.assertEqual(Listen.objects.filter(user=second).count(), 1)
