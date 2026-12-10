import hashlib
import io
import uuid

import pymupdf
import pytest

from policy_intelligence import extraction_service
from policy_intelligence.extraction_service import extract_registered_document
from policy_intelligence.models import PolicyDocument
from policy_intelligence.pdf_extractor import (
    PDFExtractionError,
    extract_pdf_pages,
)


def _pdf_bytes(pages):
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
    output = io.BytesIO()
    document.save(output)
    document.close()
    return output.getvalue()


def _registered_document(content):
    return PolicyDocument.objects.create(
        insurer_name="Example insurer",
        product_name="Example product",
        original_filename="policy.pdf",
        file_size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        storage_key=f"{uuid.uuid4()}.pdf",
        status=PolicyDocument.Status.REGISTERED,
    )


class FakeDocumentStorage:
    def __init__(self, content):
        self.content = content
        self.downloaded_keys = []

    def download(self, storage_key):
        self.downloaded_keys.append(storage_key)
        return self.content


def test_extracts_every_page_in_order_and_marks_empty_and_low_text_pages():
    document_id = uuid.uuid4()
    long_text = "This page contains enough selectable policy text for extraction."
    pdf = _pdf_bytes([long_text, "Short text", ""])

    result = extract_pdf_pages(document_id, pdf)

    assert str(result.document_id) == str(document_id)
    assert result.status == "COMPLETED"
    assert [page.page_number for page in result.pages] == [1, 2, 3]
    assert [page.status for page in result.pages] == [
        "SUCCESS",
        "LOW_TEXT",
        "EMPTY",
    ]
    assert all(page.extraction_method == "PDF_TEXT" for page in result.pages)
    assert result.pages[0].text.strip() == long_text
    assert result.pages[0].blocks
    assert len(result.pages[0].blocks[0].bbox) == 4
    assert result.pages[2].text == ""


def test_intermediate_json_has_expected_page_shape():
    document_id = uuid.uuid4()
    result = extract_pdf_pages(document_id, _pdf_bytes([""])).to_intermediate_json()

    assert result["document_id"] == str(document_id)
    assert result["pages"][0]["page_number"] == 1
    assert result["pages"][0]["extraction_method"] == "PDF_TEXT"
    assert result["pages"][0]["status"] == "EMPTY"
    assert result["pages"][0]["blocks"] == []


def test_corrupt_pdf_raises_a_safe_extraction_error():
    with pytest.raises(PDFExtractionError, match="corrupted"):
        extract_pdf_pages(uuid.uuid4(), b"not a PDF")


@pytest.mark.django_db
def test_service_persists_page_json_and_marks_document_completed():
    content = _pdf_bytes(["Long enough policy wording for a full text extraction."])
    document = _registered_document(content)
    storage = FakeDocumentStorage(content)

    result = extract_registered_document(document.id, storage=storage)

    document.refresh_from_db()
    assert storage.downloaded_keys == [document.storage_key]
    assert document.status == PolicyDocument.Status.COMPLETED
    assert document.page_count == 1
    assert document.extraction_result["pages"] == result.to_intermediate_json()["pages"]
    assert document.extraction_result["pages"][0]["page_number"] == 1
    assert document.extraction_result["layout"]["status"] == "COMPLETED"
    assert document.extraction_result["tables"] == []
    assert document.extraction_result["table_extraction"]["status"] == "COMPLETED"
    structure = document.extraction_result["structure"]
    assert structure["schema_version"] == 1
    assert structure["status"] == "COMPLETED"
    structure_result = structure["result"]
    assert structure_result["document_id"] == str(document.id)
    normalized_page = structure_result["normalized_document"]["pages"][0]
    assert normalized_page["raw_text"] == result.pages[0].text
    assert normalized_page["normalized_text"]
    assert isinstance(structure_result["section_tree"]["roots"], list)
    assert document.extracted_at is not None


@pytest.mark.django_db
def test_service_records_failed_status_and_json_for_corrupted_pdf():
    document = _registered_document(b"not a PDF")
    storage = FakeDocumentStorage(b"not a PDF")

    with pytest.raises(PDFExtractionError):
        extract_registered_document(document.id, storage=storage)

    document.refresh_from_db()
    assert document.status == PolicyDocument.Status.FAILED
    assert document.page_count == 0
    assert document.extraction_result == {
        "document_id": str(document.id),
        "status": "FAILED",
        "pages": [],
        "error_code": "PDF_EXTRACTION_FAILED",
    }


@pytest.mark.django_db
def test_service_marks_document_partial_when_structure_analysis_fails(
    monkeypatch,
):
    content = _pdf_bytes(["Enough policy wording for full text extraction."])
    document = _registered_document(content)

    def fail_structure(_):
        raise ValueError("Invalid structure input.")

    monkeypatch.setattr(
        extraction_service,
        "analyze_policy_structure",
        fail_structure,
    )

    extract_registered_document(
        document.id,
        storage=FakeDocumentStorage(content),
    )

    document.refresh_from_db()
    assert document.status == PolicyDocument.Status.PARTIAL
    assert document.extraction_error == "STRUCTURE_ANALYSIS_FAILED"
    assert document.extraction_result["structure"] == {
        "schema_version": 1,
        "status": "FAILED",
        "error_code": "STRUCTURE_ANALYSIS_FAILED",
    }
