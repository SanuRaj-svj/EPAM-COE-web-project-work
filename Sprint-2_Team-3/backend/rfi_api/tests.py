from django.test import SimpleTestCase
from rest_framework.test import APIClient
from unittest.mock import patch
from unittest.mock import patch as patch_dict
import os

from integration.service import IntegrationError, api_result_for_exception


class GenerateRFITests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()
        self._env = patch_dict.dict(os.environ, {"RFI_API_KEY": "test-secret"})
        self._env.start()
        self.addCleanup(self._env.stop)
        self.client.credentials(HTTP_X_API_KEY="test-secret")

    @patch("rfi_api.views.generate_or_get_rfi")
    def test_accepts_case_id(self, mocked):
        payload = {"overall_status": "RFI_REQUIRED", "case_id": "6a095560-7a9c-40ed-8282-bf34f09d4dd2"}
        mocked.return_value = {"success": True, "status": "ALREADY_EXISTS", "rfi_record": {"case_id": "6a095560-7a9c-40ed-8282-bf34f09d4dd2", "rfi_payload": payload}}
        response = self.client.post(
            "/api/rfi/generate/",
            {"case_id": "6a095560-7a9c-40ed-8282-bf34f09d4dd2"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, payload)
        mocked.assert_called_once()

    @patch("rfi_api.views.generate_or_get_rfi")
    def test_accepts_case_number(self, mocked):
        payload = {"overall_status": "RFI_REQUIRED", "case_id": "6a095560-7a9c-40ed-8282-bf34f09d4dd2"}
        mocked.return_value = {"success": True, "status": "CREATED", "rfi_record": {"rfi_payload": payload}}
        response = self.client.post("/api/rfi/generate/", {"case_number": "SP-02-001"}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data, payload)

    def test_requires_identifier(self):
        response = self.client.post("/api/rfi/generate/", {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_requires_api_key(self):
        client = APIClient()
        response = client.post("/api/rfi/generate/", {"case_number": "SP-02-001"}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_rejects_invalid_uuid(self):
        response = self.client.post("/api/rfi/generate/", {"case_id": "not-a-uuid"}, format="json")
        self.assertEqual(response.status_code, 400)

    @patch("rfi_api.views.generate_or_get_rfi")
    def test_team2_missing_is_conflict(self, mocked):
        mocked.side_effect = IntegrationError(409, "TEAM2_EXECUTION_NO_RESULT", "Team 2 did not process the case.")
        response = self.client.post("/api/rfi/generate/", {"case_number": "SP-02-001"}, format="json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["status"], "TEAM2_EXECUTION_NO_RESULT")
