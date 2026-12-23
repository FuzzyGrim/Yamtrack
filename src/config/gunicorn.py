import gc

bind = "localhost:23847"
preload_app = True
timeout = 200
# No max_requests recycling: background jobs run on threads inside this worker
# and a recycle would kill them mid-run.
max_requests = 0

accesslog = "-"
errorlog = "-"


def on_starting(server):  # noqa: ARG001
    """Keep calendar feed keys out of the access and error logs."""
    import logging  # noqa: PLC0415

    from apikeys.redact import RedactKeys  # noqa: PLC0415

    for name in ("gunicorn.access", "gunicorn.error"):
        logging.getLogger(name).addFilter(RedactKeys())


def post_fork(server, worker):  # noqa: ARG001
    """Start the background job threads in the worker process."""
    from config import jobs  # noqa: PLC0415

    jobs.start()


def pre_fork(server, worker):  # noqa: ARG001
    """Freeze preloaded objects so the forked worker keeps sharing their memory."""
    gc.freeze()
