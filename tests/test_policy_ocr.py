import hashlib
import io
import uuid
from types import ModuleType

import pymupdf
import pytest
from django.test import override_settings

from policy_intelligence.extraction_service import extract_registered_document
from policy_intelligence.models import PolicyDocument
from policy_intelligence.ocr_provider import (
    OCRRecognitionResult,
    PaddleOCRProvider,
)
from policy_intelligence.ocr_service import process_pdf_ocr
from policy_intelligence.pdf_extractor import extract_pdf_pages


def _pdf_with_raster_page(*, rotation=0):
    source = pymupdf.open()
    source_page = source.new_page()
    source_page.insert_text((72, 72), "This wording exists only in the page image.")
    image = source_page.get_pixmap().tobytes("png")
    source.close()

    document = pymupdf.open()
    page = document.new_page()
    page.insert_image(page.rect, stream=image)
    if rotation:
        page.set_rotation(rotation)
    output = io.BytesIO()
    document.save(output)
    document.close()
    return output.getvalue()


def _pdf_bytes(page_texts):
    document = pymupdf.open()
    for text in page_texts:
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
    output = io.BytesIO()
    document.save(output)
    document.close()
    return output.getvalue()


def _pdf_with_native_and_raster_page():
    source = pymupdf.open()
    source_page = source.new_page()
    source_page.insert_text((72, 72), "This wording is embedded as a page image.")
    image = source_page.get_pixmap().tobytes("png")
    source.close()

    document = pymupdf.open()
    native_page = document.new_page()
    native_page.insert_text(
        (72, 72),
        "This is a sufficiently long page of selectable policy text.",
    )
    scanned_page = document.new_page()
    scanned_page.insert_image(scanned_page.rect, stream=image)
    output = io.BytesIO()
    document.save(output)
    document.close()
    return output.getvalue()


class FakeOCRProvider:
    provider_name = "test-provider"

    def __init__(self, results):
        self.results = list(results)
        self.calls = []

    def recognize(self, image: bytes, *, page_number: int):
        pixmap = pymupdf.Pixmap(image)
        self.calls.append(
            (image, page_number, pixmap.width, pixmap.height)
        )
        return self.results.pop(0)


def test_ocr_only_processes_sparse_pages_and_keeps_native_text_separate():
    native_text = "This is a sufficiently long page of selectable policy text."
    pdf = _pdf_bytes([native_text, "Short wording", ""])
    extraction = extract_pdf_pages(uuid.uuid4(), pdf)
    provider = FakeOCRProvider(
        [
            OCRRecognitionResult(text="OCR for low-text page", confidence=0.93),
            OCRRecognitionResult(text="Scanned policy wording", confidence=0.91),
        ]
    )

    result = process_pdf_ocr(pdf, extraction, provider=provider)

    assert [call[1] for call in provider.calls] == [2, 3]
    assert result.pages[0].text.strip() == native_text
    assert result.pages[0].ocr_text is None
    assert result.pages[1].text.strip() == "Short wording"
    assert result.pages[1].ocr_text == "OCR for low-text page"
    assert result.pages[1].ocr_provider == "test-provider"
    assert result.pages[1].ocr_confidence == pytest.approx(0.93)
    assert result.pages[1].ocr_status == "SUCCESS"
    assert result.pages[1].extraction_method == "PDF_TEXT"
    assert result.pages[2].text == ""
    assert result.pages[2].ocr_text == "Scanned policy wording"
    assert result.status == "COMPLETED"


def test_ocr_retries_empty_page_at_higher_render_resolution():
    pdf = _pdf_with_raster_page()
    extraction = extract_pdf_pages(uuid.uuid4(), pdf)
    provider = FakeOCRProvider(
        [
            OCRRecognitionResult(text="", confidence=None),
            OCRRecognitionResult(text="Recovered wording", confidence=0.81),
        ]
    )

    result = process_pdf_ocr(
        pdf,
        extraction,
        provider=provider,
        render_scale=2,
        retry_scale=1.5,
    )

    assert len(provider.calls) == 2
    assert provider.calls[0][2] * provider.calls[0][3] < (
        provider.calls[1][2] * provider.calls[1][3]
    )
    assert result.pages[0].ocr_text == "Recovered wording"
    assert result.pages[0].ocr_status == "SUCCESS"


