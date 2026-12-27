import sys
from datetime import timedelta
from unittest import mock, skipIf

from django.test import SimpleTestCase

# gunicorn is not available on Windows
if sys.platform != "win32":
    from gunicorn.app.wsgiapp import run
    from gunicorn.config import Config

    from config import gunicorn as gunicorn_config


@skipIf(sys.platform == "win32", "gunicorn is not fully supported on Windows")
class GunicornConfigTests(SimpleTestCase):
    """Test Gunicorn configuration."""

    def test_config(self):
        """Test that the Gunicorn configuration file is valid."""
        argv = [
            "gunicorn",
            "--check-config",
            "--config",
            "python:config.gunicorn",
            "config.wsgi",
        ]
        mock_argv = mock.patch.object(sys, "argv", argv)

        with self.assertRaises(SystemExit) as cm, mock_argv:
            run()

        exit_code = cm.exception.args[0]
        self.assertEqual(exit_code, 0)

    def test_health_checks_not_in_access_log(self):
        """Test that only requests other than health checks are logged."""
        cfg = Config()
        cfg.set("accesslog", gunicorn_config.accesslog)
        cfg.set("logger_class", gunicorn_config.logger_class)
        logger = cfg.logger_class(cfg)
        response = mock.Mock(status="200 OK", sent=0, headers=[])
        request = mock.Mock(headers=[])

        with self.assertLogs(logger.access_log, "INFO") as cm:
            for path in ("/health/", "/accounts/login/"):
                environ = {
                    "REQUEST_METHOD": "GET",
                    "RAW_URI": path,
                    "PATH_INFO": path,
                    "SERVER_PROTOCOL": "HTTP/1.0",
                }
                logger.access(response, request, environ, timedelta())

        self.assertEqual(len(cm.output), 1)
        self.assertIn("GET /accounts/login/ HTTP/1.0", cm.output[0])
