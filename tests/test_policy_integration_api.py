import os
import uuid
from datetime import datetime

import pytest
from rest_framework.test import APIClient
from django.contrib.auth.models import Group, User
from django.core.management import call_command

from auth_api.authentication import ReviewerCookieJWTAuthentication
from auth_api.principal import ReviewerPrincipal
from policy_intelligence.audit_service import get_policy_audit_actor
from policy_intelligence.models import (
    ClauseAttribute,
    ClauseEvidence,
    ClauseReviewAudit,
    ExtractionJob,
    Insurer,
    InsuranceProduct,
    PolicyClause,
    PolicyDocument,
    PolicySection,
    PolicyVersion,
    ReviewHistory,
)
from policy_intelligence.views import (
    ClauseReviewView,
    PolicyClauseReviewHistoryView,
    PolicyDocumentExtractionView,
    PolicyPendingReviewListView,
    PolicyReviewerDocumentDetailView,
    PolicyReviewerDocumentListView,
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


def _reviewer_principal(*, role="REVIEWER", account_status="ACTIVE", reviewer_id=None):
    return ReviewerPrincipal(
        reviewer_id=str(reviewer_id or uuid.uuid4()),
        official_email=f"{role.lower()}@example.org",
        full_name="Policy Actor",
        contact_number="9999999999",
        organization_name="Sample Insurer",
        department="Claims",
        employee_id="EMP-1",
        role=role,
        account_status=account_status,
    )


def test_policy_review_endpoints_explicitly_use_cookie_jwt_authentication():
    assert ClauseReviewView.authentication_classes == [ReviewerCookieJWTAuthentication]
    assert PolicyPendingReviewListView.authentication_classes == [ReviewerCookieJWTAuthentication]
    assert PolicyDocumentExtractionView.authentication_classes == [ReviewerCookieJWTAuthentication]


def test_audit_actor_helper_supports_only_reviewer_principal_and_django_user():
    reviewer_id = str(uuid.uuid4())
    principal = _reviewer_principal(reviewer_id=reviewer_id)
    assert get_policy_audit_actor(principal) == f"reviewer:{reviewer_id}"
    assert get_policy_audit_actor(User(username="legacy-user")) == "legacy-user"

    class ArbitraryIdentity:
        def get_username(self):
            return "untrusted"

    with pytest.raises(ValueError):
        get_policy_audit_actor(ArbitraryIdentity())


@pytest.mark.django_db
def test_pending_review_requires_active_reviewer_principal(api_client):
    document, _, _, _ = _create_fixture()
    url = f"/api/policy/v1/documents/{document.id}/review/"

    denied = api_client.get(url)
    assert denied.status_code == 403

    django_user = User.objects.create_user(
        username="legacy-reviewer",
        password="test-password",
    )
    legacy_client = APIClient()
    legacy_client.force_authenticate(user=django_user)
    assert legacy_client.get(url).status_code == 403

    reviewer = _reviewer_principal(role="REVIEWER")
    authenticated = APIClient()
    authenticated.force_authenticate(user=reviewer)
    allowed = authenticated.get(url)
    assert allowed.status_code == 200
    assert allowed.data["count"] == 1

    admin_client = APIClient()
    admin_client.force_authenticate(user=_reviewer_principal(role="ADMIN"))
    assert admin_client.get(url).status_code == 200

    uploader_client = APIClient()
    uploader_client.force_authenticate(user=_reviewer_principal(role="UPLOADER"))
    assert uploader_client.get(url).status_code == 403

    suspended_client = APIClient()
    suspended_client.force_authenticate(
        user=_reviewer_principal(role="REVIEWER", account_status="SUSPENDED")
    )
    assert suspended_client.get(url).status_code == 403


@pytest.mark.django_db
def test_clause_review_requires_allowlisted_active_admin_and_unified_audit_actor(
    api_client,
    monkeypatch,
):
    document, _, _, _ = _create_fixture()
    url = f"/api/policy/v1/documents/{document.id}/clauses/review/"
    payload = {
        "candidate_id": "CLAUSE-PENDING",
        "status": "APPROVED",
        "reason": "Evidence verified",
    }

    denied = api_client.post(url, payload, format="json")
    assert denied.status_code == 403

    reviewer_client = APIClient()
    reviewer_client.force_authenticate(user=_reviewer_principal(role="REVIEWER"))
    assert reviewer_client.post(url, payload, format="json").status_code == 403

    approver_id = str(uuid.uuid4())
    approver = _reviewer_principal(role="ADMIN", reviewer_id=approver_id)
    approver_client = APIClient()
    approver_client.force_authenticate(user=approver)

    monkeypatch.delenv("POLICY_APPROVER_REVIEWER_IDS", raising=False)
    assert approver_client.post(url, payload, format="json").status_code == 403

    monkeypatch.setenv(
        "POLICY_APPROVER_REVIEWER_IDS",
        f"not-a-uuid, {approver_id}",
    )
    allowed = approver_client.post(url, payload, format="json")
    assert allowed.status_code == 200
    assert allowed.data["status"] == "APPROVED"

    expected_actor = f"reviewer:{approver_id}"
    audit = ClauseReviewAudit.objects.get(
        document=document,
        candidate_id="CLAUSE-PENDING",
    )
    history = ReviewHistory.objects.get(
        document=document,
        candidate_id="CLAUSE-PENDING",
    )
    assert audit.reviewer == expected_actor
    assert history.reviewer == expected_actor
    assert audit.previous_status == "PENDING"
    assert audit.new_status == "APPROVED"
    assert audit.reason == "Evidence verified"
    assert history.previous_status == "PENDING"
    assert history.new_status == "APPROVED"
    assert history.reason == "Evidence verified"
    assert PolicyClause.objects.get(
        document=document,
        candidate_id="CLAUSE-PENDING",
    ).review_status == "APPROVED"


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


def _review_client(*, role="REVIEWER", account_status="ACTIVE", reviewer_id=None):
    client = APIClient()
    client.force_authenticate(
        user=_reviewer_principal(
            role=role,
            account_status=account_status,
            reviewer_id=reviewer_id,
        )
    )
    return client


def _create_clause(
    document,
    candidate_id,
    *,
    clause_number="1.1",
    exact_text="Clause wording.",
    normalized_text=None,
    category="COVERAGE",
    status="PENDING",
    page_start=1,
    page_end=1,
):
    return PolicyClause.objects.create(
        document=document,
        candidate_id=candidate_id,
        clause_number=clause_number,
        exact_text=exact_text,
        normalized_text=normalized_text or exact_text,
        page_start=page_start,
        page_end=page_end,
        primary_category=category,
        classification_confidence=0.8,
        review_status=status,
    )


def _create_document(label, *, policy_version="V1"):
    return PolicyDocument.objects.create(
        insurer_name=f"Insurer {label}",
        product_name=f"Product {label}",
        policy_version=policy_version,
        effective_from="2026-01-01" if policy_version else None,
        original_filename=f"{label}.pdf",
        content_type="application/pdf",
        file_size_bytes=100,
        sha256=uuid.uuid4().hex,
        storage_key=f"{uuid.uuid4()}.pdf",
        status=PolicyDocument.Status.COMPLETED,
    )


def test_new_policy_reviewer_endpoints_use_cookie_jwt_and_reviewer_permission():
    assert PolicyReviewerDocumentListView.authentication_classes == [
        ReviewerCookieJWTAuthentication
    ]
    assert PolicyReviewerDocumentDetailView.authentication_classes == [
        ReviewerCookieJWTAuthentication
    ]
    assert PolicyClauseReviewHistoryView.authentication_classes == [
        ReviewerCookieJWTAuthentication
    ]
    assert PolicyPendingReviewListView.authentication_classes == [
        ReviewerCookieJWTAuthentication
    ]
    assert PolicyReviewerDocumentListView.permission_classes[0].__name__ == (
        "PolicyReviewerPermission"
    )
    assert PolicyReviewerDocumentDetailView.permission_classes[0].__name__ == (
        "PolicyReviewerPermission"
    )
    assert PolicyClauseReviewHistoryView.permission_classes[0].__name__ == (
        "PolicyReviewerPermission"
    )
    assert PolicyPendingReviewListView.permission_classes[0].__name__ == (
        "PolicyReviewerPermission"
    )


@pytest.mark.django_db
def test_policy_document_overview_list_and_detail_for_reviewer():
    document, _, _, _ = _create_fixture()
    _create_clause(document, "CLAUSE-NEEDS-REVIEW", status="NEEDS_REVIEW")
    _create_clause(document, "CLAUSE-REJECTED", status="REJECTED")
    blank_doc = _create_document("No Version/Blank", policy_version="")
    client = _review_client(role="REVIEWER")

    listing = client.get("/api/policy/v1/reviewer/documents/?page_size=10")
    assert listing.status_code == 200
    assert listing.data["success"] is True
    assert listing.data["count"] == 2
    assert listing.data["page"] == 1
    assert listing.data["page_size"] == 10
    assert listing.data["pages"] == 1

    by_id = {row["document_id"]: row for row in listing.data["results"]}
    row = by_id[str(document.id)]
    assert row["insurer_name"] == "ICICI Lombard"
    assert row["product_name"] == "Elevate"
    assert row["policy_version"] == "V1"
    assert row["effective_from"] == "2026-01-01"
    assert row["effective_to"] is None
    assert row["original_filename"] == "elevate.pdf"
    assert row["status"] == PolicyDocument.Status.COMPLETED
    assert row["page_count"] is None
    assert row["clause_counts"] == {
        "PENDING": 1,
        "NEEDS_REVIEW": 1,
        "APPROVED": 1,
        "REJECTED": 1,
    }
    assert "created_at" in row
    assert "id" not in row
    assert "storage_key" not in row
    assert "sha256" not in row
    assert "extraction_result" not in row

    blank_row = by_id[str(blank_doc.id)]
    assert blank_row["policy_version"] == ""
    assert blank_row["effective_from"] is None
    assert blank_row["effective_to"] is None

    detail = client.get(
        f"/api/policy/v1/reviewer/documents/{document.id}/"
    )
    assert detail.status_code == 200
    assert detail.data["success"] is True
    assert detail.data["document"] == row

    missing = client.get(
        f"/api/policy/v1/reviewer/documents/{uuid.uuid4()}/"
    )
    assert missing.status_code == 404
    assert missing.data["status"] == "DOCUMENT_NOT_FOUND"


@pytest.mark.django_db
def test_policy_reviewer_document_endpoints_reject_anonymous_uploader_and_suspended():
    document, _, _, _ = _create_fixture()
    list_url = "/api/policy/v1/reviewer/documents/"
    detail_url = f"/api/policy/v1/reviewer/documents/{document.id}/"
    review_url = f"/api/policy/v1/documents/{document.id}/review/"
    history_url = (
        f"/api/policy/v1/documents/{document.id}/clauses/CLAUSE-PENDING/history/"
    )

    anonymous = APIClient()
    for url in (list_url, detail_url, review_url, history_url):
        assert anonymous.get(url).status_code == 403

    uploader = _review_client(role="UPLOADER")
    for url in (list_url, detail_url, review_url, history_url):
        assert uploader.get(url).status_code == 403

    suspended = _review_client(role="REVIEWER", account_status="SUSPENDED")
    for url in (list_url, detail_url, review_url, history_url):
        assert suspended.get(url).status_code == 403

    active_reviewer = _review_client(role="REVIEWER")
    assert active_reviewer.get(list_url).status_code == 200
    assert active_reviewer.get(detail_url).status_code == 200
    assert active_reviewer.get(review_url).status_code == 200
    assert active_reviewer.get(history_url).status_code == 200

    active_admin = _review_client(role="ADMIN")
    for url in (list_url, detail_url, review_url, history_url):
        assert active_admin.get(url).status_code == 200


@pytest.mark.django_db
def test_policy_clause_queue_pagination_search_and_filters():
    document, _, _, _ = _create_fixture()
    _create_clause(
        document,
        "CLAUSE-SEARCH-ONE",
        clause_number="3.1",
        exact_text="Hospitalization expenses are covered after alpha review.",
        category="COVERAGE",
        status="NEEDS_REVIEW",
        page_start=2,
    )
    _create_clause(
        document,
        "CLAUSE-SEARCH-TWO",
        clause_number="4.2",
        exact_text="Beta exclusion wording for a specific treatment.",
        category="EXCLUSION",
        status="PENDING",
        page_start=3,
    )
    client = _review_client(role="REVIEWER")
    url = f"/api/policy/v1/documents/{document.id}/review/"

    default_queue = client.get(url)
    assert default_queue.status_code == 200
    assert default_queue.data["success"] is True
    assert default_queue.data["count"] == 3
    assert default_queue.data["page"] == 1
    assert default_queue.data["page_size"] == 20
    assert default_queue.data["pages"] == 1
    assert [row["clause_id"] for row in default_queue.data["results"]] == [
        "CLAUSE-PENDING",
        "CLAUSE-SEARCH-ONE",
        "CLAUSE-SEARCH-TWO",
    ]

    paginated = client.get(f"{url}?page=2&page_size=1")
    assert paginated.status_code == 200
    assert paginated.data["count"] == 3
    assert paginated.data["page"] == 2
    assert paginated.data["page_size"] == 1
    assert paginated.data["pages"] == 3
    assert [row["clause_id"] for row in paginated.data["results"]] == [
        "CLAUSE-SEARCH-ONE"
    ]

    clamped = client.get(f"{url}?page=1&page_size=1000")
    assert clamped.status_code == 200
    assert clamped.data["page_size"] == 100
    assert clamped.data["count"] == 3

    bad_page = client.get(f"{url}?page=abc")
    assert bad_page.status_code == 400
    assert bad_page.data["status"] == "INVALID_REQUEST"

    by_text = client.get(f"{url}?search=HOSPITALIZATION")
    assert by_text.status_code == 200
    assert [row["clause_id"] for row in by_text.data["results"]] == [
        "CLAUSE-SEARCH-ONE"
    ]

    by_candidate = client.get(f"{url}?search=SEARCH-TWO")
    assert by_candidate.status_code == 200
    assert [row["clause_id"] for row in by_candidate.data["results"]] == [
        "CLAUSE-SEARCH-TWO"
    ]

    by_number_search = client.get(f"{url}?search=4.2")
    assert by_number_search.status_code == 200
    assert [row["clause_id"] for row in by_number_search.data["results"]] == [
        "CLAUSE-SEARCH-TWO"
    ]

    by_clause_number = client.get(f"{url}?clause_number=3.1")
    assert by_clause_number.status_code == 200
    assert [row["clause_id"] for row in by_clause_number.data["results"]] == [
        "CLAUSE-SEARCH-ONE"
    ]

    by_category = client.get(f"{url}?primary_category=exclusion")
    assert by_category.status_code == 200
    assert [row["clause_id"] for row in by_category.data["results"]] == [
        "CLAUSE-SEARCH-TWO"
    ]

    approved_only = client.get(f"{url}?review_status=APPROVED")
    assert approved_only.status_code == 200
    assert [row["clause_id"] for row in approved_only.data["results"]] == [
        "CLAUSE-APPROVED"
    ]

    explicit_queue = client.get(f"{url}?review_status=needs_review,pending")
    assert explicit_queue.status_code == 200
    assert explicit_queue.data["count"] == 3

    invalid_status = client.get(f"{url}?review_status=ARCHIVED")
    assert invalid_status.status_code == 400
    assert invalid_status.data["status"] == "INVALID_REQUEST"

    long_search = client.get(f"{url}?search={'x' * 201}")
    assert long_search.status_code == 400
    assert long_search.data["status"] == "INVALID_REQUEST"


@pytest.mark.django_db
def test_policy_clause_queue_never_returns_other_document_clauses():
    first = _create_document("First")
    second = _create_document("Second")
    _create_clause(
        first,
        "CLAUSE-FIRST",
        exact_text="Unique first document wording.",
        status="PENDING",
    )
    _create_clause(
        second,
        "CLAUSE-SECOND",
        exact_text="Unique second document wording.",
        status="PENDING",
    )
    _create_clause(
        second,
        "CLAUSE-SECOND-APPROVED",
        exact_text="Second approved wording.",
        status="APPROVED",
    )
    client = _review_client(role="REVIEWER")
    url = f"/api/policy/v1/documents/{first.id}/review/"

    listing = client.get(url)
    assert listing.status_code == 200
    assert listing.data["count"] == 1
    assert [row["clause_id"] for row in listing.data["results"]] == [
        "CLAUSE-FIRST"
    ]

    cross_search = client.get(f"{url}?search=second")
    assert cross_search.status_code == 200
    assert cross_search.data["count"] == 0
    assert cross_search.data["results"] == []

    cross_status = client.get(f"{url}?review_status=APPROVED")
    assert cross_status.status_code == 200
    assert cross_status.data["count"] == 0

    missing_document = client.get(
        f"/api/policy/v1/documents/{uuid.uuid4()}/review/"
    )
    assert missing_document.status_code == 404
    assert missing_document.data["status"] == "DOCUMENT_NOT_FOUND"


@pytest.mark.django_db
def test_policy_clause_review_history_is_document_and_clause_scoped():
    first = _create_document("History First")
    second = _create_document("History Second")
    _create_clause(first, "SHARED-CLAUSE", status="NEEDS_REVIEW")
    _create_clause(second, "SHARED-CLAUSE", status="NEEDS_REVIEW")
    first_audit = ClauseReviewAudit.objects.create(
        document=first,
        candidate_id="SHARED-CLAUSE",
        reviewer="reviewer:first-actor",
        previous_status="NEEDS_REVIEW",
        new_status="APPROVED",
        reason="First document approval reason.",
    )
    ClauseReviewAudit.objects.create(
        document=second,
        candidate_id="SHARED-CLAUSE",
        reviewer="reviewer:second-actor",
        previous_status="NEEDS_REVIEW",
        new_status="REJECTED",
        reason="Second document rejection reason.",
    )
    ReviewHistory.objects.create(
        document=first,
        candidate_id="SHARED-CLAUSE",
        reviewer="reviewer:first-actor",
        previous_status="NEEDS_REVIEW",
        new_status="APPROVED",
        reason="Duplicate history row must not be returned.",
    )
    client = _review_client(role="REVIEWER")

    response = client.get(
        f"/api/policy/v1/documents/{first.id}/clauses/SHARED-CLAUSE/history/"
    )
    assert response.status_code == 200
    assert response.data["success"] is True
    assert response.data["document_id"] == str(first.id)
    assert response.data["clause_id"] == "SHARED-CLAUSE"
    assert response.data["count"] == 1
    assert len(response.data["history"]) == 1
    entry = response.data["history"][0]
    assert entry["clause_id"] == "SHARED-CLAUSE"
    assert entry["previous_status"] == "NEEDS_REVIEW"
    assert entry["new_status"] == "APPROVED"
    assert entry["reviewer"] == "reviewer:first-actor"
    assert entry["reason"] == "First document approval reason."
    assert (
        datetime.fromisoformat(entry["timestamp"]).timestamp()
        == first_audit.created_at.timestamp()
    )
    assert set(entry.keys()) == {
        "clause_id",
        "previous_status",
        "new_status",
        "reviewer",
        "reason",
        "timestamp",
    }

    clause_only_in_second = client.get(
        f"/api/policy/v1/documents/{first.id}/clauses/SECOND-ONLY/history/"
    )
    assert clause_only_in_second.status_code == 404
    assert clause_only_in_second.data["status"] == "CLAUSE_NOT_FOUND"

    _create_clause(second, "SECOND-ONLY")
    contains_cross = client.get(
        f"/api/policy/v1/documents/{first.id}/clauses/SECOND-ONLY/history/"
    )
    assert contains_cross.status_code == 404
    assert contains_cross.data["status"] == "CLAUSE_NOT_FOUND"

    missing_document = client.get(
        f"/api/policy/v1/documents/{uuid.uuid4()}/clauses/SHARED-CLAUSE/history/"
    )
    assert missing_document.status_code == 404
    assert missing_document.data["status"] == "DOCUMENT_NOT_FOUND"


@pytest.mark.django_db
def test_clause_review_requires_non_empty_reason_for_approval_and_rejection(
    monkeypatch,
):
    document, _, _, _ = _create_fixture()
    _create_clause(document, "CLAUSE-REJECT-TARGET", status="PENDING")
    _create_clause(document, "CLAUSE-STATUS-TARGET", status="PENDING")
    approver_id = str(uuid.uuid4())
    monkeypatch.setenv("POLICY_APPROVER_REVIEWER_IDS", approver_id)
    client = _review_client(
        role="ADMIN",
        account_status="ACTIVE",
        reviewer_id=approver_id,
    )
    url = f"/api/policy/v1/documents/{document.id}/clauses/review/"

    invalid_payloads = [
        {"candidate_id": "CLAUSE-PENDING", "status": "APPROVED"},
        {"candidate_id": "CLAUSE-PENDING", "status": "APPROVED", "reason": ""},
        {"candidate_id": "CLAUSE-PENDING", "status": "APPROVED", "reason": "   "},
        {"candidate_id": "CLAUSE-PENDING", "status": "REJECTED"},
        {"candidate_id": "CLAUSE-PENDING", "status": "REJECTED", "reason": " \t "},
        {
            "candidate_id": "CLAUSE-PENDING",
            "status": "APPROVED",
            "reason": "x" * 501,
        },
    ]
    for payload in invalid_payloads:
        response = client.post(url, payload, format="json")
        assert response.status_code == 400
        assert response.data["success"] is False
        assert response.data["status"] == "INVALID_REQUEST"
        assert "reason" in response.data["errors"]

    assert not ClauseReviewAudit.objects.filter(document=document).exists()
    assert not ReviewHistory.objects.filter(document=document).exists()
    assert PolicyClause.objects.get(
        document=document,
        candidate_id="CLAUSE-PENDING",
    ).review_status == "PENDING"

    approved = client.post(
        url,
        {
            "candidate_id": "CLAUSE-PENDING",
            "status": "APPROVED",
            "reason": "  Verified policy wording.  ",
        },
        format="json",
    )
    assert approved.status_code == 200
    assert approved.data["status"] == "APPROVED"
    approved_audit = ClauseReviewAudit.objects.get(
        document=document,
        candidate_id="CLAUSE-PENDING",
    )
    assert approved_audit.reason == "Verified policy wording."
    assert approved_audit.reviewer == f"reviewer:{approver_id}"
    assert approved_audit.previous_status == "PENDING"
    assert approved_audit.new_status == "APPROVED"

    rejected = client.post(
        url,
        {
            "candidate_id": "CLAUSE-REJECT-TARGET",
            "status": "REJECTED",
            "reason": "Excludes this treatment explicitly.",
        },
        format="json",
    )
    assert rejected.status_code == 200
    assert rejected.data["status"] == "REJECTED"
    rejected_audit = ClauseReviewAudit.objects.get(
        document=document,
        candidate_id="CLAUSE-REJECT-TARGET",
    )
    assert rejected_audit.reviewer == f"reviewer:{approver_id}"
    assert rejected_audit.new_status == "REJECTED"

    needs_review = client.post(
        url,
        {
            "candidate_id": "CLAUSE-STATUS-TARGET",
            "status": "NEEDS_REVIEW",
            "reason": "",
        },
        format="json",
    )
    assert needs_review.status_code == 200
    assert needs_review.data["status"] == "NEEDS_REVIEW"
    assert ClauseReviewAudit.objects.get(
        document=document,
        candidate_id="CLAUSE-STATUS-TARGET",
    ).new_status == "NEEDS_REVIEW"

    history = client.get(
        f"/api/policy/v1/documents/{document.id}/clauses/CLAUSE-PENDING/history/"
    )
    assert history.status_code == 200
    assert history.data["count"] == 1
    assert history.data["history"][0]["reviewer"] == f"reviewer:{approver_id}"
    assert history.data["history"][0]["new_status"] == "APPROVED"
    assert history.data["history"][0]["reason"] == "Verified policy wording."


@pytest.mark.django_db
def test_unpublished_candidate_cannot_receive_approval(monkeypatch):
    document, _, _, _ = _create_fixture()
    cid = "NOT-PERSISTED"
    document.extraction_result = {"structure": {"result": {"clause_candidates": [{"candidate_id": cid}]}}}
    document.save(update_fields=["extraction_result"])
    actor = str(uuid.uuid4())
    monkeypatch.setenv("POLICY_APPROVER_REVIEWER_IDS", actor)
    client = APIClient()
    client.force_authenticate(user=_reviewer_principal(role="ADMIN", reviewer_id=actor))
    url = f"/api/policy/v1/documents/{document.id}/clauses/review/"
    result = client.post(url, dict(candidate_id=cid, status="APPROVED", reason="Reviewed by admin"), format="json")
    assert result.status_code == 409
    assert result.data["status"] == "CLAUSE_NOT_PUBLISHED"
    for model in (ReviewHistory, ClauseReviewAudit):
        assert not model.objects.filter(document=document, candidate_id=cid).exists()
    PolicyClause.objects.filter(document=document, candidate_id="CLAUSE-PENDING").update(review_status="NEEDS_REVIEW")
    result = client.post(url, dict(candidate_id="CLAUSE-PENDING", status="APPROVED", reason="Evidence verified"),
                         format="json")
    assert result.status_code == 200
    assert ReviewHistory.objects.get(document=document, candidate_id="CLAUSE-PENDING").previous_status == "NEEDS_REVIEW"
