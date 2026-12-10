from __future__ import annotations

from pathlib import Path
from typing import Literal, Protocol

import pymupdf
from pydantic import BaseModel, Field

from .ocr_provider import (
    OCRProviderError as PolicyOCRProviderError,
    OCRProviderNotConfiguredError as PolicyOCRProviderNotConfiguredError,
    PaddleOCRProvider as PolicyPaddleOCRProvider,
)


class OCRProvider(Protocol):
    def extract_text(self, image: bytes, *, page_number: int) -> str:
        """Return recognized text from one rendered PDF page."""


class PolicyDocumentProcessingError(Exception):
    """Raised when a policy PDF cannot be processed reliably."""


class OCRProviderNotConfiguredError(PolicyDocumentProcessingError):
    """Raised when OCR is required but no provider is available."""


class PolicyPageEvidence(BaseModel):
    page_number: int = Field(ge=1)
    extraction_method: Literal["text", "ocr", "text_and_ocr"]
    selectable_text: str
    ocr_text: str | None = None

    @property
    def text(self) -> str:
        """Return the OCR result when available, retaining the PDF text separately."""
        if self.ocr_text:
            return self.ocr_text
        return self.selectable_text


class PolicyDocumentText(BaseModel):
    source_filename: str
    pages: list[PolicyPageEvidence]

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def combined_text(self) -> str:
        return "\n\n".join(
            f"--- Page {page.page_number} ---\n{page.text}"
            for page in self.pages
        )


class PaddleOCRProvider:
    """Compatibility adapter for the earlier text-only OCR interface."""

    def __init__(self):
        self._provider = PolicyPaddleOCRProvider()

    def extract_text(self, image: bytes, *, page_number: int) -> str:
        try:
            return self._provider.recognize(
                image,
                page_number=page_number,
            ).text
        except PolicyOCRProviderNotConfiguredError as exc:
            raise OCRProviderNotConfiguredError(
                "PaddleOCR is unavailable. Install the project requirements or "
                "provide an OCRProvider."
            ) from exc
        except PolicyOCRProviderError as exc:
            raise PolicyDocumentProcessingError(
                f"OCR failed while processing page {page_number}."
            ) from exc


def extract_policy_pdf(
    pdf_path: str | Path,
    *,
    ocr_provider: OCRProvider | None = None,
    min_selectable_characters: int = 40,
) -> PolicyDocumentText:
    """Extract page-level text from a PDF and OCR pages with sparse text layers.

    Selectable PDF text is preserved verbatim in ``selectable_text``. For pages
    routed to OCR, its result is stored separately in ``ocr_text`` so consumers
    can inspect both evidence sources without altering the source PDF.
    """
    path = Path(pdf_path)
    if path.suffix.lower() != ".pdf":
        raise ValueError("The policy document must be a PDF.")
    if not path.is_file():
        raise FileNotFoundError(f"Policy PDF does not exist: {path}")
    if min_selectable_characters < 1:
        raise ValueError("min_selectable_characters must be at least 1.")

    pages: list[PolicyPageEvidence] = []
    provider = ocr_provider

    with pymupdf.open(path) as document:
        for page_number, page in enumerate(document, start=1):
            selectable_text = page.get_text("text")
            sparse_text = len(selectable_text.strip()) < min_selectable_characters

            if not sparse_text:
                pages.append(
                    PolicyPageEvidence(
                        page_number=page_number,
                        extraction_method="text",
                        selectable_text=selectable_text,
                    )
                )
                continue

            if provider is None:
                provider = PaddleOCRProvider()

            image = page.get_pixmap(
                matrix=pymupdf.Matrix(2, 2),
                alpha=False,
            ).tobytes("png")
            ocr_text = provider.extract_text(image, page_number=page_number)
            if not isinstance(ocr_text, str):
                raise PolicyDocumentProcessingError(
                    f"OCR provider returned non-text output for page {page_number}."
                )

            method: Literal["ocr", "text_and_ocr"]
            method = "text_and_ocr" if selectable_text.strip() else "ocr"
            pages.append(
                PolicyPageEvidence(
                    page_number=page_number,
                    extraction_method=method,
                    selectable_text=selectable_text,
                    ocr_text=ocr_text,
                )
            )

    if not pages:
        raise PolicyDocumentProcessingError("The policy PDF contains no pages.")

    return PolicyDocumentText(source_filename=path.name, pages=pages)
