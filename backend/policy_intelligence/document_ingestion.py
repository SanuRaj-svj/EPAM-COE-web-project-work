import hashlib
import logging
import os
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.db import IntegrityError, transaction

from .models import PolicyDocument


logger = logging.getLogger(__name__)
PDF_MIME_TYPES = {"application/pdf", "application/x-pdf", "application/octet-stream"}


class DocumentIngestionError(Exception):
    status_code = 400
    code = "DOCUMENT_INGESTION_FAILED"


class InvalidPDFError(DocumentIngestionError):
    code = "INVALID_PDF"


class UnsupportedMediaTypeError(DocumentIngestionError):
    status_code = 415
    code = "UNSUPPORTED_MEDIA_TYPE"


class UploadTooLargeError(DocumentIngestionError):
    status_code = 413
    code = "UPLOAD_TOO_LARGE"


class DuplicateDocumentError(DocumentIngestionError):
    status_code = 409
    code = "DUPLICATE_DOCUMENT"

    def __init__(self, document_id):
        super().__init__("An identical document has already been registered.")
        self.document_id = str(document_id)


class DocumentStorageError(DocumentIngestionError):
    status_code = 503
    code = "DOCUMENT_STORAGE_UNAVAILABLE"


class DocumentRegistrationError(DocumentIngestionError):
    status_code = 500
    code = "DOCUMENT_REGISTRATION_FAILED"


def validate_uploaded_pdf(uploaded_file):
    if uploaded_file.size > settings.POLICY_DOCUMENT_MAX_UPLOAD_BYTES:
        raise UploadTooLargeError("The PDF exceeds the configured upload size limit.")
    if uploaded_file.size == 0:
        raise InvalidPDFError("The uploaded PDF is empty.")

    filename = str(uploaded_file.name or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not filename or len(filename) > 255:
        raise InvalidPDFError("The filename must be between 1 and 255 characters.")
    if Path(filename).suffix.lower() != ".pdf":
        raise UnsupportedMediaTypeError("Only PDF files are accepted.")

    mime_type = (uploaded_file.content_type or "").lower().split(";", 1)[0].strip()
    if mime_type not in PDF_MIME_TYPES:
        raise UnsupportedMediaTypeError("The uploaded file must have a PDF MIME type.")

    uploaded_file.seek(0)
    try:
        header = uploaded_file.read(1024)
    finally:
        uploaded_file.seek(0)

    if b"%PDF-" not in header:
        raise InvalidPDFError("The uploaded file does not have a PDF file signature.")
    return filename


class SupabasePolicyDocumentStorage:
    def __init__(self):
        supabase_url = os.getenv("SUPABASE_URL", "").strip()
        service_key = (
            os.getenv("SUPABASE_SERVICE_KEY", "").strip()
            or os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        )
        if not supabase_url or not service_key:
            raise DocumentStorageError(
                "Private policy document storage is not configured."
            )
        if urlsplit(supabase_url).scheme != "https":
            raise DocumentStorageError(
                "SUPABASE_URL must be an HTTPS project URL."
            )

        try:
            from supabase import create_client

            self.client = create_client(supabase_url, service_key)
        except Exception as exc:
            logger.error(
                "Could not initialize policy document storage (%s).",
                type(exc).__name__,
            )
            raise DocumentStorageError(
                "Private policy document storage could not be initialized."
            ) from None

        self.bucket = settings.POLICY_DOCUMENTS_BUCKET

    def upload(self, storage_key, content):
        try:
            bucket = self.client.storage.get_bucket(self.bucket)
        except Exception as exc:
            logger.error(
                "Could not verify policy document bucket privacy (%s).",
                type(exc).__name__,
            )
            raise DocumentStorageError(
                "The private policy document bucket is unavailable."
            ) from None

        is_public = (
            bucket.get("public")
            if isinstance(bucket, dict)
            else getattr(bucket, "public", None)
        )
        if is_public is not False:
            raise DocumentStorageError(
                "The policy document bucket must be configured as private."
            )

        try:
            self.client.storage.from_(self.bucket).upload(
                path=storage_key,
                file=content,
                file_options={
                    "content-type": "application/pdf",
                    "upsert": "false",
                },
            )
        except Exception as exc:
            logger.error(
                "Policy document object upload failed (%s).",
                type(exc).__name__,
            )
            raise DocumentStorageError(
                "The policy document could not be stored."
            ) from None

    def delete(self, storage_key):
        try:
            self.client.storage.from_(self.bucket).remove([storage_key])
        except Exception as exc:
            logger.error(
                "Policy document cleanup failed for %s (%s).",
                storage_key,
                type(exc).__name__,
            )

    def download(self, storage_key):
        try:
            content = self.client.storage.from_(self.bucket).download(storage_key)
        except Exception as exc:
            logger.error(
                "Policy document object download failed (%s).",
                type(exc).__name__,
            )
            raise DocumentStorageError(
                "The registered policy document could not be loaded."
            ) from None
        if not isinstance(content, bytes):
            raise DocumentStorageError(
                "The registered policy document storage returned invalid data."
            )
        return content


def _delete_stored_object(storage, storage_key):
    try:
        storage.delete(storage_key)
    except Exception as exc:
        logger.error(
            "Policy document cleanup failed for %s (%s).",
            storage_key,
            type(exc).__name__,
        )


def register_uploaded_document(
    *,
    uploaded_file,
    insurer_name,
    product_name,
    policy_version="",
    effective_from=None,
    effective_to=None,
):
    original_filename = validate_uploaded_pdf(uploaded_file)

    uploaded_file.seek(0)
    content = uploaded_file.read()
    uploaded_file.seek(0)
    digest = hashlib.sha256(content).hexdigest()

    existing = PolicyDocument.objects.filter(sha256=digest).only("id").first()
    if existing:
        raise DuplicateDocumentError(existing.id)

    document_id = uuid.uuid4()
    storage_key = f"{document_id}.pdf"
    storage = SupabasePolicyDocumentStorage()
    storage.upload(storage_key, content)

    try:
        with transaction.atomic():
            return PolicyDocument.objects.create(
                id=document_id,
                insurer_name=insurer_name,
                product_name=product_name,
                policy_version=policy_version,
                effective_from=effective_from,
                effective_to=effective_to,
                original_filename=original_filename,
                content_type="application/pdf",
                file_size_bytes=len(content),
                sha256=digest,
                storage_key=storage_key,
                status=PolicyDocument.Status.REGISTERED,
            )
    except IntegrityError:
        _delete_stored_object(storage, storage_key)
        duplicate = PolicyDocument.objects.filter(sha256=digest).only("id").first()
        if duplicate:
            raise DuplicateDocumentError(duplicate.id) from None
        logger.error("Policy document metadata registration hit a database constraint.")
        raise DocumentRegistrationError(
            "The policy document metadata could not be registered."
        ) from None
    except Exception as exc:
        _delete_stored_object(storage, storage_key)
        logger.error(
            "Policy document metadata registration failed (%s).",
            type(exc).__name__,
        )
        raise DocumentRegistrationError(
            "The policy document metadata could not be registered."
        ) from None
