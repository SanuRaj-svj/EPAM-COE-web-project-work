import os
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from rest_framework.test import APIClient

from integration.service import IntegrationError


class GenerateRFITests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()
        self.env_patch = patch.dict(os.environ, {"RFI_API_KEY": "test-secret"})
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.client.credentials(HTTP_X_API_KEY="test-secret")

    @patch("rfi_api.views.process_case_pipeline")
    def test_accepts_case_id(self, mocked):
        payload = {
            "overall_status": "RFI_REQUIRED",
            "case_id": "6a095560-7a9c-40ed-8282-bf34f09d4dd2",
        }
        mocked.return_value = {
            "success": True,
            "status": "ALREADY_EXISTS",
            "rfi_record": {"case_id": payload["case_id"], "rfi_payload": payload},
        }
        response = self.client.post(
            "/api/rfi/generate/",
            {"case_id": payload["case_id"]},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, payload)
        mocked.assert_called_once_with(case_id=payload["case_id"], case_number=None)

    @patch("rfi_api.views.process_case_pipeline")
    def test_accepts_case_number(self, mocked):
        payload = {"overall_status": "RFI_REQUIRED", "case_number": "SP-02-001"}
        mocked.return_value = {
            "success": True,
            "status": "CREATED",
            "rfi_record": {"rfi_payload": payload},
            "_http_status": 201,
        }
        response = self.client.post(
            "/api/rfi/generate/",
            {"case_number": "SP-02-001"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data, payload)
        mocked.assert_called_once_with(case_id=None, case_number="SP-02-001")

    @patch("rfi_api.views.process_case_pipeline")
    @patch("rfi_api.views.intake_uploaded_case")
    def test_uploads_files_and_starts_pipeline(self, intake_mock, pipeline_mock):
        upload = SimpleUploadedFile(
            "discharge_summary.pdf",
            b"synthetic document content",
            content_type="application/pdf",
        )
        intake_mock.return_value = {"uploaded": ["discharge_summary.pdf"]}
        pipeline_mock.return_value = {
            "success": True,
            "status": "PENDING_HUMAN_REVIEW",
            "case_number": "SP-02-002",
            "_http_status": 202,
        }
        response = self.client.post(
            "/api/rfi/generate/",
            {"case_number": "SP-02-002", "files": [upload]},
            format="multipart",
        )
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data["intake"], {"uploaded": ["discharge_summary.pdf"]})
        intake_mock.assert_called_once()
        pipeline_mock.assert_called_once_with(case_id=None, case_number="SP-02-002")

    def test_requires_identifier(self):
        response = self.client.post("/api/rfi/generate/", {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_requires_api_key(self):
        client = APIClient()
        response = client.post(
            "/api/rfi/generate/",
            {"case_number": "SP-02-001"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_rejects_invalid_uuid(self):
        response = self.client.post(
            "/api/rfi/generate/",
            {"case_id": "not-a-uuid"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    @patch("rfi_api.views.process_case_pipeline")
    def test_pipeline_conflict_is_returned(self, mocked):
        mocked.side_effect = IntegrationError(
            409,
            "CASE_NOT_READY",
            "The case has not reached the completed stage.",
        )
        response = self.client.post(
            "/api/rfi/generate/",
            {"case_number": "SP-02-001"},
            format="json",
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["status"], "CASE_NOT_READY")

    @patch("rfi_api.views.connection")
    def test_health_check_does_not_require_api_key(self, mocked_connection):
        mocked_connection.cursor.return_value.__enter__.return_value.execute.return_value = None

        response = APIClient().get("/api/health/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "healthy")