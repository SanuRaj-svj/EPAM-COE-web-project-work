import os
import uuid

import pytest
from rest_framework.test import APIClient
from django.contrib.auth.models import Group, User
from django.core.management import call_command

from policy_intelligence.models import (
    ClauseAttribute,
    ClauseEvidence,
    ExtractionJob,
    Insurer,
    InsuranceProduct,
    PolicyClause,
    PolicyDocument,
    PolicySection,
    PolicyVersion,
)


@pytest.fixture
def api_client(monkeypatch):
    monkeypatch.setenv("RFI_API_KEY", "test-policy-key")
    client = APIClient()
    client.credentials(HTTP_X_API_KEY="test-policy-key")
    return client


def _create_fixture():
    document = PolicyDocument.objects.create(
        insurer_name="ICICI Lombard",
        product_name="Elevate",
        policy_version="V1",
        effective_from="2026-01-01",
        original_filename="elevate.pdf",
        content_type="application/pdf",
        file_size_bytes=100,
        sha256=uuid.uuid4().hex,
        storage_key=f"{uuid.uuid4()}.pdf",
        status=PolicyDocument.Status.COMPLETED,
    )
    insurer = Insurer.objects.create(name="ICICI Lombard")
    product = InsuranceProduct.objects.create(
        insurer=insurer,
        name="Elevate",
    )
    PolicyVersion.objects.create(
        product=product,
        version="V1",
        effective_from="2026-01-01",
        source_document=document,
    )
    section = PolicySection.objects.create(
        document=document,
        section_key="SECTION-1",
        node_type="SECTION",
        heading="Benefits",
        numbering="1",
        level=1,
        page_start=1,
        page_end=1,
        confidence=1.0,
    )
    approved = PolicyClause.objects.create(
        document=document,
        section=section,
        candidate_id="CLAUSE-APPROVED",
        clause_number="1.",
        exact_text="Coverage includes hospitalization expenses.",
        normalized_text="Coverage includes hospitalization expenses.",
        page_start=1,
        page_end=1,
        primary_category="COVERAGE",
        classification_confidence=0.95,
        review_status="APPROVED",
    )
    PolicyClause.objects.create(
        document=document,
        section=section,
        candidate_id="CLAUSE-PENDING",
        clause_number="2.",
        exact_text="Waiting period of 30 days.",
        normalized_text="Waiting period of 30 days.",
        page_start=1,
        page_end=1,
        primary_category="WAITING_PERIOD",
        classification_confidence=0.70,
        review_status="PENDING",
    )
    ClauseAttribute.objects.create(
        clause=approved,
        attributes={"amount": None, "currency": None},
    )
    ClauseEvidence.objects.create(
        clause=approved,
        page_number=1,
        source_kind="PDF_TEXT",
        start_offset=0,
        end_offset=41,
        excerpt="Coverage includes hospitalization expenses.",
    )
    job = ExtractionJob.objects.create(
        document=document,
        status=ExtractionJob.Status.COMPLETED,
        attempt=1,
        result={"candidate_count": 2},
    )
    return document, product, approved, job


@pytest.mark.django_db
def test_policy_list_create_and_filter(api_client):
    _, product, _, _ = _create_fixture()

    response = api_client.get(
        "/api/policy/v1/policies/?insurer=ICICI&page_size=10"
    )
    assert response.status_code == 200
    assert response.data["count"] == 1
    assert response.data["results"][0]["policy_id"] == product.id


@pytest.mark.django_db
def test_policy_versions_are_paginated(api_client):
    _, product, _, _ = _create_fixture()

    response = api_client.get(
        f"/api/policy/v1/policies/{product.id}/versions/?page_size=5"
    )
    assert response.status_code == 200
    assert response.data["count"] == 1
    assert response.data["results"][0]["version"] == "V1"


@pytest.mark.django_db
def test_policy_clauses_exclude_unapproved_by_default(api_client):
    _, product, _, _ = _create_fixture()

    response = api_client.get(
        f"/api/policy/v1/policies/{product.id}/clauses/"
    )
    assert response.status_code == 200
    assert response.data["count"] == 1
    assert response.data["results"][0]["clause_id"] == "CLAUSE-APPROVED"


