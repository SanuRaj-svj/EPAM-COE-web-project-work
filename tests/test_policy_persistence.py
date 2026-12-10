import uuid

import pytest
from django.db import transaction

from policy_intelligence.models import (
    ClauseEvidence,
    PolicyClause,
    PolicyDocument,
)
from policy_intelligence.page_schema import (
    PDFExtractionResult,
    PageExtractionRecord,
)
from policy_intelligence.persistence_service import persist_policy_structure
from policy_intelligence.structure_pipeline import analyze_policy_structure


def _document():
    return PolicyDocument.objects.create(
        insurer_name="Test Insurer",
        product_name="Test Product",
        policy_version="V1",
        effective_from="2026-01-01",
        effective_to="2026-12-31",
        original_filename="policy.pdf",
        content_type="application/pdf",
        file_size_bytes=10,
        sha256=uuid.uuid4().hex,
        storage_key=f"{uuid.uuid4()}.pdf",
        status=PolicyDocument.Status.COMPLETED,
    )


def _structure(text: str):
    extraction = PDFExtractionResult(
        document_id=uuid.uuid4(),
        status="COMPLETED",
        pages=[
            PageExtractionRecord(
                page_number=1,
                text=text,
                status="SUCCESS",
            )
        ],
    )
    result = analyze_policy_structure(extraction)
    result.document_id = extraction.document_id
    return result


@pytest.mark.django_db
def test_persist_policy_structure_creates_relational_entities():
    document = _document()
    structure = _structure(
        "1. The deductible is Rs 10000.\n"
        "Coverage applies subject to Clause 1."
    )
    structure.document_id = document.id
    for page in structure.normalized_document.pages:
        page.document_id = document.id

    persisted = persist_policy_structure(document, structure)

    assert persisted["status"] == "PERSISTED"
    assert document.persisted_clauses.exists()
    assert document.persisted_pages.exists()
    assert document.extraction_jobs.count() == 1
    assert ClauseEvidence.objects.filter(
        clause__document=document
    ).exists()
    assert PolicyClause.objects.filter(document=document).count() >= 1


@pytest.mark.django_db
def test_completed_persistence_is_idempotent():
    document = _document()
    structure = _structure("1. Coverage includes hospitalization.")
    structure.document_id = document.id

    first = persist_policy_structure(document, structure)
    second = persist_policy_structure(document, structure)

    assert first["status"] == "PERSISTED"
    assert second["status"] == "ALREADY_PERSISTED"
    assert document.persisted_clauses.count() == 1
    assert document.extraction_jobs.count() == 1


@pytest.mark.django_db
def test_duplicate_processing_does_not_overwrite_an_older_version():
    document = _document()
    structure = _structure("1. Waiting period is 24 months.")
    structure.document_id = document.id

    persist_policy_structure(document, structure)
    original_version = document.policy_version_record

    second = persist_policy_structure(document, structure)

    document.refresh_from_db()
    assert second["status"] == "ALREADY_PERSISTED"
    assert document.policy_version_record.id == original_version.id
