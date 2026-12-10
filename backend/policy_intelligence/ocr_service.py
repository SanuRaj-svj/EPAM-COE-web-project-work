import logging

import pymupdf
from django.conf import settings

from .ocr_provider import (
    OCRProvider,
    OCRProviderError,
    OCRProviderNotConfiguredError,
    OCRRecognitionResult,
    configured_ocr_provider,
)
from .page_schema import OCRStatus, PDFExtractionResult, PageExtractionRecord


logger = logging.getLogger(__name__)
OCR_CANDIDATE_STATUSES = {"EMPTY", "LOW_TEXT"}


def _render_page(page, scale: float) -> bytes:
    pixmap = page.get_pixmap(
        matrix=pymupdf.Matrix(scale, scale),
        alpha=False,
    )
    return pixmap.tobytes("png")


def _recognize(provider: OCRProvider, image: bytes, page_number: int):
    result = provider.recognize(image, page_number=page_number)
    return OCRRecognitionResult.model_validate(result)


def _retry_is_useful(result: OCRRecognitionResult, min_confidence: float) -> bool:
    return not result.text.strip() or (
        result.confidence is not None and result.confidence < min_confidence
    )


def _select_recognition(
    first: OCRRecognitionResult,
    retry: OCRRecognitionResult,
) -> OCRRecognitionResult:
    if retry.text.strip() and not first.text.strip():
        return retry
    if (
        retry.text.strip()
        and first.text.strip()
        and retry.confidence is not None
        and (first.confidence is None or retry.confidence > first.confidence)
    ):
        return retry
    return first


def _page_with_ocr(
    page: PageExtractionRecord,
    recognition: OCRRecognitionResult,
    min_confidence: float,
    provider_name: str,
    retry_error: bool = False,
) -> PageExtractionRecord:
    text = recognition.text.strip()
    if not text:
        status: OCRStatus = "EMPTY"
    elif (
        recognition.confidence is not None
        and recognition.confidence < min_confidence
    ):
        status = "LOW_CONFIDENCE"
    else:
        status = "SUCCESS"
    return page.model_copy(
        update={
            "ocr_text": recognition.text,
            "ocr_confidence": recognition.confidence,
            "ocr_provider": provider_name,
            "ocr_status": status,
            "ocr_error_code": "OCR_RETRY_FAILED" if retry_error else None,
        }
    )


def _page_with_ocr_error(
    page: PageExtractionRecord,
    status: OCRStatus,
    error_code: str,
    provider_name: str | None = None,
) -> PageExtractionRecord:
    return page.model_copy(
        update={
            "ocr_text": None,
            "ocr_confidence": None,
            "ocr_provider": provider_name,
            "ocr_status": status,
            "ocr_error_code": error_code,
        }
    )


def _finalize_result(
    result: PDFExtractionResult,
    pages: list[PageExtractionRecord],
) -> PDFExtractionResult:
    partial = result.status == "PARTIAL" or any(
        page.ocr_status in {"FAILED", "NOT_CONFIGURED", "LOW_CONFIDENCE"}
        or page.ocr_error_code
        for page in pages
    )
    return result.model_copy(
        update={
            "pages": pages,
            "status": "PARTIAL" if partial else "COMPLETED",
        }
    )


def _mark_ocr_error_pages(
    result: PDFExtractionResult,
    pages: list[PageExtractionRecord],
    candidates: list[int],
    *,
    status: OCRStatus,
    error_code: str,
    provider_name: str | None = None,
) -> PDFExtractionResult:
    for index in candidates:
        pages[index] = _page_with_ocr_error(
            pages[index],
            status,
            error_code,
            provider_name,
        )
    return _finalize_result(result, pages)


def process_pdf_ocr(
    pdf_bytes: bytes,
    result: PDFExtractionResult,
    *,
    provider: OCRProvider | None = None,
    render_scale: float | None = None,
    retry_scale: float | None = None,
    min_confidence: float | None = None,
) -> PDFExtractionResult:
    """OCR only empty or low-text pages, preserving native text as separate evidence."""
    render_scale = (
        settings.POLICY_OCR_RENDER_SCALE if render_scale is None else render_scale
    )
    retry_scale = (
        settings.POLICY_OCR_RETRY_SCALE if retry_scale is None else retry_scale
    )
    min_confidence = (
        settings.POLICY_OCR_MIN_CONFIDENCE
        if min_confidence is None
        else min_confidence
    )
    if render_scale <= 0 or retry_scale <= 1:
        raise ValueError(
            "OCR render scale must be positive and retry scale must exceed 1."
        )
    if not 0.0 <= min_confidence <= 1.0:
        raise ValueError("OCR minimum confidence must be between 0 and 1.")

    pages = list(result.pages)
    candidates = [
        index
        for index, page in enumerate(pages)
        if page.status in OCR_CANDIDATE_STATUSES
    ]
    if not candidates:
        return result

    try:
        configured_provider = provider or configured_ocr_provider()
    except OCRProviderError as exc:
        logger.error(
            "Policy OCR provider configuration failed (%s).",
            type(exc).__name__,
        )
        return _mark_ocr_error_pages(
            result,
            pages,
            candidates,
            status="FAILED",
            error_code="OCR_PROVIDER_CONFIGURATION_FAILED",
        )

    if configured_provider is None:
        return _mark_ocr_error_pages(
            result,
            pages,
            candidates,
            status="NOT_CONFIGURED",
            error_code="OCR_PROVIDER_NOT_CONFIGURED",
        )
    provider_name = getattr(
        configured_provider,
        "provider_name",
        type(configured_provider).__name__,
    )

    try:
        document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        logger.error(
            "Could not render policy PDF for OCR (%s).",
            type(exc).__name__,
        )
        return _mark_ocr_error_pages(
            result,
            pages,
            candidates,
            status="FAILED",
            error_code="PDF_RENDER_FAILED",
            provider_name=provider_name,
        )

    with document:
        for index in candidates:
            page_record = pages[index]
            try:
                source_page = document.load_page(page_record.page_number - 1)
                first = _recognize(
                    configured_provider,
                    _render_page(source_page, render_scale),
                    page_record.page_number,
                )
                retry_error = False
                if _retry_is_useful(first, min_confidence):
                    try:
                        retry = _recognize(
                            configured_provider,
                            _render_page(source_page, render_scale * retry_scale),
                            page_record.page_number,
                        )
                        first = _select_recognition(first, retry)
                    except Exception as exc:
                        retry_error = True
                        logger.warning(
                            "Policy OCR retry failed for page %s (%s).",
                            page_record.page_number,
                            type(exc).__name__,
                        )
                pages[index] = _page_with_ocr(
                    page_record,
                    first,
                    min_confidence,
                    provider_name,
                    retry_error=retry_error,
                )
            except OCRProviderNotConfiguredError as exc:
                logger.error(
                    "Policy OCR provider is unavailable for page %s (%s).",
                    page_record.page_number,
                    type(exc).__name__,
                )
                pages[index] = _page_with_ocr_error(
                    page_record,
                    "NOT_CONFIGURED",
                    "OCR_PROVIDER_NOT_CONFIGURED",
                    provider_name,
                )
            except Exception as exc:
                logger.error(
                    "Policy OCR failed for page %s (%s).",
                    page_record.page_number,
                    type(exc).__name__,
                )
                pages[index] = _page_with_ocr_error(
                    page_record,
                    "FAILED",
                    "OCR_PROCESSING_FAILED",
                    provider_name,
                )

    return _finalize_result(result, pages)