@pytest.mark.django_db
def test_clause_detail_evidence_and_search(api_client):
    _, _, approved, _ = _create_fixture()

    detail = api_client.get(
        "/api/policy/v1/clauses/CLAUSE-APPROVED/"
    )
    assert detail.status_code == 200
    assert detail.data["clause"]["attributes"]["amount"] is None

    evidence = api_client.get(
        "/api/policy/v1/clauses/CLAUSE-APPROVED/evidence/"
    )
    assert evidence.status_code == 200
    assert evidence.data["evidence"][0]["page_number"] == 1

    search = api_client.get(
        "/api/policy/v1/clauses/search/?q=hospitalization&category=coverage"
    )
    assert search.status_code == 200
    assert search.data["count"] == 1


@pytest.mark.django_db
def test_unapproved_clause_is_hidden_and_job_is_available(api_client):
    _, _, _, job = _create_fixture()

    detail = api_client.get(
        "/api/policy/v1/clauses/CLAUSE-PENDING/"
    )
    assert detail.status_code == 403

    job_response = api_client.get(
        f"/api/policy/v1/extraction-jobs/{job.id}/"
    )
    assert job_response.status_code == 200
    assert job_response.data["job"]["status"] == "COMPLETED"


@pytest.mark.django_db
def test_api_rejects_missing_or_invalid_api_key(api_client):
    _, _, _, _ = _create_fixture()
    anonymous = APIClient()

    response = anonymous.get("/api/policy/v1/policies/")
    assert response.status_code == 403


@pytest.mark.django_db
def test_team2_endpoint_filters_approved_clauses(api_client):
    _create_fixture()

    response = api_client.get(
        "/api/policy/v1/integrations/team2/clauses/"
        "?insurer=ICICI%20Lombard&product=Elevate&"
        "version=V1&applicable_date=2026-06-01"
    )

    assert response.status_code == 200
    assert response.data["consumer"] == "team2"
    assert response.data["count"] == 1
    assert response.data["results"][0]["clause_id"] == "CLAUSE-APPROVED"


@pytest.mark.django_db
def test_team2_endpoint_rejects_missing_identity(api_client):
    response = api_client.get(
        "/api/policy/v1/integrations/team2/clauses/"
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_pending_review_requires_reviewer_role(api_client):
    document, _, _, _ = _create_fixture()

    denied = api_client.get(
        f"/api/policy/v1/documents/{document.id}/review/"
    )
    assert denied.status_code == 403

    reviewer = User.objects.create_user(
        username="reviewer",
        password="test-password",
    )
    reviewer.groups.add(
        Group.objects.get_or_create(name="policy_reviewer")[0]
    )
    authenticated = APIClient()
    authenticated.force_authenticate(user=reviewer)

    allowed = authenticated.get(
        f"/api/policy/v1/documents/{document.id}/review/"
    )
    assert allowed.status_code == 200
    assert allowed.data["count"] == 1


@pytest.mark.django_db
def test_clause_review_requires_approver_role(api_client):
    document, _, _, _ = _create_fixture()
    url = f"/api/policy/v1/documents/{document.id}/clauses/review/"

    denied = api_client.post(
        url,
        {
            "candidate_id": "CLAUSE-PENDING",
            "status": "APPROVED",
            "reason": "Evidence verified",
        },
        format="json",
    )
    assert denied.status_code == 403

    approver = User.objects.create_user(
        username="approver",
        password="test-password",
    )
    approver.groups.add(
        Group.objects.get_or_create(name="policy_approver")[0]
    )
    authenticated = APIClient()
    authenticated.force_authenticate(user=approver)

    allowed = authenticated.post(
        url,
        {
            "candidate_id": "CLAUSE-PENDING",
            "status": "APPROVED",
            "reason": "Evidence verified",
        },
        format="json",
    )
    assert allowed.status_code == 200
    assert allowed.data["status"] == "APPROVED"


@pytest.mark.django_db
def test_configure_policy_user_command_assigns_role():
    call_command(
        "configure_policy_user",
        username="configured-reviewer",
        email="reviewer@example.test",
        role="policy_reviewer",
        password="test-password",
    )

    user = User.objects.get(username="configured-reviewer")
    assert user.check_password("test-password")
    assert user.groups.filter(name="policy_reviewer").exists()
