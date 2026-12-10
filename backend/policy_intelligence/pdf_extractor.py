import pymupdf

from .page_schema import (
    PDFExtractionResult,
    PageExtractionRecord,
    TextBlock,
)


DEFAULT_LOW_TEXT_THRESHOLD = 40


class PDFExtractionError(Exception):
    code = "PDF_EXTRACTION_FAILED"


def _text_blocks(page):
    extracted_blocks = []
    page_data = page.get_text("dict", sort=False)
    for block_number, block in enumerate(page_data.get("blocks", [])):
        if block.get("type") != 0:
            continue

        lines = block.get("lines", [])
        text = "\n".join(
            "".join(span.get("text", "") for span in line.get("spans", []))
            for line in lines
        )
        if not text.strip():
            continue

        bbox = block.get("bbox")
        if not bbox or len(bbox) != 4:
            continue
        extracted_blocks.append(
            TextBlock(
                block_number=block_number,
                bbox=tuple(float(value) for value in bbox),
                text=text,
            )
        )
    return extracted_blocks


def extract_pdf_pages(
    document_id,
    pdf_bytes: bytes,
    *,
    low_text_threshold: int = DEFAULT_LOW_TEXT_THRESHOLD,
) -> PDFExtractionResult:
    if not isinstance(pdf_bytes, bytes) or not pdf_bytes:
        raise PDFExtractionError("The PDF source is empty or unavailable.")
    if low_text_threshold < 1:
        raise ValueError("low_text_threshold must be at least 1.")

    try:
        document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise PDFExtractionError(
            "The PDF is corrupted or cannot be opened."
        ) from exc

    with document:
        if document.page_count == 0:
            raise PDFExtractionError("The PDF contains no pages.")

        pages = []
        for page_number in range(1, document.page_count + 1):
            try:
                page = document.load_page(page_number - 1)
                text = page.get_text("text", sort=False)
                blocks = _text_blocks(page)
                stripped_text = text.strip()
                if not stripped_text:
                    page_status = "EMPTY"
                elif len(stripped_text) < low_text_threshold:
                    page_status = "LOW_TEXT"
                else:
                    page_status = "SUCCESS"
                pages.append(
                    PageExtractionRecord(
                        page_number=page_number,
                        text=text,
                        blocks=blocks,
                        page_width=float(page.rect.width),
                        page_height=float(page.rect.height),
                        status=page_status,
                    )
                )
            except Exception:
                pages.append(
                    PageExtractionRecord(
                        page_number=page_number,
                        text="",
                        blocks=[],
                        status="FAILED",
                        error_code="PAGE_EXTRACTION_FAILED",
                    )
                )

    extraction_status = (
        "PARTIAL"
        if any(page.status == "FAILED" for page in pages)
        else "COMPLETED"
    )
    return PDFExtractionResult(
        document_id=document_id,
        status=extraction_status,
        pages=pages,
    )
