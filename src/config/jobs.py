"""In-process background jobs, replacing Celery's worker, beat and broker.

One worker thread runs queued jobs and one scheduler thread fires due
PeriodicTask rows, both inside the gunicorn worker, so no second Python
process and no Redis broker are needed. Job status is still written to
django_celery_results.TaskResult and schedules still live in
django_celery_beat.PeriodicTask, so the pages that read them are unchanged.

ponytail: one queue, one worker thread, no retries, no time limit, jobs in
flight are lost on restart (marked FAILURE at the next start). Move to a
separate process if a job ever needs to outlive the web worker.
"""

import fcntl
import importlib
import json
import logging
import queue
import threading
import time
import traceback
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

logger = logging.getLogger(__name__)

SCHEDULER_TICK = 30  # seconds between checks for due periodic tasks
CLEANUP_JOB = "celery.backend_cleanup"  # name of the row django_celery_results adds

_registry = {}
_queue = queue.Queue()
_start_lock = threading.Lock()
_worker_started = False
_lock_file = None


def _short(value, limit=100):
    """Shorten long strings so a stored repr keeps its keys readable."""
    if isinstance(value, (str, bytes)) and len(value) > limit:
        return f"<{len(value)} chars>"
    return value


def _repr(args, kwargs):
    """Return reprs of args and kwargs in the form TaskResult filters expect."""
    return (
        repr(tuple(_short(a) for a in args)),
        repr({k: _short(v) for k, v in kwargs.items()}),
    )


def _record(task_id, name, status, args=(), kwargs=None, *, result=None, tb=None):
    """Create or update the TaskResult row for a job."""
    from django_celery_results.models import TaskResult  # noqa: PLC0415

    defaults = {"status": status, "task_name": name}
    if status == "PENDING":
        defaults["task_args"], defaults["task_kwargs"] = _repr(args, kwargs or {})
    if result is not None:
        defaults["result"] = result
    if tb is not None:
        defaults["traceback"] = tb
    TaskResult.objects.update_or_create(
        task_id=task_id,
        defaults={
            "content_type": "application/json",
            "content_encoding": "utf-8",
            **defaults,
        },
    )


def _run(task_id, job, args, kwargs):
    """Run one job and store its outcome."""
    close_old_connections()
    try:
        _record(task_id, job.name, "STARTED")
        try:
            from integrations import provider_keys  # noqa: PLC0415

            provider_keys.apply()
            result = job.fn(*args, **kwargs)
        except Exception as exc:
            logger.exception("Job %s failed", job.name)
            failure = {
                "exc_type": type(exc).__name__,
                "exc_message": [str(a) for a in exc.args] or [str(exc)],
            }
            _record(
                task_id,
                job.name,
                "FAILURE",
                result=json.dumps(failure),
                tb=traceback.format_exc(),
            )
        else:
            _record(
                task_id, job.name, "SUCCESS", result=json.dumps(result, default=str)
            )
    except Exception:
        logger.exception("Could not store the result of job %s", job.name)
    finally:
        close_old_connections()


def _worker_loop():
    while True:
        _run(*_queue.get())


def _ensure_worker():
    global _worker_started  # noqa: PLW0603
    with _start_lock:
        if not _worker_started:
            threading.Thread(
                target=_worker_loop, name="jobs-worker", daemon=True
            ).start()
            _worker_started = True


class Job:
    """A function that can run now, or later on the worker thread."""

    def __init__(self, fn, name):
        """Wrap fn under the given job name."""
        self.fn = fn
        self.name = name
        self.__doc__ = fn.__doc__
        self.__name__ = fn.__name__

    def __call__(self, *args, **kwargs):
        """Run the function directly, in the calling thread."""
        return self.fn(*args, **kwargs)

    def delay(self, *args, **kwargs):
        """Queue the job. With JOBS_EAGER (tests) it runs inline instead."""
        if getattr(settings, "JOBS_EAGER", False):
            try:
                return self.fn(*args, **kwargs)
            except Exception:
                logger.exception("Job %s failed", self.name)
                return None
        task_id = str(uuid.uuid4())
        _record(task_id, self.name, "PENDING", args, kwargs)
        _ensure_worker()
        _queue.put((task_id, self, args, kwargs))
        return task_id

    def apply_async(self, args=(), kwargs=None):
        """Celery-style spelling of delay."""
        return self.delay(*args, **(kwargs or {}))


def shared_task(name=None):
    """Register a function as a job under a stable name."""

    def decorator(fn):
        job = Job(fn, name or f"{fn.__module__}.{fn.__name__}")
        _registry[job.name] = job
        return job

    return decorator


