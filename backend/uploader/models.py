import uuid
from django.db import models
from django.db.models import Q


class ProcessingJob(models.Model):
    """Minimal durable job queue for independent OCR, page-reprocess, PII, extraction, and RFI evaluation.
    Successful jobs are purged after retention window (default 7 days). Never stores OCR JSON or documents.
    """

    class Status(models.TextChoices):
        QUEUED = "QUEUED", "Queued"
        RUNNING = "RUNNING", "Running"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"
        CANCELLED = "CANCELLED", "Cancelled"

    class JobType(models.TextChoices):
        DOCUMENT_OCR = "DOCUMENT_OCR", "Document OCR"
        PAGE_REPROCESS = "PAGE_REPROCESS", "Page Reprocess"
        DOCUMENT_REPLACEMENT = "DOCUMENT_REPLACEMENT", "Document Replacement"
        CASE_PII = "CASE_PII", "Case PII Masking"
        CASE_EXTRACTION = "CASE_EXTRACTION", "Case Clinical Extraction"
        CASE_PACKAGE_MATCHING = "CASE_PACKAGE_MATCHING", "Case Package Matching"
        CASE_RFI_EVALUATION = "CASE_RFI_EVALUATION", "Case RFI Evaluation"

    job_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case_id = models.UUIDField(db_index=True)
    doc_id = models.UUIDField(null=True, blank=True, db_index=True)
    page_number = models.PositiveIntegerField(null=True, blank=True)
    job_type = models.CharField(max_length=40, choices=JobType.choices, db_index=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.QUEUED,
        db_index=True,
    )
    idempotency_key = models.CharField(max_length=255, blank=True, db_index=True)
    retry_count = models.PositiveIntegerField(default=0)
    max_retries = models.PositiveIntegerField(default=3)
    error_message = models.CharField(max_length=300, blank=True)
    staging_key = models.CharField(max_length=512, blank=True)
    actor_id = models.UUIDField(null=True, blank=True)
    rfi_item_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "uploader_processing_jobs"
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["idempotency_key"],
                condition=Q(status__in=["QUEUED", "RUNNING"]) & ~Q(idempotency_key=""),
                name="uniq_active_uploader_job_idempotency",
            )
        ]

    def to_dict(self) -> dict:
        return {
            "job_id": str(self.job_id),
            "case_id": str(self.case_id),
            "doc_id": str(self.doc_id) if self.doc_id else None,
            "page_number": self.page_number,
            "job_type": self.job_type,
            "status": self.status,
            "idempotency_key": self.idempotency_key,
            "retry_count": self.retry_count,
            "error_message": self.error_message or None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }
