import os

import pytest
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_health_endpoint_reports_database(monkeypatch):
    client = APIClient()
    response = client.get("/api/health/")

    assert response.status_code == 200
    assert response.data["success"] is True
    assert response.data["database"] == "connected"


@pytest.mark.django_db
def test_metrics_require_api_key(monkeypatch):
    monkeypatch.setenv("RFI_API_KEY", "production-test-key")
    anonymous = APIClient()
    denied = anonymous.get("/api/metrics/")
    assert denied.status_code == 403

    authenticated = APIClient()
    authenticated.credentials(HTTP_X_API_KEY="production-test-key")
    allowed = authenticated.get("/api/metrics/")
    assert allowed.status_code == 200
    assert "documents_processed" in allowed.data["metrics"]
