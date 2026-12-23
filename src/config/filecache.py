"""A file cache for single-container installs without Redis (REDIS_URL="")."""

import pickle
import time
from pathlib import Path

from django.core.cache.backends.filebased import FileBasedCache


class FileCache(FileBasedCache):
    """Django's file cache plus the two django-redis calls this app uses."""

    def ttl(self, key, version=None):
        """Return seconds left, 0 when missing, None when it never expires."""
        try:
            with Path(self._key_to_file(key, version)).open("rb") as handle:
                # the same file Django itself unpickles on every get
                expiry = pickle.load(handle)  # noqa: S301
        except FileNotFoundError:
            return 0
        return None if expiry is None else max(0, int(expiry - time.time()))

    def delete_pattern(self, _pattern):
        """Clear everything: file names are hashes, so patterns cannot match."""
        count = len(self._list_cache_files())
        self.clear()
        return count
