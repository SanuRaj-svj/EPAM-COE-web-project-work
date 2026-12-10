from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from policy_intelligence.extraction_service import (
    ExtractionStateError,
    extract_registered_document,
)
from policy_intelligence.models import ExtractionJob, PolicyDocument
from policy_intelligence.persistence_service import persist_policy_structure
from policy_intelligence.section_schema import HierarchicalPolicyStructureResult


class Command(BaseCommand):
    help = "Processes queued policy extraction jobs safely and idempotently."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=10)
        parser.add_argument("--retry-failed", action="store_true")

    def handle(self, *args, **options):
        limit = max(1, options["limit"])
        statuses = [ExtractionJob.Status.QUEUED]
        if options["retry_failed"]:
            statuses.append(ExtractionJob.Status.FAILED)

        jobs = (
            ExtractionJob.objects.select_related("document")
            .filter(status__in=statuses)
            .order_by("created_at")[:limit]
        )
        processed = 0
        for job in jobs:
            document = job.document
            if job.status == ExtractionJob.Status.FAILED and job.attempt >= 3:
                continue
            with transaction.atomic():
                job.status = ExtractionJob.Status.PROCESSING
                job.started_at = timezone.now()
                job.save(update_fields=["status", "started_at"])
            try:
                if document.status in {
                    PolicyDocument.Status.REGISTERED,
                    PolicyDocument.Status.FAILED,
                }:
                    extract_registered_document(document.id)
                    document.refresh_from_db()

                structure_data = (
                    document.extraction_result or {}
                ).get("structure", {}).get("result")
                if not structure_data:
                    raise ExtractionStateError(
                        "Extracted structure is unavailable."
                    )
                structure = HierarchicalPolicyStructureResult.model_validate(
                    structure_data
                )
                persist_policy_structure(document, structure)
                job.refresh_from_db()
                if job.status != ExtractionJob.Status.COMPLETED:
                    job.status = ExtractionJob.Status.COMPLETED
                    job.completed_at = timezone.now()
                    job.save(update_fields=["status", "completed_at"])
                processed += 1
            except Exception as exc:
                job.status = ExtractionJob.Status.FAILED
                job.completed_at = timezone.now()
                job.error_code = type(exc).__name__
                job.save(
                    update_fields=["status", "completed_at", "error_code"]
                )
                self.stderr.write(
                    f"Job {job.id} failed: {type(exc).__name__}"
                )
        self.stdout.write(
            f"Processed {processed} policy extraction job(s)."
        )
