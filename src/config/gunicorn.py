import gc

from gunicorn.glogging import Logger

bind = "localhost:23847"
preload_app = True
timeout = 200
max_requests = 500
max_requests_jitter = 10

accesslog = "-"
errorlog = "-"


class HealthCheckLogger(Logger):
    """Logger that leaves the health checks out of the access log."""

    def access(self, resp, req, environ, request_time):
        """Log the request unless it is a health check."""
        if environ.get("PATH_INFO") != "/health/":
            super().access(resp, req, environ, request_time)


logger_class = HealthCheckLogger


def pre_fork(server, worker):  # noqa: ARG001
    """Freeze preloaded objects so the forked worker keeps sharing their memory."""
    gc.freeze()
