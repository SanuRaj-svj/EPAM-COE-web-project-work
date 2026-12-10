import logging

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .document_ingestion import (
    DocumentIngestionError,
    SupabasePolicyDocumentStorage,
)
from .layout_analyzer import LayoutAnalysisError, analyze_document_layout
from .models import PolicyDocument
from .ocr_provider import OCRProvider
from .ocr_service import process_pdf_ocr
from .page_schema import PDFExtractionResult
from .pdf_extractor import PDFExtractionError, extract_pdf_pages
from .structure_pipeline import analyze_policy_structure
from .table_extractor import TableExtractionError, extract_policy_tables
from .table_schema import DocumentLayoutAnalysis, TableExtractionResult


logger = logging.getLogger(__name__)


class ExtractionStateError(Exception):
    pass


def _layout_failure(document_id, page_count):
    return DocumentLayoutAnalysis(
        document_id=document_id,
        status="FAILED",
        page_count=page_count,
        error_code="LAYOUT_ANALYSIS_FAILED",
    )


def _table_failure(document_id, page_count):
    return TableExtractionResult(
        document_id=document_id,
        status="FAILED",
        page_count=page_count,
        analyzed_page_numbers=list(range(1, page_count + 1)),
        error_code="TABLE_EXTRACTION_FAILED",
    )


def _set_failed_result(document, error_code):
    document.status = PolicyDocument.Status.FAILED
    document.page_count = 0
    document.extraction_error = error_code
    document.extraction_result = {
        "document_id": str(document.id),
        "status": "FAILED",
        "pages": [],
        "error_code": error_code,
    }
    document.extracted_at = timezone.now()
    document.save(
        update_fields=[
            "status",
            "page_count",
            "extraction_error",
            "extraction_result",
            "extracted_at",
            "updated_at",
        ]
    )


def extract_registered_document(
    document_id,
    *,
    storage=None,
    low_text_threshold: int | None = None,
    ocr_provider: OCRProvider | None = None,
) -> PDFExtractionResult:
    if low_text_threshold is None:
        low_text_threshold = settings.POLICY_OCR_MIN_TEXT_CHARACTERS

    with transaction.atomic():
        try:
            document = PolicyDocument.objects.select_for_update().get(id=document_id)
        except PolicyDocument.DoesNotExist as exc:
            raise ExtractionStateError("The policy document was not found.") from exc

        allowed_statuses = {
            PolicyDocument.Status.REGISTERED,
            PolicyDocument.Status.FAILED,
        }
        if document.status not in allowed_statuses:
            raise ExtractionStateError(
                f"Cannot extract a document with status {document.status}."
            )

        document.status = PolicyDocument.Status.PROCESSING
        document.extraction_error = ""
        document.extraction_result = None
        document.page_count = None
        document.extracted_at = None
        document.save(
            update_fields=[
                "status",
                "extraction_error",
                "extraction_result",
                "page_count",
                "extracted_at",
                "updated_at",
            ]
        )

    try:
        storage = storage or SupabasePolicyDocumentStorage()
        pdf_bytes = storage.download(document.storage_key)
        result = extract_pdf_pages(
            document.id,
            pdf_bytes,
            low_text_threshold=low_text_threshold,
        )
        result = process_pdf_ocr(
            pdf_bytes,
            result,
            provider=ocr_provider,
        )
        try:
            layout_result = analyze_document_layout(pdf_bytes, result)
        except LayoutAnalysisError as exc:
            logger.error(
                "Policy layout analysis failed for %s (%s).",
                document.id,
                type(exc).__name__,
            )
            layout_result = _layout_failure(document.id, len(result.pages))
        try:
            table_result = extract_policy_tables(
                pdf_bytes,
                document_id=document.id,
                page_layout=layout_result,
                extraction_result=result,
            )
        except TableExtractionError as exc:
            logger.error(
                "Policy table extraction failed for %s (%s).",
                document.id,
                type(exc).__name__,
            )
            table_result = _table_failure(document.id, len(result.pages))
        try:
            structure_data = {
                "schema_version": 1,
                "status": "COMPLETED",
                "result": analyze_policy_structure(result).model_dump(
                    mode="json"
                ),
            }
        except ValueError as exc:
            logger.error(
                "Policy structure analysis failed for %s (%s).",
                document.id,
                type(exc).__name__,
            )
            structure_data = {
                "schema_version": 1,
                "status": "FAILED",
                "error_code": "STRUCTURE_ANALYSIS_FAILED",
            }
    except (DocumentIngestionError, PDFExtractionError) as exc:
        _set_failed_result(document, getattr(exc, "code", "PDF_EXTRACTION_FAILED"))
        raise
    except Exception as exc:
        logger.error(
            "Policy PDF extraction failed for %s (%s).",
            document.id,
            type(exc).__name__,
        )
        _set_failed_result(document, "PDF_EXTRACTION_FAILED")
        raise PDFExtractionError(
            "The registered PDF could not be extracted."
        ) from None

    ocr_partial = any(
        page.ocr_status
        in {"FAILED", "NOT_CONFIGURED", "LOW_CONFIDENCE"}
        or page.ocr_error_code
        for page in result.pages
    )
    processing_partial = (
        result.status == "PARTIAL"
        or layout_result.status != "COMPLETED"
        or table_result.status != "COMPLETED"
        or structure_data["status"] != "COMPLETED"
    )
    document.status = (
        PolicyDocument.Status.PARTIAL
        if processing_partial
        else PolicyDocument.Status.COMPLETED
    )
    document.page_count = len(result.pages)
    document.extraction_error = (
        "OCR_PROCESSING_PARTIAL"
        if ocr_partial
        else "PAGE_EXTRACTION_FAILED"
        if result.status == "PARTIAL"
        else "LAYOUT_ANALYSIS_FAILED"
        if layout_result.status != "COMPLETED"
        else "TABLE_EXTRACTION_FAILED"
        if table_result.status != "COMPLETED"
        else "STRUCTURE_ANALYSIS_FAILED"
        if structure_data["status"] != "COMPLETED"
        else ""
    )
    document.extraction_result = result.to_intermediate_json()
    document.extraction_result["layout"] = layout_result.model_dump(mode="json")
    document.extraction_result["tables"] = [
        table.model_dump(mode="json")
        for table in table_result.tables
    ]
    document.extraction_result["table_extraction"] = table_result.model_dump(
        mode="json",
        exclude={"tables"},
    )
    document.extraction_result["structure"] = structure_data
    document.extracted_at = timezone.now()
    document.save(
        update_fields=[
            "status",
            "page_count",
            "extraction_error",
            "extraction_result",
            "extracted_at",
            "updated_at",
        ]
    )
    logger.info(
        "Extracted %s pages from registered policy document %s.",
        document.page_count,
        document.id,
    )
    return result