def test_rotated_page_is_rendered_and_sent_to_provider_with_page_number():
    pdf = _pdf_with_raster_page(rotation=90)
    extraction = extract_pdf_pages(uuid.uuid4(), pdf)
    provider = FakeOCRProvider(
        [OCRRecognitionResult(text="Rotated page text", confidence=0.9)]
    )

    result = process_pdf_ocr(pdf, extraction, provider=provider)

    assert provider.calls[0][1] == 1
    assert provider.calls[0][2] > provider.calls[0][3]
    assert result.pages[0].ocr_text == "Rotated page text"


@override_settings(POLICY_OCR_PROVIDER="disabled")
def test_unconfigured_ocr_is_recorded_without_discarding_native_page_data():
    pdf = _pdf_bytes([""])
    extraction = extract_pdf_pages(uuid.uuid4(), pdf)

    result = process_pdf_ocr(pdf, extraction)

    assert result.status == "PARTIAL"
    assert result.pages[0].status == "EMPTY"
    assert result.pages[0].ocr_status == "NOT_CONFIGURED"
    assert result.pages[0].ocr_error_code == "OCR_PROVIDER_NOT_CONFIGURED"


@override_settings(POLICY_OCR_PROVIDER="paddle")
def test_missing_paddle_runtime_preserves_page_and_marks_provider_unconfigured(
    monkeypatch,
):
    def missing_module(module_name):
        raise ImportError("PaddleOCR is not installed")

    monkeypatch.setattr(
        "policy_intelligence.ocr_provider.importlib.import_module",
        missing_module,
    )
    pdf = _pdf_bytes([""])
    extraction = extract_pdf_pages(uuid.uuid4(), pdf)

    result = process_pdf_ocr(pdf, extraction)

    assert result.status == "PARTIAL"
    assert result.pages[0].status == "EMPTY"
    assert result.pages[0].ocr_status == "NOT_CONFIGURED"
    assert result.pages[0].ocr_provider == "paddle"


def test_provider_failure_falls_back_to_native_text_and_marks_partial():
    class FailedProvider:
        def recognize(self, image: bytes, *, page_number: int):
            raise RuntimeError("engine error")

    pdf = _pdf_bytes([""])
    extraction = extract_pdf_pages(uuid.uuid4(), pdf)

    result = process_pdf_ocr(pdf, extraction, provider=FailedProvider())

    assert result.status == "PARTIAL"
    assert result.pages[0].text == ""
    assert result.pages[0].ocr_status == "FAILED"
    assert result.pages[0].ocr_error_code == "OCR_PROCESSING_FAILED"


def test_retry_failure_keeps_first_ocr_result_and_records_retry_error():
    class RetryFailureProvider:
        def __init__(self):
            self.calls = 0

        def recognize(self, image: bytes, *, page_number: int):
            self.calls += 1
            if self.calls == 1:
                return OCRRecognitionResult(text="", confidence=None)
            raise RuntimeError("retry failed")

    pdf = _pdf_bytes([""])
    extraction = extract_pdf_pages(uuid.uuid4(), pdf)

    result = process_pdf_ocr(pdf, extraction, provider=RetryFailureProvider())

    assert result.status == "PARTIAL"
    assert result.pages[0].ocr_status == "EMPTY"
    assert result.pages[0].ocr_error_code == "OCR_RETRY_FAILED"


