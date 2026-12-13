import json

from django.test import TestCase, override_settings
from django_celery_results.models import TaskResult

from config import jobs


@jobs.shared_task(name="Test add")
def add(a, b):
    """Add two numbers."""
    return a + b


@jobs.shared_task(name="Test fail")
def fail():
    """Raise an error."""
    msg = "boom"
    raise ValueError(msg)


class JobsTests(TestCase):
    """Tests for the in-process job runner."""

    def test_registered_and_callable(self):
        """A job is registered by name and still callable directly."""
        self.assertIs(jobs._registry["Test add"], add)
        self.assertEqual(add(1, 2), 3)

    @override_settings(JOBS_EAGER=True)
    def test_eager_delay_runs_inline(self):
        """With JOBS_EAGER, delay runs the function in the caller."""
        self.assertEqual(add.delay(2, 3), 5)

    def test_run_stores_success(self):
        """A finished job leaves a SUCCESS TaskResult with a JSON result."""
        jobs._record("t1", "Test add", "PENDING", (1,), {"user_id": 7, "x": 1})
        jobs._run("t1", add, (1, 2), {})
        row = TaskResult.objects.get(task_id="t1")
        self.assertEqual(row.status, "SUCCESS")
        self.assertEqual(json.loads(row.result), 3)
        self.assertIn("'user_id': 7,", row.task_kwargs)

    def test_run_stores_failure(self):
        """A raising job leaves a FAILURE TaskResult with type, message, traceback."""
        jobs._record("t2", "Test fail", "PENDING")
        jobs._run("t2", fail, (), {})
        row = TaskResult.objects.get(task_id="t2")
        self.assertEqual(row.status, "FAILURE")
        result = json.loads(row.result)
        self.assertEqual(result["exc_type"], "ValueError")
        self.assertEqual(result["exc_message"], ["boom"])
        self.assertIn("ValueError", row.traceback)

    def test_recover_interrupted(self):
        """Jobs left PENDING or STARTED by a restart are marked FAILURE."""
        jobs._record("t3", "Test add", "STARTED")
        jobs._recover_interrupted()
        self.assertEqual(TaskResult.objects.get(task_id="t3").status, "FAILURE")
