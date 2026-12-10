import hashlib
import io

import pymupdf
import pytest
from django.test import override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from policy_intelligence import document_ingestion


class FakePolicyStorage:
    def __init__(self):
        self.objects = {}
        self.deleted = []

    def upload(self, storage_key, content):
        self.objects[storage_key] = content

    def delete(self, storage_key):
        self.deleted.append(storage_key)
        self.objects.pop(storage_key, None)


@pytest.fixture
def api_client(monkeypatch):
    monkeypatch.setenv("RFI_API_KEY", "test-policy-key")
    client = APIClient()
    client.credentials(HTTP_X_API_KEY="test-policy-key")
    return client


@pytest.fixture
def policy_storage(monkeypatch):
    storage = FakePolicyStorage()
    monkeypatch.setattr(
        document_ingestion,
        "SupabasePolicyDocumentStorage",
        lambda: storage,
    )
    return storage


def _pdf_bytes(text="Policy wording"):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    output = io.BytesIO()
    document.save(output)
    document.close()
    return output.getvalue()


def _upload(client, content, *, filename="policy.pdf", content_type="application/pdf", **metadata):
    values = {
        "file": SimpleUploadedFile(filename, content, content_type=content_type),
        "insurer_name": "ICICI Lombard",
        "product_name": "Elevate",
    }
    values.update(metadata)
    return client.post(
        "/api/policy/v1/documents/",
        values,
        format="multipart",
    )


@pytest.mark.django_db
def test_upload_registers_document_and_retrieves_metadata(
    api_client,
    policy_storage,
):
    content = _pdf_bytes()

    response = _upload(
        api_client,
        content,
        policy_version="2025 wording",
        effective_from="2025-01-01",
    )

    assert response.status_code == 201
    metadata = response.data["document"]
    assert metadata["status"] == "REGISTERED"
    assert metadata["insurer_name"] == "ICICI Lombard"
    assert metadata["product_name"] == "Elevate"
    assert metadata["effective_from"] == "2025-01-01"
    assert metadata["sha256"] == hashlib.sha256(content).hexdigest()
    assert len(policy_storage.objects) == 1
    assert next(iter(policy_storage.objects.values())) == content

    retrieved = api_client.get(response.data["metadata_url"])

    assert retrieved.status_code == 200
    assert retrieved.data["document"] == metadata
    assert "storage_key" not in retrieved.data["document"]


@pytest.mark.django_db
def test_identical_pdf_returns_conflict_without_duplicate_storage(
    api_client,
    policy_storage,
):
    content = _pdf_bytes()
    first = _upload(api_client, content)

    duplicate = _upload(api_client, content, filename="renamed-policy.pdf")

    assert first.status_code == 201
    assert duplicate.status_code == 409
    assert duplicate.data["status"] == "DUPLICATE_DOCUMENT"
    assert duplicate.data["document_id"] == first.data["document"]["document_id"]
    assert len(policy_storage.objects) == 1


def test_upload_requires_api_key():
    response = APIClient().post(
        "/api/policy/v1/documents/",
        {
            "file": SimpleUploadedFile("policy.pdf", _pdf_bytes(), content_type="application/pdf"),
            "insurer_name": "Insurer",
            "product_name": "Product",
        },
        format="multipart",
    )

    assert response.status_code == 403


@pytest.mark.django_db
def test_rejects_non_pdf_signature(api_client, policy_storage):
    response = _upload(api_client, b"not a PDF document")

    assert response.status_code == 400
    assert response.data["status"] == "INVALID_PDF"
    assert policy_storage.objects == {}


@pytest.mark.django_db
def test_rejects_non_pdf_mime_type(api_client, policy_storage):
    response = _upload(
        api_client,
        _pdf_bytes(),
        content_type="text/plain",
    )

    assert response.status_code == 415
    assert response.data["status"] == "UNSUPPORTED_MEDIA_TYPE"
    assert policy_storage.objects == {}


@pytest.mark.django_db
def test_rejects_upload_over_configured_size(api_client, policy_storage):
    with override_settings(POLICY_DOCUMENT_MAX_UPLOAD_BYTES=10):
        response = _upload(api_client, _pdf_bytes())

    assert response.status_code == 413
    assert response.data["status"] == "UPLOAD_TOO_LARGE"
    assert policy_storage.objects == {}


def test_rejects_invalid_effective_date_range(api_client, policy_storage):
    response = _upload(
        api_client,
        _pdf_bytes(),
        effective_from="2025-02-01",
        effective_to="2025-01-01",
    )

    assert response.status_code == 400
    assert "effective_to" in response.data["errors"]
    assert policy_storage.objects == {}


def test_storage_refuses_a_public_bucket():
    class PublicBucketClient:
        storage = None

        def __init__(self):
            self.storage = self

        def get_bucket(self, bucket_name):
            return {"public": True}

    storage = document_ingestion.SupabasePolicyDocumentStorage.__new__(
        document_ingestion.SupabasePolicyDocumentStorage
    )
    storage.client = PublicBucketClient()
    storage.bucket = "policy-documents"

    with pytest.raises(document_ingestion.DocumentStorageError, match="private"):
        storage.upload("document.pdf", b"%PDF-1.7")
