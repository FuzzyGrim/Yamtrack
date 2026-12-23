"""Keep API keys out of logs: calendar feed keys travel in the URL."""

import logging
import re

KEY = re.compile(r"mlk_[0-9a-f]{8}_[A-Za-z0-9_-]+")


class RedactKeys(logging.Filter):
    """Replace any API key in a log message."""

    def filter(self, record):
        """Rewrite the record when its message carries a key; never drop it."""
        message = record.getMessage()
        if KEY.search(message):
            record.msg, record.args = KEY.sub("mlk_[redacted]", message), ()
        return True
