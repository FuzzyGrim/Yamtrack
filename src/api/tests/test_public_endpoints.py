from types import SimpleNamespace
from unittest.mock import patch

from .base import YamtrackApiTestCase
from .helpers import check_health_structure, check_info_structure


class PublicEndpointsTests(YamtrackApiTestCase):
    """Verify public endpoints stay accessible without auth."""

    def test_health_endpoint(self):
        """Health endpoint test."""
        response = self.call_api("get", "api_health")

        self.assertIn(response.status_code, [200, 503])
        payload = response.json()
        check_health_structure(self, payload)

    @patch("api.views.system.HealthView._collect_health_results")
    def test_health_endpoint_failed_check_returns_service_unavailable(
        self,
        mock_results,
    ):
        """A failed health check should return 503 with the failed check."""

        async def results():
            return [
                SimpleNamespace(check="Database", error=None),
                SimpleNamespace(check="Cache", error=Exception("down")),
            ]

        mock_results.side_effect = results

        response = self.call_api("get", "api_health")

        self.assertEqual(response.status_code, 503)
        payload = response.json()
        check_health_structure(self, payload)
        self.assertEqual(payload["status"], "unavailable")
        self.assertEqual(payload["checks"]["'Cache'"]["status"], "error")
        self.assertEqual(payload["checks"]["'Database'"]["status"], "ok")

    def test_info_endpoint(self):
        """Info endpoint test."""
        response = self.call_api("get", "api_info")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        check_info_structure(self, payload)