def test_paddle_provider_preserves_line_order_and_averages_confidence():
    class FakeEngine:
        def predict(self, image_path):
            assert image_path.endswith("page_4.png")
            return [
                {
                    "rec_texts": ["First line", "Second line"],
                    "rec_scores": [0.8, 0.9],
                }
            ]

    result = PaddleOCRProvider(engine=FakeEngine()).recognize(
        b"rendered image",
        page_number=4,
    )

    assert result.text == "First line\nSecond line"
    assert result.confidence == pytest.approx(0.85)


def test_paddle_provider_leaves_confidence_unknown_when_engine_has_no_scores():
    class FakeEngine:
        def predict(self, image_path):
            return [{"rec_texts": ["Recognized wording"]}]

    result = PaddleOCRProvider(engine=FakeEngine()).recognize(
        b"rendered image",
        page_number=1,
    )

    assert result.text == "Recognized wording"
    assert result.confidence is None


def test_paddle_provider_enables_orientation_handling(monkeypatch):
    constructor_options = {}

    class FakeEngine:
        def predict(self, image_path):
            return []

    class FakePaddleOCR:
        def __new__(cls, **kwargs):
            constructor_options.update(kwargs)
            return FakeEngine()

    paddle_module = ModuleType("paddleocr")
    paddle_module.PaddleOCR = FakePaddleOCR
    monkeypatch.setattr(
        "policy_intelligence.ocr_provider.importlib.import_module",
        lambda module_name: paddle_module,
    )

    result = PaddleOCRProvider().recognize(b"image", page_number=1)

    assert result.text == ""
    assert constructor_options["use_doc_orientation_classify"] is True
    assert constructor_options["use_textline_orientation"] is True


@pytest.mark.django_db
def test_registered_document_pipeline_persists_native_and_ocr_evidence():
    content = _pdf_with_native_and_raster_page()
    document = PolicyDocument.objects.create(
        insurer_name="Example insurer",
        product_name="Example product",
        original_filename="policy.pdf",
        file_size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        storage_key=f"{uuid.uuid4()}.pdf",
        status=PolicyDocument.Status.REGISTERED,
    )

    class FakeStorage:
        def download(self, storage_key):
            assert storage_key == document.storage_key
            return content

    provider = FakeOCRProvider(
        [OCRRecognitionResult(text="OCR policy wording", confidence=0.88)]
    )
    result = extract_registered_document(
        document.id,
        storage=FakeStorage(),
        ocr_provider=provider,
    )

    document.refresh_from_db()
    native_page, scanned_page = document.extraction_result["pages"]
    assert [call[1] for call in provider.calls] == [2]
    assert result.pages[0].text.strip() == (
        "This is a sufficiently long page of selectable policy text."
    )
    assert result.pages[0].ocr_text is None
    assert document.status == PolicyDocument.Status.COMPLETED
    assert native_page["text"].strip() == (
        "This is a sufficiently long page of selectable policy text."
    )
    assert native_page["ocr_text"] is None
    assert scanned_page["text"] == ""
    assert scanned_page["ocr_text"] == "OCR policy wording"
    assert scanned_page["ocr_confidence"] == pytest.approx(0.88)


@pytest.mark.django_db
@override_settings(
    POLICY_OCR_MIN_TEXT_CHARACTERS=5,
    POLICY_OCR_PROVIDER="disabled",
)
def test_registered_pipeline_uses_configured_native_text_threshold():
    content = _pdf_bytes(["Short"])
    document = PolicyDocument.objects.create(
        insurer_name="Example insurer",
        product_name="Example product",
        original_filename="policy.pdf",
        file_size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        storage_key=f"{uuid.uuid4()}.pdf",
        status=PolicyDocument.Status.REGISTERED,
    )

    class FakeStorage:
        def download(self, storage_key):
            return content

    result = extract_registered_document(document.id, storage=FakeStorage())

    document.refresh_from_db()
    assert result.pages[0].status == "SUCCESS"
    assert result.pages[0].ocr_status is None
    assert document.status == PolicyDocument.Status.COMPLETED
