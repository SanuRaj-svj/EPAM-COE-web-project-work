import sys
from pathlib import Path
from types import ModuleType

import pymupdf
import pytest

from backend.policy_intelligence.document_processing import (
    PolicyDocumentProcessingError,
    OCRProviderNotConfiguredError,
    PaddleOCRProvider,
    extract_policy_pdf,
)


class FakeOCRProvider:
    def __init__(self, response: str = "OCR policy wording"):
        self.response = response
        self.calls = []

    def extract_text(self, image: bytes, *, page_number: int) -> str:
        self.calls.append((image, page_number))
        return self.response


def _write_pdf(path: Path, page_texts: list[str], *, add_page_image: bool = False):
    document = pymupdf.open()
    for text in page_texts:
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
        if add_page_image:
            image_bytes = page.get_pixmap().tobytes("png")
            page.insert_image(page.rect, stream=image_bytes)
    document.save(path)
    document.close()


def test_extracts_selectable_text_with_page_evidence(tmp_path):
    pdf_path = tmp_path / "policy.pdf"
    first_page = "This is a sufficiently long policy page with selectable wording."
    second_page = "A second page with its own policy wording and coverage text."
    _write_pdf(pdf_path, [first_page, second_page])

    result = extract_policy_pdf(pdf_path)

    assert result.page_count == 2
    assert [page.page_number for page in result.pages] == [1, 2]
    assert result.pages[0].selectable_text.strip() == first_page
    assert result.pages[0].extraction_method == "text"
    assert result.pages[1].selectable_text.strip() == second_page
    assert "--- Page 2 ---" in result.combined_text


def test_ocr_processes_sparse_text_page_and_keeps_selectable_evidence(tmp_path):
    pdf_path = tmp_path / "scanned_policy.pdf"
    _write_pdf(pdf_path, ["Policy"], add_page_image=True)
    provider = FakeOCRProvider("Waiting period: OCR evidence")

    result = extract_policy_pdf(pdf_path, ocr_provider=provider)

    page = result.pages[0]
    assert page.extraction_method == "text_and_ocr"
    assert page.selectable_text.strip() == "Policy"
    assert page.ocr_text == "Waiting period: OCR evidence"
    assert page.text == "Waiting period: OCR evidence"
    assert len(provider.calls) == 1
    assert provider.calls[0][0]
    assert provider.calls[0][1] == 1


def test_ocr_processes_scanned_page_without_selectable_text(tmp_path):
    pdf_path = tmp_path / "image_policy.pdf"
    _write_pdf(pdf_path, [""], add_page_image=True)
    provider = FakeOCRProvider("Scanned page wording")

    result = extract_policy_pdf(pdf_path, ocr_provider=provider)

    assert result.pages[0].extraction_method == "ocr"
    assert result.pages[0].selectable_text == ""
    assert result.pages[0].text == "Scanned page wording"


def test_rejects_non_pdf_and_invalid_ocr_threshold(tmp_path):
    non_pdf = tmp_path / "policy.txt"
    non_pdf.write_text("not a PDF", encoding="utf-8")

    with pytest.raises(ValueError, match="must be a PDF"):
        extract_policy_pdf(non_pdf)

    pdf_path = tmp_path / "policy.pdf"
    _write_pdf(pdf_path, ["Policy text"])
    with pytest.raises(ValueError, match="at least 1"):
        extract_policy_pdf(pdf_path, min_selectable_characters=0)


def test_rejects_non_text_ocr_provider_result(tmp_path):
    pdf_path = tmp_path / "scanned_policy.pdf"
    _write_pdf(pdf_path, [""], add_page_image=True)

    class InvalidOCRProvider:
        def extract_text(self, image: bytes, *, page_number: int):
            return None

    with pytest.raises(PolicyDocumentProcessingError, match="non-text output"):
        extract_policy_pdf(pdf_path, ocr_provider=InvalidOCRProvider())


def test_paddle_adapter_preserves_line_order(monkeypatch):
    class FakeEngine:
        def predict(self, image_path):
            assert Path(image_path).is_file()
            return [
                {
                    "rec_texts": ["First OCR line", "Second OCR line"],
                    "rec_scores": [0.8, 0.9],
                }
            ]

    class FakePaddleOCR:
        def __init__(self, **kwargs):
            self.engine = FakeEngine()

        def predict(self, image_path):
            return self.engine.predict(image_path)

    paddle_module = ModuleType("paddleocr")
    paddle_module.PaddleOCR = FakePaddleOCR
    monkeypatch.setitem(sys.modules, "paddleocr", paddle_module)

    result = PaddleOCRProvider().extract_text(b"rendered page", page_number=3)

    assert result == "First OCR line\nSecond OCR line"


def test_paddle_adapter_surfaces_missing_dependency(monkeypatch):
    class MissingPaddleOCR:
        def __init__(self, **kwargs):
            raise ImportError("PaddleOCR is unavailable")

    paddle_module = ModuleType("paddleocr")
    paddle_module.PaddleOCR = MissingPaddleOCR
    monkeypatch.setitem(sys.modules, "paddleocr", paddle_module)

    with pytest.raises(OCRProviderNotConfiguredError, match="PaddleOCR is unavailable"):
        PaddleOCRProvider().extract_text(b"rendered page", page_number=1)