@shared_task(name=CLEANUP_JOB)
def cleanup_task_results():
    """Delete stored job results older than the retention window."""
    from django_celery_results.models import TaskResult  # noqa: PLC0415

    cutoff = timezone.now() - timedelta(seconds=settings.JOBS_RESULT_EXPIRES)
    return TaskResult.objects.filter(date_done__lt=cutoff).delete()[0]


def _optional_schedule():
    """Return the optional jobs whose settings all have a value right now."""
    return {
        name: {"task": task, "schedule": every}
        for name, (needs, task, every) in settings.OPTIONAL_JOBS.items()
        if all(getattr(settings, need) for need in needs)
    }


def _refresh_keys(scheduled):
    """Apply provider keys and follow the optional jobs they switch on or off."""
    from django_celery_beat.models import PeriodicTask  # noqa: PLC0415

    from integrations import provider_keys  # noqa: PLC0415

    provider_keys.apply()
    wanted = set(_optional_schedule())
    if wanted != scheduled:
        _sync_static_schedule()
        PeriodicTask.objects.filter(name__in=scheduled - wanted).update(enabled=False)
    return wanted


def _sync_static_schedule():
    """Make sure the built-in schedule exists as PeriodicTask rows."""
    from django_celery_beat.models import (  # noqa: PLC0415
        CrontabSchedule,
        IntervalSchedule,
        PeriodicTask,
    )

    for name, entry in {**settings.JOBS_SCHEDULE, **_optional_schedule()}.items():
        schedule = entry["schedule"]
        if isinstance(schedule, (int, float)):
            interval, _ = IntervalSchedule.objects.get_or_create(
                every=int(schedule),
                period=IntervalSchedule.SECONDS,
            )
            fields = {"interval": interval, "crontab": None}
        else:
            c = CrontabSchedule.from_schedule(schedule)
            crontab, _ = CrontabSchedule.objects.get_or_create(
                minute=c.minute,
                hour=c.hour,
                day_of_week=c.day_of_week,
                day_of_month=c.day_of_month,
                month_of_year=c.month_of_year,
                timezone=c.timezone,
            )
            fields = {"crontab": crontab, "interval": None}
        PeriodicTask.objects.update_or_create(
            name=name,
            defaults={"task": entry["task"], "enabled": True, **fields},
        )


def _fire_due(started_at):
    """Queue every enabled periodic task whose schedule says it is due."""
    from django_celery_beat.models import PeriodicTask  # noqa: PLC0415

    now = timezone.now()
    for pt in PeriodicTask.objects.filter(enabled=True):
        job = _registry.get(pt.task)
        if job is None:
            continue
        due, _ = pt.schedule.is_due(pt.last_run_at or started_at)
        if not due:
            continue
        try:
            job.delay(*json.loads(pt.args or "[]"), **json.loads(pt.kwargs or "{}"))
        except Exception:
            logger.exception("Could not queue periodic task %s", pt.name)
        PeriodicTask.objects.filter(pk=pt.pk).update(
            last_run_at=now,
            total_run_count=pt.total_run_count + 1,
        )


def _scheduler_loop():
    from django.db import connection  # noqa: PLC0415

    started_at = timezone.now()
    _sync_static_schedule()
    scheduled = set(_optional_schedule())
    while True:
        time.sleep(SCHEDULER_TICK)
        try:
            scheduled = _refresh_keys(scheduled)
            _fire_due(started_at)
        except Exception:
            logger.exception("Scheduler pass failed")
        finally:
            connection.close()


def _recover_interrupted():
    """Jobs left PENDING or STARTED by a restart can never finish: fail them."""
    from django_celery_results.models import TaskResult  # noqa: PLC0415

    TaskResult.objects.filter(status__in=["PENDING", "STARTED"]).update(
        status="FAILURE",
        result=json.dumps(
            {"exc_type": "Interrupted", "exc_message": ["Interrupted by a restart."]},
        ),
    )


def start():
    """Start the worker and scheduler threads in this process.

    Called once per gunicorn worker. Only the process that takes the file lock
    runs the scheduler and the recovery step, so extra workers stay safe.
    """
    global _lock_file  # noqa: PLW0603
    # Importing the task modules is what registers the job names.
    for module in (
        "app.tasks",
        "events.tasks",
        "integrations.tasks",
        "ownership.tasks",
        "relations.tasks",
        "ledger.tasks",
        "listens.tasks",
        "sports.tasks",
        "social.tasks",
    ):
        importlib.import_module(module)
    _ensure_worker()
    _lock_file = open(settings.JOBS_LOCK_FILE, "w")  # noqa: SIM115, PTH123
    try:
        fcntl.flock(_lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return
    _recover_interrupted()
    threading.Thread(target=_scheduler_loop, name="jobs-scheduler", daemon=True).start()
