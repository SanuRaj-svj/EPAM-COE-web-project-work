import os
from unittest.mock import patch
import uuid

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from auth_api.principal import ReviewerPrincipal
from integration.service import IntegrationError
from policy_intelligence.models import PolicyClause, PolicyDocument


class GenerateRFITests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()
        self.env_patch = patch.dict(os.environ, {"RFI_API_KEY": "test-secret"})
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.client.credentials(HTTP_X_API_KEY="test-secret")

    @patch("rfi_api.views.process_case_pipeline")
    def test_accepts_case_id(self, mocked):
        payload = {
            "overall_status": "RFI_REQUIRED",
            "case_id": "6a095560-7a9c-40ed-8282-bf34f09d4dd2",
        }
        mocked.return_value = {
            "success": True,
            "status": "ALREADY_EXISTS",
            "rfi_record": {"case_id": payload["case_id"], "rfi_payload": payload},
        }
        response = self.client.post(
            "/api/rfi/generate/",
            {"case_id": payload["case_id"]},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, payload)
        mocked.assert_called_once_with(case_id=payload["case_id"], case_number=None)

    @patch("rfi_api.views.process_case_pipeline")
    def test_accepts_case_number(self, mocked):
        payload = {"overall_status": "RFI_REQUIRED", "case_number": "SP-02-001"}
        mocked.return_value = {
            "success": True,
            "status": "CREATED",
            "rfi_record": {"rfi_payload": payload},
            "_http_status": 201,
        }
        response = self.client.post(
            "/api/rfi/generate/",
            {"case_number": "SP-02-001"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data, payload)
        mocked.assert_called_once_with(case_id=None, case_number="SP-02-001")

    @patch("rfi_api.views.process_case_pipeline")
    @patch("rfi_api.views.intake_uploaded_case")
    def test_uploads_files_and_starts_pipeline(self, intake_mock, pipeline_mock):
        upload = SimpleUploadedFile(
            "discharge_summary.pdf",
            b"synthetic document content",
            content_type="application/pdf",
        )
        intake_mock.return_value = {"uploaded": ["discharge_summary.pdf"]}
        pipeline_mock.return_value = {
            "success": True,
            "status": "PENDING_HUMAN_REVIEW",
            "case_number": "SP-02-002",
            "_http_status": 202,
        }
        response = self.client.post(
            "/api/rfi/generate/",
            {"case_number": "SP-02-002", "files": [upload]},
            format="multipart",
        )
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data["intake"], {"uploaded": ["discharge_summary.pdf"]})
        intake_mock.assert_called_once()
        pipeline_mock.assert_called_once_with(case_id=None, case_number="SP-02-002")

    def test_requires_identifier(self):
        response = self.client.post("/api/rfi/generate/", {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_requires_api_key(self):
        client = APIClient()
        response = client.post(
            "/api/rfi/generate/",
            {"case_number": "SP-02-001"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_rejects_invalid_uuid(self):
        response = self.client.post(
            "/api/rfi/generate/",
            {"case_id": "not-a-uuid"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    @patch("rfi_api.views.process_case_pipeline")
    def test_pipeline_conflict_is_returned(self, mocked):
        mocked.side_effect = IntegrationError(
            409,
            "CASE_NOT_READY",
            "The case has not reached the completed stage.",
        )
        response = self.client.post(
            "/api/rfi/generate/",
            {"case_number": "SP-02-001"},
            format="json",
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["status"], "CASE_NOT_READY")

    @patch("rfi_api.views.connection")
    def test_health_check_does_not_require_api_key(self, mocked_connection):
        mocked_connection.cursor.return_value.__enter__.return_value.execute.return_value = None

        response = APIClient().get("/api/health/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "healthy")


class _MockQuery:
    def __init__(self, rows):
        self._rows = list(rows)

    def select(self, *_a, **_kw):
        return self

    def eq(self, col, val):
        self._rows = [r for r in self._rows if str(r.get(col)) == str(val)]
        return self

    def order(self, *_a, **_kw):
        return self

    def execute(self):
        return type("Resp", (), {"data": list(self._rows)})()


class _MockSupabase:
    def __init__(self, tables):
        self.tables = tables

    def table(self, name):
        return _MockQuery(self.tables.get(name, []))


class ReviewerDashboardAPITests(TestCase):
    def setUp(self):
        self.case_id = str(uuid.uuid4())
        self.reviewer = ReviewerPrincipal(
            reviewer_id=str(uuid.uuid4()),
            official_email="reviewer@insurer.org",
            full_name="Asha Reviewer",
            contact_number="9999999999",
            organization_name="Star Health",
            department="Claims",
            employee_id="REV-01",
            role="REVIEWER",
            account_status="ACTIVE",
        )
        self.uploader = ReviewerPrincipal(
            reviewer_id=str(uuid.uuid4()),
            official_email="coord@hospital.org",
            full_name="Hospital Coordinator",
            contact_number="8888888888",
            organization_name="City Hospital",
            department="Medical Records",
            employee_id="MED-01",
            role="UPLOADER",
            account_status="ACTIVE",
        )
        doc = PolicyDocument.objects.create(
            insurer_name="Sample Insurer",
            product_name="Elevate",
            policy_version="v1",
            effective_from="2025-01-01",
            original_filename="policy.pdf",
            file_size_bytes=100,
            sha256="a" * 64,
            storage_key="policy-documents/policy.pdf",
            status=PolicyDocument.Status.COMPLETED,
        )
        PolicyClause.objects.create(
            document=doc,
            candidate_id="C-101",
            clause_number="3.4",
            exact_text="Surgical repair of a hernia is covered when performed during hospitalisation.",
            normalized_text="Surgical repair of a hernia is covered when performed during hospitalisation.",
            page_start=7,
            page_end=7,
            primary_category="COVERAGE",
            review_status="APPROVED",
        )
        self.sb = _MockSupabase({
            "claims_cases": [
                {
                    "case_id": self.case_id,
                    "case_number": "SG050-REV-01",
                    "patient_pseudo_id": "PAT-101",
                    "hospital_reg_no": "City Hospital",
                    "package_code": "SG050",
                    "admission_date": "2026-12-01",
                    "discharge_date": "2026-12-03",
                    "pipeline_stage": "COMPLETED",
                    "total_documents": 1,
                    "created_at": "2026-12-10T10:00:00Z",
                    "master_fhir_bundle_json": {
                        "diagnoses": [
                            {
                                "name": "Right Inguinal Hernia",
                                "source_text": "Diagnosis: Right Inguinal Hernia",
                                "source_documents": ["Discharge_Summary.pdf"],
                            }
                        ],
                        "procedures": [],
                        "admission_date": "2026-12-01",
                        "discharge_date": "2026-12-03",
                    },
                    "case_audit_summary": {
                        "case_context": {
                            "insurer_name": "Sample Insurer",
                            "product_name": "Elevate",
                            "policy_version": "v1",
                            "applicable_date": "2026-12-01",
                        }
                    },
                }
            ],
            "claim_documents": [
                {
                    "doc_id": str(uuid.uuid4()),
                    "case_id": self.case_id,
                    "file_name": "Discharge_Summary.pdf",
                    "document_type": "DISCHARGE_SUMMARY",
                    "processing_status": "COMPLETED",
                    "document_status": "COMPLETED",
                    "redacted_ocr_json": {
                        "masked_text": "DISCHARGE SUMMARY\nDiagnosis: Right Inguinal Hernia",
                    },
                }
            ],
            "rfi_records": [],
        })

    def test_requires_reviewer_authentication_and_blocks_uploader(self):
        anon = APIClient()
        self.assertEqual(anon.get("/api/reviewer/cases/").status_code, 401)
        self.assertEqual(anon.get(f"/api/reviewer/cases/{self.case_id}/").status_code, 401)

        coord_client = APIClient()
        coord_client.force_authenticate(user=self.uploader)
        self.assertEqual(coord_client.get("/api/reviewer/cases/").status_code, 403)
        self.assertEqual(coord_client.get(f"/api/reviewer/cases/{self.case_id}/").status_code, 403)

    def test_stale_approval_failed_publication_and_retry(self):
        from integration.reviewer_service import evaluate_and_persist_reviewer_results as publish
        from integration.reviewer_service import get_reviewer_case_detail as detail
        state = _StatefulSupabase()
        state.tables.update(self.sb.tables)
        self.assertTrue(publish(state, self.case_id))
        first = detail(state, self.case_id)["evaluation_id"]
        self.assertTrue(first)
        clause = PolicyClause.objects.get(clause_number="3.4")
        clause.exact_text = "Revised: " + clause.exact_text
        clause.save(update_fields=["exact_text"])
        self.assertIsNone(detail(state, self.case_id)["evaluation_id"])
        with patch("integration.evidence_service.upsert_policy_match_result", return_value={}):
            with self.assertRaises(RuntimeError):
                publish(state, self.case_id)
        self.assertEqual(state.tables["claims_cases"][0]["case_audit_summary"]["sprint3_revision"], first)
        self.assertTrue(publish(state, self.case_id))
        self.assertNotEqual(detail(state, self.case_id)["evaluation_id"], first)
        self.assertEqual(len(state.tables["policy_match_results"]), 1)

    def test_reviewer_can_fetch_cases_and_team1_team2_team4_detail(self):
        from integration.reviewer_service import evaluate_and_persist_reviewer_results
        state = _StatefulSupabase()
        state.tables.update(self.sb.tables)
        self.sb = state
        self.assertTrue(evaluate_and_persist_reviewer_results(self.sb, self.case_id))
        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            list_resp = client.get("/api/reviewer/cases/")
            detail_resp = client.get(f"/api/reviewer/cases/{self.case_id}/")

        self.assertEqual(list_resp.status_code, 200)
        self.assertEqual(len(list_resp.data["cases"]), 1)
        self.assertEqual(list_resp.data["cases"][0]["case_number"], "SG050-REV-01")

        self.assertEqual(detail_resp.status_code, 200)
        self.assertEqual(detail_resp.data["policy"]["approved_clauses_count"], 1)
        self.assertEqual(detail_resp.data["policy"]["clauses"][0]["clause_number"], "3.4")

        team2 = detail_resp.data["team2_matching"]
        self.assertEqual(team2["clinical_facts"][0]["policy_match"]["status"], "SUPPORTED")
        self.assertEqual(team2["clinical_facts"][0]["policy_match"]["evidence_strength"], "SINGLE_SOURCE")

        team4 = detail_resp.data["team4_confidence"]
        self.assertIsNotNone(team4["admissibility_confidence_score"])
        self.assertEqual(team4["component_scores"]["policy_compliance"]["score"], 40)

    def test_policy_retrieval_is_scoped_per_case_without_cross_policy_mixing(self):
        other_case_id = str(uuid.uuid4())
        other_doc = PolicyDocument.objects.create(
            insurer_name="Other Insurer",
            product_name="Other Product",
            policy_version="v2",
            effective_from="2025-01-01",
            original_filename="other-policy.pdf",
            file_size_bytes=100,
            sha256="c" * 64,
            storage_key="policy-documents/other-policy.pdf",
            status=PolicyDocument.Status.COMPLETED,
        )
        PolicyClause.objects.create(
            document=other_doc,
            candidate_id="C-OTHER",
            clause_number="9.1",
            exact_text="Cosmetic procedures are excluded.",
            normalized_text="Cosmetic procedures are excluded.",
            page_start=2,
            page_end=2,
            primary_category="EXCLUSION",
            review_status="APPROVED",
        )
        self.sb.tables["claims_cases"].append({
            "case_id": other_case_id,
            "case_number": "OTHER-CASE-01",
            "pipeline_stage": "COMPLETED",
            "total_documents": 1,
            "created_at": "2026-12-11T10:00:00Z",
            "master_fhir_bundle_json": {
                "admission_date": "2026-12-01",
                "discharge_date": "2026-12-03",
                "diagnoses": [{"name": "Other diagnosis", "source_documents": ["Other.pdf"]}],
                "procedures": [],
            },
            "case_audit_summary": {
                "case_context": {
                    "insurer_name": "Other Insurer",
                    "product_name": "Other Product",
                    "policy_version": "v2",
                    "applicable_date": "2026-12-01",
                }
            },
        })
        self.sb.tables["claim_documents"].append({
            "doc_id": str(uuid.uuid4()),
            "case_id": other_case_id,
            "file_name": "Other.pdf",
            "processing_status": "COMPLETED",
            "document_status": "COMPLETED",
            "redacted_ocr_json": {"masked_text": "Other diagnosis"},
        })

        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            first_detail = client.get(f"/api/reviewer/cases/{self.case_id}/")
            second_detail = client.get(f"/api/reviewer/cases/{other_case_id}/")

        self.assertEqual(first_detail.status_code, 200)
        self.assertEqual(second_detail.status_code, 200)
        self.assertEqual(
            [c["clause_id"] for c in first_detail.data["policy"]["clauses"]],
            ["C-101"],
        )
        self.assertEqual(
            [c["clause_id"] for c in second_detail.data["policy"]["clauses"]],
            ["C-OTHER"],
        )
        self.assertEqual(first_detail.data["policy"]["product"], "Elevate")
        self.assertEqual(second_detail.data["policy"]["product"], "Other Product")

    def test_missing_policy_identity_fails_closed_without_global_fallback(self):
        unknown_case_id = str(uuid.uuid4())
        self.sb.tables["claims_cases"].append({
            "case_id": unknown_case_id,
            "case_number": "NO-POLICY-IDENTITY",
            "pipeline_stage": "COMPLETED",
            "total_documents": 1,
            "created_at": "2026-12-12T10:00:00Z",
            "master_fhir_bundle_json": {
                "admission_date": "2026-12-01",
                "diagnoses": [],
                "procedures": [],
            },
            "case_audit_summary": {},
        })
        self.sb.tables["claim_documents"].append({
            "doc_id": str(uuid.uuid4()),
            "case_id": unknown_case_id,
            "file_name": "Report.pdf",
            "processing_status": "COMPLETED",
            "document_status": "COMPLETED",
            "redacted_ocr_json": {"masked_text": "Report"},
        })

        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            detail = client.get(f"/api/reviewer/cases/{unknown_case_id}/")
            listing = client.get("/api/reviewer/cases/")

        self.assertEqual(detail.status_code, 200)
        self.assertFalse(detail.data["policy"]["available"])
        self.assertEqual(detail.data["policy"]["status"], "POLICY_IDENTITY_MISSING")
        self.assertEqual(detail.data["policy"]["clauses"], [])
        self.assertEqual(detail.data["policy"]["approved_clauses_count"], 0)
        self.assertIsNone(detail.data["team2_matching"])
        self.assertIsNone(detail.data["team4_confidence"])
        self.assertIn("policy identity", detail.data["evaluation_note"].lower())
        by_number = {c["case_number"]: c for c in listing.data["cases"]}
        self.assertEqual(by_number["NO-POLICY-IDENTITY"]["case_status"], "REVIEW_BLOCKED")
        self.assertIsNone(by_number["NO-POLICY-IDENTITY"]["policy_verification_status"])

    def test_policy_identity_date_mismatch_and_ambiguity_fail_closed(self):
        from integration.reviewer_service import _load_team1_clauses

        base_case = dict(self.sb.tables["claims_cases"][0])
        base_case["case_audit_summary"] = {
            "case_context": {
                **base_case["case_audit_summary"]["case_context"],
                "applicable_date": "2024-01-01",
            }
        }
        clauses, meta = _load_team1_clauses(base_case)
        self.assertEqual(clauses, [])
        self.assertFalse(meta["available"])
        self.assertEqual(meta["status"], "POLICY_VERSION_NOT_FOUND")

        PolicyDocument.objects.create(
            insurer_name="Sample Insurer",
            product_name="Elevate",
            policy_version="v1",
            effective_from="2025-01-01",
            original_filename="duplicate-policy.pdf",
            file_size_bytes=100,
            sha256="d" * 64,
            storage_key="policy-documents/duplicate-policy.pdf",
            status=PolicyDocument.Status.COMPLETED,
        )
        clauses, meta = _load_team1_clauses(dict(self.sb.tables["claims_cases"][0]))
        self.assertEqual(clauses, [])
        self.assertFalse(meta["available"])
        self.assertEqual(meta["status"], "POLICY_VERSION_AMBIGUOUS")

    def test_policy_retrieval_requires_completed_policy_document(self):
        from integration.reviewer_service import _load_team1_clauses

        case_row = {
            "case_id": str(uuid.uuid4()),
            "case_audit_summary": {
                "case_context": {
                    "insurer_name": "Pending Insurer",
                    "product_name": "Pending Product",
                    "policy_version": "v1",
                    "applicable_date": "2026-06-01",
                }
            },
        }
        non_completed_doc = PolicyDocument.objects.create(
            insurer_name="Pending Insurer",
            product_name="Pending Product",
            policy_version="v1",
            effective_from="2025-01-01",
            original_filename="pending-policy.pdf",
            file_size_bytes=100,
            sha256="e" * 64,
            storage_key="policy-documents/pending-policy.pdf",
            status=PolicyDocument.Status.PROCESSING,
        )
        PolicyClause.objects.create(
            document=non_completed_doc,
            candidate_id="C-NON-COMPLETED-DOC",
            clause_number="11.1",
            exact_text="This clause must not be supplied while extraction is incomplete.",
            normalized_text="This clause must not be supplied while extraction is incomplete.",
            page_start=1,
            page_end=1,
            primary_category="COVERAGE",
            review_status="APPROVED",
        )

        clauses, meta = _load_team1_clauses(case_row)
        self.assertEqual(clauses, [])
        self.assertFalse(meta["available"])
        self.assertEqual(meta["status"], "POLICY_VERSION_NOT_FOUND")

        completed_doc = PolicyDocument.objects.create(
            insurer_name="Pending Insurer",
            product_name="Pending Product",
            policy_version="v1",
            effective_from="2025-01-01",
            original_filename="completed-policy.pdf",
            file_size_bytes=100,
            sha256="f" * 64,
            storage_key="policy-documents/completed-policy.pdf",
            status=PolicyDocument.Status.COMPLETED,
        )
        PolicyClause.objects.create(
            document=completed_doc,
            candidate_id="C-COMPLETED-DOC",
            clause_number="11.2",
            exact_text="This clause belongs to the completed policy document.",
            normalized_text="This clause belongs to the completed policy document.",
            page_start=1,
            page_end=1,
            primary_category="COVERAGE",
            review_status="APPROVED",
        )

        clauses, meta = _load_team1_clauses(case_row)
        self.assertTrue(meta["available"])
        self.assertEqual(meta["document_id"], str(completed_doc.id))
        self.assertEqual([c["clause_id"] for c in clauses], ["C-COMPLETED-DOC"])

    def test_policy_retrieval_exception_logs_safely_and_fails_closed(self):
        from integration.reviewer_service import _load_team1_clauses

        secret_exception = RuntimeError(
            "postgres://user:secret-token@host/db patient-identifier"
        )
        with patch(
            "integration.reviewer_service.PolicyDocument.objects.filter",
            side_effect=secret_exception,
        ):
            with self.assertLogs("integration.reviewer_service", level="ERROR") as logs:
                clauses, meta = _load_team1_clauses(
                    dict(self.sb.tables["claims_cases"][0])
                )

        self.assertEqual(clauses, [])
        self.assertFalse(meta["available"])
        self.assertEqual(meta["status"], "POLICY_RETRIEVAL_FAILED")
        logged = "\n".join(logs.output)
        self.assertIn("RuntimeError", logged)
        self.assertNotIn("secret-token", logged)
        self.assertNotIn("patient-identifier", logged)


class _StatefulQuery:
    def __init__(self, table_list):
        self._table = table_list
        self._filters = []
        self._op = "select"
        self._payload = None

    def select(self, *_a, **_kw):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def upsert(self, payload, **_kw):
        self._op = "insert"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col, val):
        self._filters.append((col, str(val)))
        return self

    def order(self, *_a, **_kw):
        return self

    def is_(self, col, val):
        assert val == "null"
        return self.eq(col, None)

    def _matches(self, row):
        return all(str(row.get(col)) == val for col, val in self._filters)

    def execute(self):
        if self._op == "select":
            return type("Resp", (), {"data": [dict(r) for r in self._table if self._matches(r)]})()
        if self._op == "insert":
            rows = self._payload if isinstance(self._payload, list) else [self._payload]
            inserted = []
            for raw in rows:
                row = dict(raw)
                if "case_number" in row and "case_id" not in row and "file_name" not in row and "task_id" not in row:
                    row.setdefault("case_id", str(uuid.uuid4()))
                if "file_name" in row and "doc_id" not in row:
                    row.setdefault("doc_id", str(uuid.uuid4()))
                self._table.append(row)
                inserted.append(dict(row))
            return type("Resp", (), {"data": inserted})()
        if self._op == "update":
            updated = []
            for r in self._table:
                if self._matches(r):
                    r.update(self._payload)
                    updated.append(dict(r))
            return type("Resp", (), {"data": updated})()
        if self._op == "delete":
            kept = [r for r in self._table if not self._matches(r)]
            deleted = [r for r in self._table if self._matches(r)]
            self._table[:] = kept
            return type("Resp", (), {"data": deleted})()
        return type("Resp", (), {"data": []})()


class _StatefulStorageBucket:
    def __init__(self, store, name):
        self._store = store.setdefault(name, {})

    def upload(self, *, path, file, file_options=None):
        self._store[path] = bytes(file)
        return {"path": path}

    def download(self, key):
        return self._store.get(key, b"")

    def remove(self, keys):
        for k in keys:
            self._store.pop(k, None)


class _StatefulSupabase:
    def __init__(self):
        self.tables = {
            "claims_cases": [],
            "claim_documents": [],
            "document_review_tasks": [],
            "rfi_records": [],
            "rfi_missing_doc_responses": [],
            "uploader_audit_logs": [],
            "reviewers": [],
            "package_matching_records": [],
        }
        self._buckets = {}
        self.storage = self

    def from_(self, bucket_name):
        return _StatefulStorageBucket(self._buckets, bucket_name)

    def table(self, name):
        return _StatefulQuery(self.tables.setdefault(name, []))


class CoordinatorToReviewerEndToEndTests(TestCase):
    def setUp(self):
        self.coordinator = ReviewerPrincipal(
            reviewer_id=str(uuid.uuid4()),
            official_email="coord@cityhospital.org",
            full_name="Meera Coordinator",
            contact_number="8888888888",
            organization_name="City Hospital",
            department="Medical Records",
            employee_id="MED-101",
            role="UPLOADER",
            account_status="ACTIVE",
        )
        self.reviewer = ReviewerPrincipal(
            reviewer_id=str(uuid.uuid4()),
            official_email="reviewer@insurer.org",
            full_name="Asha Reviewer",
            contact_number="9999999999",
            organization_name="Star Health",
            department="Claims",
            employee_id="REV-101",
            role="REVIEWER",
            account_status="ACTIVE",
        )
        doc = PolicyDocument.objects.create(
            insurer_name="Star Health",
            product_name="Elevate",
            policy_version="v1",
            effective_from="2025-01-01",
            original_filename="policy.pdf",
            file_size_bytes=120,
            sha256="b" * 64,
            storage_key="policy-documents/policy-e2e.pdf",
            status=PolicyDocument.Status.COMPLETED,
        )
        PolicyClause.objects.create(
            document=doc,
            candidate_id="C-201",
            clause_number="3.4",
            exact_text="Surgical repair of a hernia is covered when performed during hospitalisation.",
            normalized_text="Surgical repair of a hernia is covered when performed during hospitalisation.",
            page_start=7,
            page_end=7,
            primary_category="COVERAGE",
            review_status="APPROVED",
        )
        self.sb = _StatefulSupabase()

    def _pdf_upload(self, name="Discharge_Summary.pdf"):
        return SimpleUploadedFile(name, b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n", content_type="application/pdf")

    def test_assignment_is_scoped_to_one_effective_document(self):
        from uploader.services import _build_case_context_updates, UploaderError
        from integration.reviewer_service import _load_team1_clauses
        def submit(**changes):
            selection = dict(product_name="Elevate", policy_version="v1", applicable_date="2026-12-01")
            return _build_case_context_updates(None, coordinator_org=None, insurer_name="Star Health",
                                               policy_selection={**selection, **changes})
        audit = submit()
        clauses, meta = _load_team1_clauses({"case_audit_summary": audit})
        self.assertEqual(len(clauses), 1)
        self.assertEqual(meta["document_id"], audit["case_context"]["policy_document_id"])
        for invalid in ({"policy_version": "unknown"}, {"applicable_date": "2023-01-01"}):
            with self.assertRaises(UploaderError):
                submit(**invalid)
        audit["case_context"]["policy_document_id"] = "other"
        self.assertFalse(_load_team1_clauses({"case_audit_summary": audit})[1]["available"])

    def test_coordinator_upload_appears_processing_then_ready_for_review_and_handles_subsequent_upload(self):
        from uploader.job_queue import process_pending_jobs

        coord_client = APIClient()
        coord_client.force_authenticate(user=self.coordinator)
        rev_client = APIClient()
        rev_client.force_authenticate(user=self.reviewer)

        # 1. Coordinator uploads a new case -> immediate PROCESSING visibility in Reviewer Dashboard
        with patch("uploader.views.get_primary_client", return_value=self.sb), \
             patch("uploader.views._spawn_local_worker_if_enabled"):
            upload_resp = coord_client.post(
                "/api/uploader/cases/upload/",
                {"case_number": "GH-E2E-101", "patient_pseudo_id": "PAT-E2E",
                 "insurer_name": "Star Health", "product_name": "Elevate",
                 "policy_version": "v1", "applicable_date": "2026-12-01", "files": [self._pdf_upload()]},
                format="multipart",
            )

        self.assertEqual(upload_resp.status_code, 202)
        case_id = str(upload_resp.data["case"]["case_id"])
        self.assertEqual(str(upload_resp.data["documents"][0]["case_id"]), case_id)

        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            rev_list = rev_client.get("/api/reviewer/cases/")
            rev_detail = rev_client.get(f"/api/reviewer/cases/{case_id}/")

        self.assertEqual(rev_list.status_code, 200)
        self.assertEqual(len(rev_list.data["cases"]), 1)
        self.assertEqual(rev_list.data["cases"][0]["case_id"], case_id)
        self.assertEqual(rev_list.data["cases"][0]["case_status"], "PROCESSING")
        self.assertIsNone(rev_list.data["cases"][0]["admissibility_score"])
        self.assertEqual(rev_detail.data["case"]["case_status"], "PROCESSING")
        self.assertIsNone(rev_detail.data["team2_matching"])
        self.assertIsNone(rev_detail.data["team4_confidence"])

        # 2. Existing pipeline completes -> Team 1/2/4 results saved -> Reviewer sees READY_FOR_REVIEW
        def fake_ocr(_sb, _cid, _cnum, did, force=True):
            for d in self.sb.tables["claim_documents"]:
                if str(d["doc_id"]) == str(did):
                    d["processing_status"] = "PENDING_PII"
                    d["raw_ocr_json"] = {
                        "total_pages": 1,
                        "pages": [{"page_number": 1, "text_blocks": [], "page_action": "AUTO_ACCEPT"}],
                    }
            return {"doc": {"total_pages": 1, "pages": [{"page_number": 1, "text_blocks": [], "page_action": "AUTO_ACCEPT"}]}}

        def fake_pii(sb, case_numbers, dry=False):
            for d in sb.tables["claim_documents"]:
                if d.get("processing_status") == "PENDING_PII":
                    d["processing_status"] = "PENDING_FHIR"
                    d["redacted_ocr_json"] = {"masked_text": "Diagnosis: Right Inguinal Hernia"}
            for c in sb.tables["claims_cases"]:
                c["pipeline_stage"] = "PENDING_FHIR"

        def fake_extract(sb, _fn, case_numbers, dry=False, force=False):
            for d in sb.tables["claim_documents"]:
                d["processing_status"] = "COMPLETED"
            for c in sb.tables["claims_cases"]:
                c["pipeline_stage"] = "COMPLETED"
                c["admission_date"] = "2026-12-01"
                c["discharge_date"] = "2026-12-03"
                c["master_fhir_bundle_json"] = {
                    "admission_date": "2026-12-01",
                    "discharge_date": "2026-12-03",
                    "diagnoses": [{"name": "Right Inguinal Hernia", "source_text": "Diagnosis: Right Inguinal Hernia", "source_documents": [d["file_name"] for d in sb.tables["claim_documents"]]}],
                    "procedures": [],
                }

        with patch("uploader.job_queue.process_single_document_by_id", side_effect=fake_ocr), \
             patch("squad2_pii.db_runner.run", side_effect=fake_pii), \
             patch("squad3_extractor.db_runner.run", side_effect=fake_extract), \
             patch("uploader.job_queue.generate_or_get_rfi", return_value={"rfi_record": {}}):
            process_pending_jobs(limit=20, case_id=case_id, sb=self.sb)

        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            rev_list_done = rev_client.get("/api/reviewer/cases/")
            rev_detail_done = rev_client.get(f"/api/reviewer/cases/{case_id}/")

        self.assertEqual(len(rev_list_done.data["cases"]), 1)
        self.assertEqual(rev_list_done.data["cases"][0]["case_status"], "READY_FOR_REVIEW")
        self.assertIsNotNone(rev_list_done.data["cases"][0]["admissibility_score"])
        self.assertEqual(rev_detail_done.data["case"]["case_status"], "READY_FOR_REVIEW")
        self.assertIsNotNone(rev_detail_done.data["team2_matching"])
        self.assertIsNotNone(rev_detail_done.data["team4_confidence"])
        self.assertGreaterEqual(rev_detail_done.data["team4_confidence"]["admissibility_confidence_score"], 0)

        # 3. Subsequent upload to the same case reuses same case_id, switches back to PROCESSING, no duplicates
        with patch("uploader.views.get_primary_client", return_value=self.sb), \
             patch("uploader.views._spawn_local_worker_if_enabled"):
            reupload_resp = coord_client.post(
                "/api/uploader/cases/upload/",
                {"case_number": "GH-E2E-101", "files": [self._pdf_upload("Lab_Report.pdf")]},
                format="multipart",
            )

        self.assertEqual(reupload_resp.status_code, 202)
        self.assertEqual(str(reupload_resp.data["case"]["case_id"]), case_id)

        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            rev_list_reproc = rev_client.get("/api/reviewer/cases/")
            rev_detail_reproc = rev_client.get(f"/api/reviewer/cases/{case_id}/")

        self.assertEqual(len(rev_list_reproc.data["cases"]), 1)
        self.assertEqual(rev_list_reproc.data["cases"][0]["total_documents"], 2)
        self.assertEqual(rev_list_reproc.data["cases"][0]["case_status"], "PROCESSING")
        self.assertIsNone(rev_list_reproc.data["cases"][0]["admissibility_score"])
        self.assertIsNone(rev_detail_reproc.data["team4_confidence"])

    def test_failed_and_partially_processed_cases_show_accurate_reviewer_states(self):
        rev_client = APIClient()
        rev_client.force_authenticate(user=self.reviewer)

        partial_case_id = str(uuid.uuid4())
        failed_case_id = str(uuid.uuid4())
        self.sb.tables["claims_cases"].extend([
            {
                "case_id": partial_case_id,
                "case_number": "GH-PARTIAL-01",
                "pipeline_stage": "PENDING_OCR",
                "total_documents": 2,
                "created_at": "2026-12-16T08:00:00Z",
            },
            {
                "case_id": failed_case_id,
                "case_number": "GH-FAILED-01",
                "pipeline_stage": "OCR_FAILED",
                "total_documents": 1,
                "created_at": "2026-12-16T08:05:00Z",
            },
        ])
        self.sb.tables["claim_documents"].extend([
            {
                "doc_id": str(uuid.uuid4()),
                "case_id": partial_case_id,
                "file_name": "Doc1.pdf",
                "processing_status": "COMPLETED",
                "document_status": "COMPLETED",
            },
            {
                "doc_id": str(uuid.uuid4()),
                "case_id": partial_case_id,
                "file_name": "Doc2.pdf",
                "processing_status": "PENDING_OCR",
                "document_status": "QUEUED",
            },
            {
                "doc_id": str(uuid.uuid4()),
                "case_id": failed_case_id,
                "file_name": "Corrupt.pdf",
                "processing_status": "FAILED",
                "document_status": "FAILED",
                "rfi_reason": "Unreadable PDF stream",
            },
        ])

        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            list_resp = rev_client.get("/api/reviewer/cases/")
            partial_detail = rev_client.get(f"/api/reviewer/cases/{partial_case_id}/")
            failed_detail = rev_client.get(f"/api/reviewer/cases/{failed_case_id}/")

        by_num = {c["case_number"]: c for c in list_resp.data["cases"]}
        self.assertEqual(by_num["GH-PARTIAL-01"]["case_status"], "PROCESSING")
        self.assertIsNone(by_num["GH-PARTIAL-01"]["admissibility_score"])
        self.assertEqual(by_num["GH-FAILED-01"]["case_status"], "PROCESSING_FAILED")
        self.assertIsNone(by_num["GH-FAILED-01"]["admissibility_score"])

        self.assertEqual(partial_detail.data["case"]["case_status"], "PROCESSING")
        self.assertIsNone(partial_detail.data["team4_confidence"])
        self.assertEqual(failed_detail.data["case"]["case_status"], "PROCESSING_FAILED")
        self.assertIn("failed", failed_detail.data["evaluation_note"].lower())
        self.assertNotIn("Unreadable PDF stream", failed_detail.data["evaluation_note"])
        self.assertIsNone(failed_detail.data["team4_confidence"])

    def test_reviewer_case_detail_and_decision_persistence_and_rbac(self):
        ready_case_id = str(uuid.uuid4())
        self.sb.tables["claims_cases"].append({
            "case_id": ready_case_id,
            "case_number": "GH-REVIEW-202",
            "patient_pseudo_id": "PAT-202",
            "patient_gender": "F",
            "hospital_reg_no": "City Hospital",
            "package_code": "SG050",
            "admission_date": "2026-12-01",
            "discharge_date": "2026-12-03",
            "pipeline_stage": "COMPLETED",
            "total_documents": 1,
            "created_at": "2026-12-16T09:00:00Z",
            "master_fhir_bundle_json": {
                "admission_date": "2026-12-01",
                "discharge_date": "2026-12-03",
                "diagnoses": [{"name": "Right Inguinal Hernia", "source_text": "Right Inguinal Hernia", "source_documents": ["Discharge_Summary.pdf"]}],
                "procedures": [{"name": "Hernioplasty", "source_text": "Hernioplasty", "source_documents": ["Discharge_Summary.pdf"]}],
            },
            "case_audit_summary": {
                "case_context": {
                    "insurer_name": "Star Health",
                    "product_name": "Elevate",
                    "policy_version": "v1",
                    "applicable_date": "2026-12-01",
                }
            },
        })
        self.sb.tables["claim_documents"].append({
            "doc_id": str(uuid.uuid4()),
            "case_id": ready_case_id,
            "file_name": "Discharge_Summary.pdf",
            "processing_status": "COMPLETED",
            "document_status": "COMPLETED",
            "redacted_ocr_json": {"masked_text": "Diagnosis: Right Inguinal Hernia\nProcedure: Hernioplasty"},
        })

        anon = APIClient()
        self.assertEqual(
            anon.post(f"/api/reviewer/cases/{ready_case_id}/decision/", {}, format="json").status_code,
            401,
        )

        coord_client = APIClient()
        coord_client.force_authenticate(user=self.coordinator)
        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            self.assertEqual(
                coord_client.post(
                    f"/api/reviewer/cases/{ready_case_id}/decision/",
                    {"decision": "RECOMMEND_APPROVAL", "reason": "Should fail for coordinator role."},
                    format="json",
                ).status_code,
                403,
            )

        rev_client = APIClient()
        rev_client.force_authenticate(user=self.reviewer)

        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            # Validation checks
            bad_decision = rev_client.post(
                f"/api/reviewer/cases/{ready_case_id}/decision/",
                {"decision": "AUTO_APPROVE", "reason": "Valid length reason here"},
                format="json",
            )
            self.assertEqual(bad_decision.status_code, 400)

            short_reason = rev_client.post(
                f"/api/reviewer/cases/{ready_case_id}/decision/",
                {"decision": "RECOMMEND_APPROVAL", "reason": "ok"},
                format="json",
            )
            self.assertEqual(short_reason.status_code, 400)

            from integration.reviewer_service import evaluate_and_persist_reviewer_results
            self.assertTrue(evaluate_and_persist_reviewer_results(self.sb, ready_case_id))
            revision = self.sb.tables["claims_cases"][0]["case_audit_summary"]["sprint3_revision"]
            stale = rev_client.post(f"/api/reviewer/cases/{ready_case_id}/decision/",
                                    {"decision": "RECOMMEND_APPROVAL", "reason": "Prior version of case.",
                                     "evaluation_id": "old"}, format="json")
            self.assertEqual(stale.status_code, 409)
            # Text-only records can be scored but lack inspectable page geometry.
            unsafe = rev_client.post(f"/api/reviewer/cases/{ready_case_id}/decision/",
                                     {"decision": "RECOMMEND_APPROVAL", "reason": "Unverified approval.",
                                      "evaluation_id": revision}, format="json")
            self.assertEqual(unsafe.status_code, 409)
            # A request for supporting information is still allowed.
            submit_resp = rev_client.post(
                f"/api/reviewer/cases/{ready_case_id}/decision/",
                {
                    "decision": "REQUEST_ADDITIONAL_INFO",
                    "evaluation_id": revision,
                    "reason": "Please supply the masked page for review.",
                    "remarks": "Verified diagnosis and hospital admission dates.",
                },
                format="json",
            )
            self.assertEqual(submit_resp.status_code, 201)
            rec = submit_resp.data["reviewer_decision"]
            self.assertEqual(rec["decision"], "REQUEST_ADDITIONAL_INFO")
            self.assertEqual(rec["reviewer_id"], self.reviewer.reviewer_id)
            self.assertEqual(rec["reviewer_name"], "Asha Reviewer")

            # Duplicate submission prevented
            dup_resp = rev_client.post(
                f"/api/reviewer/cases/{ready_case_id}/decision/",
                {
                    "decision": "RECOMMEND_REJECTION",
                    "reason": "Trying to overwrite already submitted recommendation.",
                },
                format="json",
            )
            self.assertEqual(dup_resp.status_code, 409)
            self.assertEqual(dup_resp.data["status"], "REVIEW_DECISION_ALREADY_RECORDED")

            # Decision persists cleanly when retrieving detail again & missing fields remain None
            detail_resp = rev_client.get(f"/api/reviewer/cases/{ready_case_id}/")
            self.assertEqual(detail_resp.status_code, 200)
            self.assertEqual(detail_resp.data["case"]["case_status"], "READY_FOR_REVIEW")
            self.assertIsNone(detail_resp.data["case"]["policy_number"])
            self.assertIsNone(detail_resp.data["case"]["sum_insured"])
            self.assertEqual(detail_resp.data["policy"]["insurer"], "Star Health")
            self.assertEqual(detail_resp.data["policy"]["categories"], ["COVERAGE"])
            self.assertEqual(detail_resp.data["reviewer_decision"]["decision"], "REQUEST_ADDITIONAL_INFO")
            self.assertEqual(detail_resp.data["reviewer_decision"]["remarks"], "Verified diagnosis and hospital admission dates.")

    def test_insurer_and_hospital_mapping_separation(self):
        from uploader.services import upload_documents_to_case

        star_coord = ReviewerPrincipal(
            reviewer_id=str(uuid.uuid4()),
            official_email="coord@starhealth.org",
            full_name="Star Coordinator",
            contact_number="7777777777",
            organization_name="Star Health",
            department="Medical claims",
            employee_id="STAR-01",
            role="UPLOADER",
            account_status="ACTIVE",
        )
        unknown_coord = ReviewerPrincipal(
            reviewer_id=str(uuid.uuid4()),
            official_email="coord@ops.org",
            full_name="Ops Coordinator",
            contact_number="6666666666",
            organization_name="ClaimReview Ops",
            department="Intake",
            employee_id="OPS-01",
            role="UPLOADER",
            account_status="ACTIVE",
        )

        # 1. Insurer organization ("Star Health") populates insurer_name only, never hospital fields
        star_res = upload_documents_to_case(
            self.sb,
            star_coord,
            case_number="SH-MAP-001",
            uploaded_files=[self._pdf_upload()],
            enqueue_jobs=False,
        )
        star_case_id = str(star_res["case"]["case_id"])
        self.assertIsNone(star_res["case"].get("hospital_reg_no"))

        # 2. Unverified org type never puts org name into hospital_reg_no or hospital_name
        unk_res = upload_documents_to_case(
            self.sb,
            unknown_coord,
            case_number="UNK-MAP-002",
            uploaded_files=[self._pdf_upload("Report2.pdf")],
            hospital_name="Apollo Hospital",
            hospital_reg_no="REG-TN-901",
            insurer_name="HDFC ERGO",
            enqueue_jobs=False,
        )
        unk_case_id = str(unk_res["case"]["case_id"])

        # 3. Legacy misattributed row with hospital_reg_no='Star Health' is also protected on read
        legacy_star_id = str(uuid.uuid4())
        self.sb.tables["claims_cases"].append({
            "case_id": legacy_star_id,
            "case_number": "LEGACY-STAR-003",
            "hospital_reg_no": "Star Health",
            "pipeline_stage": "COMPLETED",
            "total_documents": 1,
            "created_at": "2026-12-16T08:00:00Z",
            "master_fhir_bundle_json": {
                "diagnoses": [{"name": "Right Inguinal Hernia", "source_text": "Hernia", "source_documents": ["Doc.pdf"]}],
                "procedures": [],
            },
            "case_audit_summary": {},
        })
        self.sb.tables["claim_documents"].append({
            "doc_id": str(uuid.uuid4()),
            "case_id": legacy_star_id,
            "file_name": "Doc.pdf",
            "processing_status": "COMPLETED",
            "document_status": "COMPLETED",
            "redacted_ocr_json": {"masked_text": "Diagnosis: Right Inguinal Hernia"},
        })

        rev_client = APIClient()
        rev_client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            list_resp = rev_client.get("/api/reviewer/cases/")
            star_detail = rev_client.get(f"/api/reviewer/cases/{star_case_id}/")
            unk_detail = rev_client.get(f"/api/reviewer/cases/{unk_case_id}/")
            legacy_detail = rev_client.get(f"/api/reviewer/cases/{legacy_star_id}/")

        by_num = {c["case_number"]: c for c in list_resp.data["cases"]}
        # Star Health upload: Star Health is insurer, hospital fields remain None
        self.assertEqual(by_num["SH-MAP-001"]["insurer_name"], "Star Health")
        self.assertIsNone(by_num["SH-MAP-001"]["hospital_name"])
        self.assertIsNone(by_num["SH-MAP-001"]["hospital_reg_no"])
        self.assertEqual(star_detail.data["case"]["insurer_name"], "Star Health")
        self.assertIsNone(star_detail.data["case"]["hospital_name"])
        self.assertIsNone(star_detail.data["case"]["hospital_reg_no"])

        # Explicit hospital & insurer remain distinct
        self.assertEqual(by_num["UNK-MAP-002"]["insurer_name"], "HDFC ERGO")
        self.assertEqual(by_num["UNK-MAP-002"]["hospital_name"], "Apollo Hospital")
        self.assertEqual(by_num["UNK-MAP-002"]["hospital_reg_no"], "REG-TN-901")
        self.assertEqual(unk_detail.data["case"]["hospital_name"], "Apollo Hospital")
        self.assertEqual(unk_detail.data["case"]["hospital_reg_no"], "REG-TN-901")

        # Legacy misattributed case does not expose Star Health as hospital
        self.assertEqual(by_num["LEGACY-STAR-003"]["insurer_name"], "Star Health")
        self.assertIsNone(by_num["LEGACY-STAR-003"]["hospital_name"])
        self.assertIsNone(by_num["LEGACY-STAR-003"]["hospital_reg_no"])
        self.assertIsNone(legacy_detail.data["case"]["hospital_name"])
        self.assertIsNone(legacy_detail.data["case"]["hospital_reg_no"])


class _FakePreviewBucket:
    def __init__(self, objects, *, raise_error=False):
        self._objects = objects
        self._raise_error = raise_error
        self.requested_keys = []

    def download(self, key):
        self.requested_keys.append(key)
        if self._raise_error:
            raise RuntimeError("storage backend timeout")
        if key not in self._objects:
            raise FileNotFoundError(key)
        return self._objects[key]


class _FakeStorageClient:
    def __init__(self, buckets, *, raise_error=False):
        self._buckets = buckets
        self._raise_error = raise_error
        self.accessed_buckets = []

    def from_(self, bucket_name):
        self.accessed_buckets.append(bucket_name)
        return _FakePreviewBucket(
            self._buckets.get(bucket_name, {}),
            raise_error=self._raise_error,
        )


class _MockSupabaseWithStorage(_MockSupabase):
    def __init__(self, tables, buckets, *, raise_storage_error=False):
        super().__init__(tables)
        self.storage = _FakeStorageClient(buckets, raise_error=raise_storage_error)


def _released_masked_page(
    page_number,
    masked_image_path,
    *,
    image_status="MASKED",
    needs_human_review=False,
    image_width_px=1241,
    image_height_px=1754,
):
    """Build a page entry shaped like squad2_pii output that passes the release gate."""
    return {
        "page_number": page_number,
        "image_status": image_status,
        "needs_human_review": needs_human_review,
        "image_width_px": image_width_px,
        "image_height_px": image_height_px,
        "masked_image_path": masked_image_path,
    }


class ReviewerMaskedDocumentPreviewTests(SimpleTestCase):
    def setUp(self):
        self.case_id = str(uuid.uuid4())
        self.other_case_id = str(uuid.uuid4())
        self.doc_id = str(uuid.uuid4())
        self.other_doc_id = str(uuid.uuid4())
        self.raw_attempt_doc_id = str(uuid.uuid4())
        self.unreleased_doc_id = str(uuid.uuid4())
        self.missing_storage_doc_id = str(uuid.uuid4())
        self.residual_pii_doc_id = str(uuid.uuid4())
        self.invalid_geometry_doc_id = str(uuid.uuid4())
        self.size_mismatch_doc_id = str(uuid.uuid4())
        self.coordinate_mismatch_doc_id = str(uuid.uuid4())
        self.review_required_doc_id = str(uuid.uuid4())
        self.review_approved_doc_id = str(uuid.uuid4())
        self.missing_dims_doc_id = str(uuid.uuid4())
        self.zero_dims_doc_id = str(uuid.uuid4())
        self.invalid_dims_doc_id = str(uuid.uuid4())
        self.valid_doc_id = str(uuid.uuid4())
        self.production_doc_id = str(uuid.uuid4())

        self.reviewer = ReviewerPrincipal(
            reviewer_id=str(uuid.uuid4()),
            official_email="reviewer@insurer.org",
            full_name="Asha Reviewer",
            contact_number="9999999999",
            organization_name="Star Health",
            department="Claims",
            employee_id="REV-01",
            role="REVIEWER",
            account_status="ACTIVE",
        )
        self.uploader = ReviewerPrincipal(
            reviewer_id=str(uuid.uuid4()),
            official_email="coord@hospital.org",
            full_name="Hospital Coordinator",
            contact_number="8888888888",
            organization_name="City Hospital",
            department="Medical Records",
            employee_id="MED-01",
            role="UPLOADER",
            account_status="ACTIVE",
        )
        self.png_bytes = b"\x89PNG\r\n\x1a\nfake-masked-png"
        self.masked_key = "masked/CASE-001/doc_p1_masked.png"
        self.review_approved_key = "masked/CASE-001/review_approved_p1_masked.png"
        self.valid_key = "masked/CASE-001/valid_p1_masked.png"

        self.tables = {
            "claims_cases": [
                {"case_id": self.case_id, "case_number": "CASE-001"},
                {"case_id": self.other_case_id, "case_number": "CASE-002"},
            ],
            "claim_documents": [
                {
                    "doc_id": self.doc_id,
                    "case_id": self.case_id,
                    "redacted_ocr_json": {
                        "pages": [
                            {
                                **_released_masked_page(1, self.masked_key),
                                "preprocessed_image_path": "preprocessed/CASE-001/doc_p1.png",
                            }
                        ]
                    },
                },
                {
                    "doc_id": self.other_doc_id,
                    "case_id": self.other_case_id,
                    "redacted_ocr_json": {
                        "pages": [
                            _released_masked_page(1, "masked/CASE-002/other_p1_masked.png"),
                        ]
                    },
                },
                {
                    "doc_id": self.raw_attempt_doc_id,
                    "case_id": self.case_id,
                    "redacted_ocr_json": {
                        "pages": [
                            {
                                "page_number": 1,
                                "masked_image_path": "preprocessed/CASE-001/raw_p1.png",
                                "preprocessed_image_path": "preprocessed/CASE-001/raw_p1.png",
                            },
                            {
                                "page_number": 2,
                                "masked_image_path": "../raw-medical-docs/secret.png",
                            },
                            {
                                "page_number": 3,
                                "preprocessed_image_path": "preprocessed/CASE-001/raw_p3.png",
                            },
                        ]
                    },
                },
                {
                    "doc_id": self.unreleased_doc_id,
                    "case_id": self.case_id,
                    "redacted_ocr_json": {
                        "pages": [
                            {
                                "page_number": 1,
                                "masked_image_path": "masked/CASE-001/unreleased_p1.png",
                                "image_status": "NOT_RELEASED_PENDING_REVIEW",
                            }
                        ]
                    },
                },
                {
                    "doc_id": self.missing_storage_doc_id,
                    "case_id": self.case_id,
                    "redacted_ocr_json": {
                        "pages": [
                            _released_masked_page(1, "masked/CASE-001/empty_p1.png"),
                        ]
                    },
                },
                {
                    "doc_id": self.residual_pii_doc_id,
                    "case_id": self.case_id,
                    "redacted_ocr_json": {
                        "pages": [
                            _released_masked_page(
                                1,
                                "masked/CASE-001/residual_pii_p1.png",
                                image_status="NOT_RELEASED_RESIDUAL_PII",
                                needs_human_review=True,
                            )
                        ]
                    },
                },
                {
                    "doc_id": self.invalid_geometry_doc_id,
                    "case_id": self.case_id,
                    "redacted_ocr_json": {
                        "pages": [
                            _released_masked_page(
                                1,
                                "masked/CASE-001/invalid_geometry_p1.png",
                                image_status="NOT_RELEASED_INVALID_GEOMETRY",
                                needs_human_review=True,
                            )
                        ]
                    },
                },
                {
                    "doc_id": self.size_mismatch_doc_id,
                    "case_id": self.case_id,
                    "redacted_ocr_json": {
                        "pages": [
                            _released_masked_page(
                                1,
                                "masked/CASE-001/size_mismatch_p1.png",
                                image_status="NOT_RELEASED_SIZE_MISMATCH",
                            )
                        ]
                    },
                },
                {
                    "doc_id": self.coordinate_mismatch_doc_id,
                    "case_id": self.case_id,
                    "redacted_ocr_json": {
                        "pages": [
                            _released_masked_page(
                                1,
                                "masked/CASE-001/coordinate_mismatch_p1.png",
                                image_status="NOT_RELEASED_COORDINATE_MISMATCH",
                            )
                        ]
                    },
                },
                {
                    "doc_id": self.review_required_doc_id,
                    "case_id": self.case_id,
                    "redacted_ocr_json": {
                        "human_review_approved": False,
                        "pages": [
                            _released_masked_page(
                                1,
                                "masked/CASE-001/review_required_p1.png",
                                needs_human_review=True,
                            )
                        ],
                    },
                },
                {
                    "doc_id": self.review_approved_doc_id,
                    "case_id": self.case_id,
                    "redacted_ocr_json": {
                        "human_review_approved": True,
                        "pages": [
                            _released_masked_page(
                                1,
                                self.review_approved_key,
                                image_status="masked",
                                needs_human_review=True,
                            )
                        ],
                    },
                },
                {
                    "doc_id": self.missing_dims_doc_id,
                    "case_id": self.case_id,
                    "redacted_ocr_json": {
                        "pages": [
                            {
                                key: value
                                for key, value in _released_masked_page(
                                    1,
                                    "masked/CASE-001/missing_dims_p1.png",
                                ).items()
                                if key not in {"image_width_px", "image_height_px"}
                            }
                        ]
                    },
                },
                {
                    "doc_id": self.zero_dims_doc_id,
                    "case_id": self.case_id,
                    "redacted_ocr_json": {
                        "pages": [
                            _released_masked_page(
                                1,
                                "masked/CASE-001/zero_dims_p1.png",
                                image_width_px=0,
                                image_height_px=1754,
                            )
                        ]
                    },
                },
                {
                    "doc_id": self.invalid_dims_doc_id,
                    "case_id": self.case_id,
                    "redacted_ocr_json": {
                        "pages": [
                            _released_masked_page(
                                1,
                                "masked/CASE-001/invalid_dims_p1.png",
                                image_width_px="wide",
                                image_height_px=None,
                            )
                        ]
                    },
                },
                {
                    "doc_id": self.valid_doc_id,
                    "case_id": self.case_id,
                    "redacted_ocr_json": {
                        "pages": [
                            _released_masked_page(1, self.valid_key),
                        ]
                    },
                },
                {
                    "doc_id": self.production_doc_id,
                    "case_id": self.case_id,
                    "redacted_ocr_json": {
                        "human_review_approved": False,
                        "pages": [
                            {
                                **{
                                    key: value
                                    for key, value in _released_masked_page(1, self.masked_key).items()
                                    if key != "page_number"
                                },
                                "page": 1,
                            },
                            {
                                **{
                                    key: value
                                    for key, value in _released_masked_page(
                                        2,
                                        "masked/CASE-001/production_residual_p2.png",
                                        image_status="NOT_RELEASED_RESIDUAL_PII",
                                        needs_human_review=True,
                                    ).items()
                                    if key != "page_number"
                                },
                                "page": 2,
                            },
                        ],
                    },
                },
            ],
        }
        self.buckets = {
            "processed-previews": {
                self.masked_key: self.png_bytes,
                self.review_approved_key: self.png_bytes,
                self.valid_key: self.png_bytes,
                "masked/CASE-001/empty_p1.png": b"",
            },
            "raw-medical-docs": {
                "CASE-001/raw.pdf": b"%PDF-raw",
            },
        }

    def _url(self, case_id, doc_id, page_number):
        return f"/api/reviewer/cases/{case_id}/documents/{doc_id}/pages/{page_number}/masked-image/"

    def test_requires_authentication(self):
        client = APIClient()
        resp = client.get(self._url(self.case_id, self.doc_id, 1))
        self.assertEqual(resp.status_code, 401)

    def test_blocks_unauthorized_uploader_role(self):
        client = APIClient()
        client.force_authenticate(user=self.uploader)
        resp = client.get(self._url(self.case_id, self.doc_id, 1))
        self.assertEqual(resp.status_code, 403)

    def test_authorized_reviewer_receives_masked_png_from_processed_previews(self):
        sb = _MockSupabaseWithStorage(self.tables, self.buckets)
        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=sb):
            resp = client.get(self._url(self.case_id, self.doc_id, 1))

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "image/png")
        self.assertEqual(resp["Cache-Control"], "private, no-store")
        self.assertEqual(resp["X-Content-Type-Options"], "nosniff")
        self.assertEqual(resp.content, self.png_bytes)
        self.assertEqual(sb.storage.accessed_buckets, ["processed-previews"])

    def test_blocks_cross_case_document_access(self):
        sb = _MockSupabaseWithStorage(self.tables, self.buckets)
        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=sb):
            resp_cross = client.get(self._url(self.case_id, self.other_doc_id, 1))
            resp_missing_case = client.get(self._url(str(uuid.uuid4()), self.doc_id, 1))

        self.assertEqual(resp_cross.status_code, 404)
        self.assertEqual(resp_missing_case.status_code, 404)
        self.assertEqual(sb.storage.accessed_buckets, [])

    def test_blocks_raw_unmasked_and_unreleased_document_paths(self):
        sb = _MockSupabaseWithStorage(self.tables, self.buckets)
        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=sb):
            resp_preprocessed = client.get(self._url(self.case_id, self.raw_attempt_doc_id, 1))
            resp_traversal = client.get(self._url(self.case_id, self.raw_attempt_doc_id, 2))
            resp_no_masked = client.get(self._url(self.case_id, self.raw_attempt_doc_id, 3))
            resp_unreleased = client.get(self._url(self.case_id, self.unreleased_doc_id, 1))

        self.assertEqual(resp_preprocessed.status_code, 403)
        self.assertEqual(resp_traversal.status_code, 403)
        self.assertEqual(resp_no_masked.status_code, 404)
        self.assertEqual(resp_unreleased.status_code, 403)
        self.assertEqual(sb.storage.accessed_buckets, [])

    def test_missing_image_and_storage_failure_handled_safely(self):
        client = APIClient()
        client.force_authenticate(user=self.reviewer)

        sb_missing = _MockSupabaseWithStorage(self.tables, self.buckets)
        with patch("rfi_api.views.get_primary_client", return_value=sb_missing):
            resp_missing_page = client.get(self._url(self.case_id, self.doc_id, 99))
            resp_empty_bytes = client.get(self._url(self.case_id, self.missing_storage_doc_id, 1))

        self.assertEqual(resp_missing_page.status_code, 404)
        self.assertEqual(resp_empty_bytes.status_code, 404)

        sb_error = _MockSupabaseWithStorage(self.tables, self.buckets, raise_storage_error=True)
        with patch("rfi_api.views.get_primary_client", return_value=sb_error):
            resp_err = client.get(self._url(self.case_id, self.doc_id, 1))

        self.assertEqual(resp_err.status_code, 503)
        self.assertEqual(resp_err.data["status"], "PREVIEW_STORAGE_UNAVAILABLE")
        self.assertNotIn("timeout", resp_err.data["message"])

    def test_rejects_not_released_residual_pii_page(self):
        sb = _MockSupabaseWithStorage(self.tables, self.buckets)
        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=sb):
            resp = client.get(self._url(self.case_id, self.residual_pii_doc_id, 1))

        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data["status"], "MASKED_IMAGE_NOT_RELEASED")
        self.assertEqual(sb.storage.accessed_buckets, [])

    def test_rejects_not_released_invalid_geometry_page(self):
        sb = _MockSupabaseWithStorage(self.tables, self.buckets)
        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=sb):
            resp = client.get(self._url(self.case_id, self.invalid_geometry_doc_id, 1))

        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data["status"], "MASKED_IMAGE_NOT_RELEASED")
        self.assertEqual(sb.storage.accessed_buckets, [])

    def test_rejects_every_other_not_released_status(self):
        sb = _MockSupabaseWithStorage(self.tables, self.buckets)
        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=sb):
            resp_size = client.get(self._url(self.case_id, self.size_mismatch_doc_id, 1))
            resp_coords = client.get(self._url(self.case_id, self.coordinate_mismatch_doc_id, 1))

        self.assertEqual(resp_size.status_code, 403)
        self.assertEqual(resp_size.data["status"], "MASKED_IMAGE_NOT_RELEASED")
        self.assertEqual(resp_coords.status_code, 403)
        self.assertEqual(resp_coords.data["status"], "MASKED_IMAGE_NOT_RELEASED")
        self.assertEqual(sb.storage.accessed_buckets, [])

    def test_rejects_page_awaiting_human_review_without_document_approval(self):
        sb = _MockSupabaseWithStorage(self.tables, self.buckets)
        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=sb):
            resp = client.get(self._url(self.case_id, self.review_required_doc_id, 1))

        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data["status"], "MASKED_IMAGE_NOT_RELEASED")
        self.assertEqual(sb.storage.accessed_buckets, [])

    def test_serves_page_awaiting_human_review_once_document_is_approved(self):
        sb = _MockSupabaseWithStorage(self.tables, self.buckets)
        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=sb):
            resp = client.get(self._url(self.case_id, self.review_approved_doc_id, 1))

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "image/png")
        self.assertEqual(resp.content, self.png_bytes)
        self.assertEqual(sb.storage.accessed_buckets, ["processed-previews"])

    def test_rejects_page_missing_image_dimensions(self):
        sb = _MockSupabaseWithStorage(self.tables, self.buckets)
        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=sb):
            resp = client.get(self._url(self.case_id, self.missing_dims_doc_id, 1))

        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data["status"], "MASKED_IMAGE_NOT_RELEASED")
        self.assertEqual(sb.storage.accessed_buckets, [])

    def test_rejects_page_with_zero_or_invalid_image_dimensions(self):
        sb = _MockSupabaseWithStorage(self.tables, self.buckets)
        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=sb):
            resp_zero = client.get(self._url(self.case_id, self.zero_dims_doc_id, 1))
            resp_invalid = client.get(self._url(self.case_id, self.invalid_dims_doc_id, 1))

        self.assertEqual(resp_zero.status_code, 403)
        self.assertEqual(resp_zero.data["status"], "MASKED_IMAGE_NOT_RELEASED")
        self.assertEqual(resp_invalid.status_code, 403)
        self.assertEqual(resp_invalid.data["status"], "MASKED_IMAGE_NOT_RELEASED")
        self.assertEqual(sb.storage.accessed_buckets, [])

    def test_serves_valid_masked_page_with_acceptable_dimensions(self):
        sb = _MockSupabaseWithStorage(self.tables, self.buckets)
        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=sb):
            resp = client.get(self._url(self.case_id, self.valid_doc_id, 1))

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "image/png")
        self.assertEqual(resp["Cache-Control"], "private, no-store")
        self.assertEqual(resp["X-Content-Type-Options"], "nosniff")
        self.assertEqual(resp.content, self.png_bytes)
        self.assertEqual(sb.storage.accessed_buckets, ["processed-previews"])

    def test_serves_and_gates_production_page_schema_using_page_key(self):
        sb = _MockSupabaseWithStorage(self.tables, self.buckets)
        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=sb):
            resp_ok = client.get(self._url(self.case_id, self.production_doc_id, 1))
            accessed_after_ok = list(sb.storage.accessed_buckets)
            resp_residual = client.get(self._url(self.case_id, self.production_doc_id, 2))

        self.assertEqual(resp_ok.status_code, 200)
        self.assertEqual(resp_ok.content, self.png_bytes)
        self.assertEqual(accessed_after_ok, ["processed-previews"])
        self.assertEqual(resp_residual.status_code, 403)
        self.assertEqual(resp_residual.data["status"], "MASKED_IMAGE_NOT_RELEASED")
        self.assertEqual(sb.storage.accessed_buckets, ["processed-previews"])


class _EvidenceMockQuery:
    def __init__(self, table_rows):
        self._table_rows = table_rows
        self._filters = []
        self._limit = None
        self._op = "select"
        self._payload = None

    def select(self, *_a, **_kw):
        self._op = "select"
        return self

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    def order(self, *_a, **_kw):
        return self

    def limit(self, n):
        self._limit = n
        return self

    def update(self, fields):
        self._op = "update"
        self._payload = dict(fields)
        return self

    def insert(self, record):
        self._op = "insert"
        self._payload = dict(record)
        return self

    def upsert(self, record, on_conflict=None):
        self._op = "upsert"
        self._on_conflict = on_conflict
        self._payload = dict(record)
        return self

    def _matches(self, row):
        return all(str(row.get(col)) == str(val) for col, val in self._filters)

    def execute(self):
        if self._op == "select":
            matched = [r for r in self._table_rows if self._matches(r)]
            if self._limit is not None:
                matched = matched[: self._limit]
            return type("Resp", (), {"data": matched})()
        if self._op == "update":
            updated = []
            for r in self._table_rows:
                if self._matches(r):
                    r.update(self._payload)
                    updated.append(r)
            return type("Resp", (), {"data": updated})()
        if self._op == "insert":
            self._table_rows.append(self._payload)
            return type("Resp", (), {"data": [self._payload]})()
        if self._op == "upsert":
            key = getattr(self, "_on_conflict", None)
            if key:
                for r in self._table_rows:
                    if str(r.get(key)) == str(self._payload.get(key)):
                        r.update(self._payload)
                        return type("Resp", (), {"data": [r]})()
            self._table_rows.append(self._payload)
            return type("Resp", (), {"data": [self._payload]})()
        return type("Resp", (), {"data": []})()


class _EvidenceMockSupabase:
    def __init__(self, tables):
        self.tables = tables

    def table(self, name):
        return _EvidenceMockQuery(self.tables.setdefault(name, []))


class EvidencePayloadIntegrationTests(TestCase):
    def setUp(self):
        self.case_id = str(uuid.uuid4())
        self.doc_id = str(uuid.uuid4())
        self.case_number = "CASE-EV-001"
        self.reviewer = ReviewerPrincipal(
            reviewer_id=str(uuid.uuid4()),
            official_email="reviewer@insurer.org",
            full_name="Asha Reviewer",
            contact_number="9999999999",
            organization_name="Star Health",
            department="Claims",
            employee_id="REV-02",
            role="REVIEWER",
            account_status="ACTIVE",
        )
        self.case_row = {
            "case_id": self.case_id,
            "case_number": self.case_number,
            "pipeline_stage": "COMPLETED",
            "case_audit_summary": {},
        }
        self.docs = [
            {
                "doc_id": self.doc_id,
                "case_id": self.case_id,
                "file_name": "MRI_Report.pdf",
                "document_type": "INVESTIGATION",
                "processing_status": "COMPLETED",
                "document_status": "COMPLETED",
                "redacted_ocr_json": {
                    "human_review_approved": False,
                    "pages": [
                        {
                            "page": 1,
                            "image_status": "MASKED",
                            "needs_human_review": False,
                            "image_width_px": 1000,
                            "image_height_px": 2000,
                            "masked_image_path": f"masked/{self.case_number}/mri_p1_masked.png",
                            "text_blocks": [
                                {
                                    "block_index": 0,
                                    "block_id": 10,
                                    "evidence_id": f"{self.doc_id}:p1:b10",
                                    "released": True,
                                    "text": "Disc herniation at L4-L5 level.",
                                    "x": 0.1,
                                    "y": 0.2,
                                    "width": 0.6,
                                    "height": 0.04,
                                    "polygon": [[0.1, 0.2], [0.7, 0.2], [0.7, 0.24], [0.1, 0.24]],
                                },
                                {
                                    "block_index": 1,
                                    "block_id": 11,
                                    "released": True,
                                    "text": "Duplicate finding text.",
                                    "x": 0.1,
                                    "y": 0.3,
                                    "width": 0.5,
                                    "height": 0.03,
                                },
                                {
                                    "block_index": 2,
                                    "block_id": 12,
                                    "released": True,
                                    "text": "Duplicate finding text.",
                                    "x": 0.1,
                                    "y": 0.4,
                                    "width": 0.5,
                                    "height": 0.03,
                                },
                            ],
                        },
                        {
                            "page": 2,
                            "image_status": "MASKED",
                            "needs_human_review": False,
                            "image_width_px": 1000,
                            "image_height_px": 1000,
                            "masked_image_path": f"masked/{self.case_number}/mri_p2_masked.png",
                            "text_blocks": [
                                {
                                    "block_index": 0,
                                    "block_id": 21,
                                    "released": True,
                                    "text": "Left nerve root impingement noted.",
                                    "bounding_box": [[100, 200], [600, 200], [600, 250], [100, 250]],
                                }
                            ],
                        },
                        {
                            "page": 3,
                            "image_status": "NOT_RELEASED_PENDING_REVIEW",
                            "needs_human_review": True,
                            "image_width_px": 1000,
                            "image_height_px": 1000,
                            "masked_image_path": f"masked/{self.case_number}/mri_p3_masked.png",
                            "text_blocks": [],
                        },
                    ]
                },
            }
        ]
        self.team2_output = {
            "case_number": self.case_number,
            "hospital": "City Care Hospital",
            "clinical_facts": [
                {
                    "fact_id": "F-001",
                    "category": "DIAGNOSIS",
                    "name": "Disc herniation at L4-L5",
                    "citations": [
                        {
                            "file_name": "MRI_Report.pdf",
                            "page_number": 1,
                            "quote": "Disc herniation at L4-L5 level.",
                            "verified": True,
                            "quote_match": "exact",
                        },
                        {
                            "file_name": "MRI_Report.pdf",
                            "page_number": 1,
                            "quote": "Duplicate finding text.",
                        },
                        {
                            "file_name": "MRI_Report.pdf",
                            "page_number": 1,
                            "quote": "Nonexistent quote in OCR.",
                        },
                    ],
                },
                {
                    "fact_id": "F-002",
                    "category": "CLINICAL_FINDING",
                    "name": "Nerve root impingement",
                    "citations": [
                        {
                            "file_name": "MRI_Report.pdf",
                            "quote": "Left nerve root impingement noted.",
                        }
                    ],
                },
            ],
            "policy_verification": {
                "overall_status": "SUPPORTS_COVERAGE",
                "approved_clauses_used": 1,
            },
        }
        self.team4_output = {"admissibility_confidence_score": 88}

    def test_geometry_normalization_citation_mapping_and_masked_urls(self):
        from integration.evidence_service import build_policy_match_payload

        payload = build_policy_match_payload(
            case_row=self.case_row,
            docs=self.docs,
            team2_output=self.team2_output,
            team4_output=self.team4_output,
        )

        self.assertEqual(payload["schema_version"], "1.0")
        self.assertEqual(payload["coordinate_system"]["type"], "normalized")
        self.assertEqual(payload["coordinate_system"]["units"], "ratio_0_to_1")

        # Masked image URL uses Task 1 endpoint; unreleased page 3 has None
        pages = payload["documents"][0]["pages"]
        self.assertEqual([p["page_number"] for p in pages], [1, 2, 3])
        expected_p1_url = f"/api/reviewer/cases/{self.case_id}/documents/{self.doc_id}/pages/1/masked-image/"
        self.assertEqual(pages[0]["masked_image_url"], expected_p1_url)
        self.assertIsNone(pages[2]["masked_image_url"])
        self.assertTrue(payload["documents"][0]["masked_available"])

        # F-001 citation 1: exact normalized geometry preserved
        c1 = payload["clinical_facts"][0]["citations"][0]
        self.assertEqual(c1["document_id"], self.doc_id)
        self.assertEqual(c1["page_number"], 1)
        self.assertEqual(c1["page_url"], expected_p1_url)
        self.assertEqual(len(c1["regions"]), 1)
        self.assertEqual(c1["regions"][0]["block_id"], 10)
        self.assertEqual(c1["regions"][0]["x"], 0.1)
        self.assertEqual(len(c1["regions"][0]["polygon"]), 4)

        # Ambiguous & missing citations preserved with empty regions
        c_ambig = payload["clinical_facts"][0]["citations"][1]
        c_missing = payload["clinical_facts"][0]["citations"][2]
        self.assertEqual(c_ambig["regions"], [])
        self.assertEqual(c_missing["regions"], [])

        # F-002 citation: page discovered unambiguously + pixel bounding_box normalized
        c2 = payload["clinical_facts"][1]["citations"][0]
        self.assertEqual(c2["page_number"], 2)
        self.assertEqual(len(c2["regions"]), 1)
        self.assertEqual(c2["regions"][0]["x"], 0.1)
        self.assertEqual(c2["regions"][0]["y"], 0.2)
        self.assertEqual(c2["regions"][0]["width"], 0.5)
        self.assertEqual(c2["regions"][0]["height"], 0.05)

    def test_persistence_insert_update_idempotency_and_metadata_preservation(self):
        from integration.evidence_service import upsert_policy_match_result

        existing_match_id = str(uuid.uuid4())
        sb = _EvidenceMockSupabase({
            "policy_match_results": [
                {
                    "match_id": existing_match_id,
                    "case_id": self.case_id,
                    "case_number": self.case_number,
                    "policy_document_id": "POL-DOC-99",
                    "overall_status": "NEEDS_REVIEW",
                    "match_payload": {
                        "custom_policy_meta": {"insurer": "Star Health"},
                        "existing_field": "keep-me",
                    },
                }
            ]
        })

        # Update existing record preserving match_id and existing metadata
        updated = upsert_policy_match_result(
            sb,
            case_row=self.case_row,
            docs=self.docs,
            team2_output=self.team2_output,
            team4_output=self.team4_output,
        )
        self.assertEqual(updated["match_id"], existing_match_id)
        self.assertEqual(updated["policy_document_id"], "POL-DOC-99")
        self.assertEqual(updated["match_payload"]["custom_policy_meta"], {"insurer": "Star Health"})
        self.assertEqual(updated["match_payload"]["existing_field"], "keep-me")
        self.assertEqual(len(sb.tables["policy_match_results"]), 1)

        # Idempotent repeated evaluation
        updated_again = upsert_policy_match_result(
            sb,
            case_row=self.case_row,
            docs=self.docs,
            team2_output=self.team2_output,
            team4_output=self.team4_output,
        )
        self.assertEqual(updated_again["match_id"], existing_match_id)
        self.assertEqual(len(sb.tables["policy_match_results"]), 1)

        # New case insertion generates match_id
        new_case_id = str(uuid.uuid4())
        inserted = upsert_policy_match_result(
            sb,
            case_row={"case_id": new_case_id, "case_number": "CASE-EV-002"},
            docs=[],
            team2_output=self.team2_output,
        )
        self.assertTrue(bool(inserted["match_id"]))
        self.assertNotEqual(inserted["match_id"], existing_match_id)
        self.assertEqual(len(sb.tables["policy_match_results"]), 2)

        # An unversioned legacy snapshot is not a current reviewer result.
        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=sb):
            url = f"/api/cases/{self.case_number}/evidence/"
            detail = {"evaluation_id": "published", "case": {"case_number": self.case_number}}
            with patch("rfi_api.views.get_reviewer_case_detail", return_value=detail):
                self.assertEqual(client.get(url).status_code, 409)
                sb.tables["policy_match_results"][0]["match_payload"]["evaluation_id"] = "published"
                resp = client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["schema_version"], "1.0")
        self.assertEqual(resp.data["case_number"], self.case_number)
        self.assertIn("coordinate_system", resp.data)
        self.assertIn("documents", resp.data)
        self.assertIn("clinical_facts", resp.data)

    def _pii_page(self, page_number, *, masked_path=None, **overrides):
        entry = {
            "page": page_number,
            "image_status": "MASKED",
            "needs_human_review": False,
            "image_width_px": 1000,
            "image_height_px": 2000,
            "masked_image_path": (
                masked_path
                if masked_path is not None
                else f"masked/{self.case_number}/gate_p{page_number}_masked.png"
            ),
            "text_blocks": [],
        }
        entry.update(overrides)
        return entry

    def _docs_with_pages(
        self,
        pages,
        *,
        human_review_approved=False,
        file_name="MRI_Report.pdf",
        doc_id=None,
    ):
        return [
            {
                "doc_id": doc_id or self.doc_id,
                "case_id": self.case_id,
                "file_name": file_name,
                "document_type": "INVESTIGATION",
                "processing_status": "COMPLETED",
                "document_status": "COMPLETED",
                "redacted_ocr_json": {
                    "human_review_approved": human_review_approved,
                    "pages": pages,
                },
            }
        ]

    def _payload_for_docs(self, docs, team2_output=None):
        from integration.evidence_service import build_policy_match_payload

        return build_policy_match_payload(
            case_row=self.case_row,
            docs=docs,
            team2_output=team2_output
            or {"case_number": self.case_number, "clinical_facts": []},
            team4_output=self.team4_output,
        )

    def test_actual_pii_page_schema_uses_page_key_for_discovery_and_navigation(self):
        from integration.evidence_service import build_policy_match_payload

        payload = build_policy_match_payload(
            case_row=self.case_row,
            docs=self.docs,
            team2_output=self.team2_output,
            team4_output=self.team4_output,
        )
        pages = payload["documents"][0]["pages"]
        self.assertEqual([p["page_number"] for p in pages], [1, 2, 3])
        self.assertEqual([p["width_px"] for p in pages], [1000, 1000, 1000])
        self.assertEqual([p["height_px"] for p in pages], [2000, 1000, 1000])
        p2_url = (
            f"/api/reviewer/cases/{self.case_id}/documents/{self.doc_id}/pages/2/masked-image/"
        )
        self.assertEqual(pages[1]["masked_image_url"], p2_url)

        c2 = payload["clinical_facts"][1]["citations"][0]
        self.assertEqual(c2["page_number"], 2)
        self.assertEqual(c2["page_url"], p2_url)
        self.assertEqual(len(c2["regions"]), 1)

    def test_backward_compatible_page_number_schema_still_works(self):
        import copy

        legacy_docs = copy.deepcopy(self.docs)
        for pg in legacy_docs[0]["redacted_ocr_json"]["pages"]:
            pg["page_number"] = pg.pop("page")
        legacy_docs[0]["redacted_ocr_json"].pop("human_review_approved", None)

        payload = self._payload_for_docs(legacy_docs, team2_output=self.team2_output)
        pages = payload["documents"][0]["pages"]
        self.assertEqual([p["page_number"] for p in pages], [1, 2, 3])
        self.assertIsNotNone(pages[0]["masked_image_url"])
        self.assertIsNotNone(pages[1]["masked_image_url"])
        self.assertIsNone(pages[2]["masked_image_url"])

        c2 = payload["clinical_facts"][1]["citations"][0]
        self.assertEqual(c2["page_number"], 2)
        self.assertEqual(len(c2["regions"]), 1)

    def test_rejects_residual_pii_and_invalid_geometry_not_released_pages(self):
        pages = [
            self._pii_page(1, image_status="NOT_RELEASED_RESIDUAL_PII", needs_human_review=True),
            self._pii_page(2, image_status="NOT_RELEASED_INVALID_GEOMETRY", needs_human_review=True),
            self._pii_page(3, image_status="NOT_RELEASED_SIZE_MISMATCH"),
            self._pii_page(4, image_status="NOT_RELEASED_COORDINATE_MISMATCH"),
            self._pii_page(5, image_status="HELD"),
            self._pii_page(6, image_status="NO_IMAGE"),
            self._pii_page(7, image_status="NOT_REQUESTED"),
        ]
        payload = self._payload_for_docs(self._docs_with_pages(pages))
        doc = payload["documents"][0]
        self.assertEqual([p["page_number"] for p in doc["pages"]], [1, 2, 3, 4, 5, 6, 7])
        for page in doc["pages"]:
            self.assertIsNone(page["masked_image_url"])
        self.assertFalse(doc["masked_available"])

    def test_human_review_pending_page_rejected_until_document_approved(self):
        pending_page = self._pii_page(1, needs_human_review=True)
        payload_pending = self._payload_for_docs(self._docs_with_pages([pending_page]))
        self.assertIsNone(payload_pending["documents"][0]["pages"][0]["masked_image_url"])
        self.assertFalse(payload_pending["documents"][0]["masked_available"])

        missing_flag_page = self._pii_page(2)
        missing_flag_page.pop("needs_human_review")
        payload_missing_flag = self._payload_for_docs(self._docs_with_pages([missing_flag_page]))
        self.assertIsNone(payload_missing_flag["documents"][0]["pages"][0]["masked_image_url"])
        self.assertFalse(payload_missing_flag["documents"][0]["masked_available"])

        approved_page = self._pii_page(1, image_status="masked", needs_human_review=True)
        payload_approved = self._payload_for_docs(
            self._docs_with_pages([approved_page], human_review_approved=True)
        )
        expected_url = (
            f"/api/reviewer/cases/{self.case_id}/documents/{self.doc_id}/pages/1/masked-image/"
        )
        self.assertEqual(payload_approved["documents"][0]["pages"][0]["masked_image_url"], expected_url)
        self.assertTrue(payload_approved["documents"][0]["masked_available"])

    def test_rejects_missing_invalid_dimensions_and_unsafe_masked_keys(self):
        pages = [
            self._pii_page(1),
            self._pii_page(2),
            self._pii_page(3, image_width_px=0),
            self._pii_page(4, image_height_px=-10),
            self._pii_page(5, image_width_px=1000.5),
            self._pii_page(6, image_width_px=True),
            self._pii_page(7, image_height_px="tall"),
            self._pii_page(8, masked_path="preprocessed/CASE-001/raw.png"),
            self._pii_page(9, masked_path="../raw-medical-docs/secret.png"),
            self._pii_page(10, masked_path=None),
        ]
        pages[0].pop("image_width_px")
        pages[0].pop("image_height_px")
        pages[1].pop("image_height_px")
        pages[9]["masked_image_path"] = None

        payload = self._payload_for_docs(self._docs_with_pages(pages))
        doc = payload["documents"][0]
        self.assertEqual(len(doc["pages"]), 10)
        for page in doc["pages"]:
            self.assertIsNone(page["masked_image_url"], msg=f"page {page['page_number']} leaked URL")
        self.assertFalse(doc["masked_available"])

    def test_strict_positive_int_and_page_number_validation(self):
        from integration.evidence_service import _to_positive_int

        for bad in (
            True,
            False,
            0,
            -1,
            1.5,
            -2.5,
            float("nan"),
            float("inf"),
            "0",
            "-1",
            "1.5",
            "abc",
            "",
            "   ",
            "1e2",
            "+2",
            None,
            [],
            {},
        ):
            self.assertIsNone(_to_positive_int(bad), msg=f"accepted invalid value {bad!r}")

        self.assertEqual(_to_positive_int(1), 1)
        self.assertEqual(_to_positive_int(42), 42)
        self.assertEqual(_to_positive_int(3.0), 3)
        self.assertEqual(_to_positive_int(" 7 "), 7)

        pages = [
            {"page": True, "image_status": "MASKED", "needs_human_review": False,
             "image_width_px": 100, "image_height_px": 100, "masked_image_path": "masked/x/p.png"},
            {"page": 1.5, "image_status": "MASKED", "needs_human_review": False,
             "image_width_px": 100, "image_height_px": 100, "masked_image_path": "masked/x/p.png"},
            {"page": "2.5", "image_status": "MASKED", "needs_human_review": False,
             "image_width_px": 100, "image_height_px": 100, "masked_image_path": "masked/x/p.png"},
            self._pii_page(2),
        ]
        payload = self._payload_for_docs(self._docs_with_pages(pages))
        doc_pages = payload["documents"][0]["pages"]
        self.assertEqual([p["page_number"] for p in doc_pages], [2])
        self.assertIsNotNone(doc_pages[0]["masked_image_url"])

    def test_partial_and_ambiguous_quotes_produce_no_highlights(self):
        page = self._pii_page(
            1,
            text_blocks=[
                {
                    "block_index": 0,
                    "block_id": 30,
                    "released": True,
                    "text": "Disc herniation at L4-L5",
                    "x": 0.1,
                    "y": 0.1,
                    "width": 0.5,
                    "height": 0.05,
                },
                {
                    "block_index": 1,
                    "block_id": 31,
                    "released": True,
                    "text": "Ambiguous finding text.",
                    "x": 0.1,
                    "y": 0.2,
                    "width": 0.5,
                    "height": 0.05,
                },
                {
                    "block_index": 2,
                    "block_id": 32,
                    "released": True,
                    "text": "Ambiguous finding text.",
                    "x": 0.1,
                    "y": 0.3,
                    "width": 0.5,
                    "height": 0.05,
                },
                {
                    "block_index": 3,
                    "block_id": 33,
                    "released": True,
                    "text": "Reliable unique finding.",
                    "x": 0.2,
                    "y": 0.4,
                    "width": 0.4,
                    "height": 0.04,
                },
            ],
        )
        docs = self._docs_with_pages([page])
        team2_output = {
            "case_number": self.case_number,
            "clinical_facts": [
                {
                    "fact_id": "F-QUOTES",
                    "citations": [
                        {
                            "file_name": "MRI_Report.pdf",
                            "page_number": 1,
                            "quote": "Disc herniation at L4-L5 level.",
                        },
                        {
                            "file_name": "MRI_Report.pdf",
                            "page_number": 1,
                            "quote": "Ambiguous finding text.",
                        },
                        {
                            "file_name": "MRI_Report.pdf",
                            "page_number": 1,
                            "quote": "Reliable unique finding.",
                        },
                        {
                            "file_name": "MRI_Report.pdf",
                            "quote": "Ambiguous finding text.",
                        },
                    ],
                }
            ],
        }
        payload = self._payload_for_docs(docs, team2_output=team2_output)
        citations = payload["clinical_facts"][0]["citations"]
        self.assertEqual(citations[0]["quote"], "Disc herniation at L4-L5 level.")
        self.assertEqual(citations[0]["regions"], [])
        self.assertEqual(citations[1]["regions"], [])
        self.assertEqual(len(citations[2]["regions"]), 1)
        self.assertEqual(citations[2]["regions"][0]["block_id"], 33)
        self.assertEqual(citations[3]["page_number"], None)
        self.assertEqual(citations[3]["regions"], [])

    def test_invalid_and_out_of_bounds_geometry_produces_no_regions(self):
        from integration.evidence_service import _normalize_polygon

        blocks = [
            {
                "block_index": 0,
                "block_id": 40,
                "released": True,
                "text": "Negative rect finding.",
                "x": -0.1,
                "y": 0.1,
                "width": 0.5,
                "height": 0.05,
            },
            {
                "block_index": 1,
                "block_id": 41,
                "released": True,
                "text": "Overflow rect finding.",
                "x": 0.8,
                "y": 0.1,
                "width": 0.5,
                "height": 0.05,
            },
            {
                "block_index": 2,
                "block_id": 42,
                "released": True,
                "text": "Out of bounds polygon finding.",
                "x": 0.1,
                "y": 0.1,
                "width": 0.5,
                "height": 0.05,
                "polygon": [[0.1, 0.1], [1.2, 0.1], [1.2, 0.2], [0.1, 0.2]],
            },
            {
                "block_index": 3,
                "block_id": 43,
                "released": True,
                "text": "Pixel bounding box overflow finding.",
                "bounding_box": [[100, 100], [1200, 100], [1200, 200], [100, 200]],
            },
            {
                "block_index": 4,
                "block_id": 44,
                "released": True,
                "text": "Zero area polygon finding.",
                "polygon": [[0.1, 0.1], [0.5, 0.1], [0.9, 0.1]],
            },
            {
                "block_index": 5,
                "block_id": 45,
                "released": True,
                "text": "Valid polygon finding.",
                "polygon": [[0.2, 0.2], [0.6, 0.2], [0.6, 0.25], [0.2, 0.25]],
            },
        ]
        no_dims_page = self._pii_page(
            2,
            text_blocks=[
                {
                    "block_index": 0,
                    "block_id": 46,
                    "released": True,
                    "text": "Pixel bbox without dimensions.",
                    "bounding_box": [[100, 100], [200, 100], [200, 200], [100, 200]],
                }
            ],
        )
        no_dims_page.pop("image_width_px")
        no_dims_page.pop("image_height_px")
        docs = self._docs_with_pages([self._pii_page(1, text_blocks=blocks), no_dims_page])
        quotes = [
            (1, "Negative rect finding."),
            (1, "Overflow rect finding."),
            (1, "Out of bounds polygon finding."),
            (1, "Pixel bounding box overflow finding."),
            (1, "Zero area polygon finding."),
            (1, "Valid polygon finding."),
            (2, "Pixel bbox without dimensions."),
        ]
        team2_output = {
            "case_number": self.case_number,
            "clinical_facts": [
                {
                    "fact_id": "F-GEOM",
                    "citations": [
                        {"file_name": "MRI_Report.pdf", "page_number": p, "quote": q}
                        for p, q in quotes
                    ],
                }
            ],
        }
        payload = self._payload_for_docs(docs, team2_output=team2_output)
        citations = payload["clinical_facts"][0]["citations"]
        for idx in range(5):
            self.assertEqual(citations[idx]["regions"], [], msg=f"citation {idx} got regions")
        valid_region = citations[5]["regions"][0]
        self.assertEqual(valid_region["block_id"], 45)
        self.assertEqual(valid_region["x"], 0.2)
        self.assertEqual(valid_region["y"], 0.2)
        self.assertEqual(valid_region["width"], 0.4)
        self.assertEqual(valid_region["height"], 0.05)
        self.assertEqual(citations[6]["regions"], [])

        self.assertIsNone(
            _normalize_polygon(
                [[0.1, 0.1], [1.4, 0.1], [1.4, 0.2], [0.1, 0.2]],
                1000,
                1000,
                pixel_mode=False,
            )
        )
        self.assertIsNone(
            _normalize_polygon(
                [[100, 100], [1200, 100], [1200, 200], [100, 200]],
                1000,
                1000,
                pixel_mode=True,
            )
        )
        self.assertIsNone(
            _normalize_polygon(
                [[100, 100], [600, 100], [600, 150], [100, 150]],
                None,
                None,
                pixel_mode=True,
            )
        )

    def test_duplicate_normalized_filenames_require_explicit_document_id(self):
        import copy

        second_doc_id = str(uuid.uuid4())
        second_doc = {
            "doc_id": second_doc_id,
            "case_id": self.case_id,
            "file_name": "MRI_Report_1_.pdf",
            "document_type": "INVESTIGATION",
            "processing_status": "COMPLETED",
            "document_status": "COMPLETED",
            "redacted_ocr_json": {
                "human_review_approved": False,
                "pages": [
                    self._pii_page(
                        1,
                        masked_path=f"masked/{self.case_number}/mri_dup_p1_masked.png",
                        text_blocks=[
                            {
                                "block_id": 90,
                                "released": True,
                                "text": "Second duplicate document finding.",
                                "x": 0.1,
                                "y": 0.1,
                                "width": 0.5,
                                "height": 0.05,
                            }
                        ],
                    )
                ],
            },
        }
        docs = [copy.deepcopy(self.docs[0]), second_doc]
        team2_output = {
            "case_number": self.case_number,
            "clinical_facts": [
                {
                    "fact_id": "F-DUP",
                    "name": "Duplicate filename check",
                    "citations": [
                        {
                            "file_name": "MRI_Report_1_.pdf",
                            "page_number": 1,
                            "quote": "Disc herniation at L4-L5 level.",
                        },
                        {
                            "document_id": second_doc_id,
                            "file_name": "MRI_Report_1_.pdf",
                            "page_number": 1,
                            "quote": "Second duplicate document finding.",
                        },
                    ],
                }
            ],
        }
        payload = self._payload_for_docs(docs, team2_output=team2_output)
        self.assertEqual(len(payload["documents"]), 2)
        first_url = f"/api/reviewer/cases/{self.case_id}/documents/{self.doc_id}/pages/1/masked-image/"
        second_url = (
            f"/api/reviewer/cases/{self.case_id}/documents/{second_doc_id}/pages/1/masked-image/"
        )
        self.assertEqual(payload["documents"][0]["pages"][0]["masked_image_url"], first_url)
        self.assertEqual(payload["documents"][1]["pages"][0]["masked_image_url"], second_url)

        citations = payload["clinical_facts"][0]["citations"]
        # An ambiguous filename must not highlight a different document.
        self.assertIsNone(citations[0]["document_id"])
        self.assertIsNone(citations[0]["page_url"])
        self.assertEqual(citations[0]["regions"], [])
        # An explicit document_id still resolves that exact document.
        self.assertEqual(citations[1]["document_id"], second_doc_id)
        self.assertEqual(citations[1]["page_url"], second_url)
        self.assertEqual(len(citations[1]["regions"]), 1)
        self.assertEqual(citations[1]["regions"][0]["block_id"], 90)

    def test_unverified_blocks_never_generate_highlight_regions(self):
        from integration.evidence_service import _extract_region_from_block

        variants = [
            ("verified finding text.", {"released": True}, 50),
            ("missing release text.", {}, 51),
            ("null release text.", {"released": None}, 52),
            ("false release text.", {"released": False}, 53),
            ("string release text.", {"released": "true"}, 54),
            ("integer release text.", {"released": 1}, 55),
        ]
        blocks = []
        citation_specs = []
        for idx, (text, flags, block_id) in enumerate(variants):
            block = {
                "block_index": idx,
                "block_id": block_id,
                "evidence_id": f"{self.doc_id}:p1:b{block_id}",
                "text": text,
                "x": 0.1,
                "y": round(0.1 + idx * 0.1, 2),
                "width": 0.5,
                "height": 0.05,
            }
            block.update(flags)
            blocks.append(block)
            citation_specs.append(
                {"file_name": "MRI_Report.pdf", "page_number": 1, "quote": text}
            )
        citation_specs.append(
            {"file_name": "MRI_Report.pdf", "quote": "missing release text."}
        )
        docs = self._docs_with_pages([self._pii_page(1, text_blocks=blocks)])
        team2_output = {
            "case_number": self.case_number,
            "clinical_facts": [
                {
                    "fact_id": "F-RELEASE",
                    "name": "Release gate",
                    "citations": citation_specs,
                }
            ],
        }
        payload = self._payload_for_docs(docs, team2_output=team2_output)
        citations = payload["clinical_facts"][0]["citations"]
        self.assertEqual(len(citations[0]["regions"]), 1)
        self.assertEqual(citations[0]["regions"][0]["block_id"], 50)
        for idx in range(1, len(variants)):
            self.assertEqual(citations[idx]["regions"], [], msg=f"variant {idx} generated regions")
        undiscovered = citations[-1]
        self.assertIsNone(undiscovered["page_number"])
        self.assertIsNone(undiscovered["page_url"])
        self.assertEqual(undiscovered["regions"], [])

        for idx in range(1, len(blocks)):
            self.assertIsNone(
                _extract_region_from_block(
                    blocks[idx],
                    doc_id=self.doc_id,
                    page_number=1,
                    block_index=idx,
                    width_px=1000,
                    height_px=1000,
                ),
                msg=f"block variant {idx} produced a region",
            )
        self.assertIsNotNone(
            _extract_region_from_block(
                blocks[0],
                doc_id=self.doc_id,
                page_number=1,
                block_index=0,
                width_px=1000,
                height_px=1000,
            )
        )

    def test_legacy_dimension_keys_do_not_unlock_masked_urls(self):
        page = self._pii_page(
            1,
            text_blocks=[
                {
                    "block_index": 0,
                    "block_id": 60,
                    "released": True,
                    "text": "Legacy dimension geometry finding.",
                    "bounding_box": [[100, 200], [600, 200], [600, 250], [100, 250]],
                }
            ],
        )
        page.pop("image_width_px")
        page.pop("image_height_px")
        page["width_px"] = 1000
        page["height_px"] = 1000
        docs = self._docs_with_pages([page])
        team2_output = {
            "case_number": self.case_number,
            "clinical_facts": [
                {
                    "fact_id": "F-LEGACY-DIMS",
                    "name": "Legacy dimensions",
                    "citations": [
                        {
                            "file_name": "MRI_Report.pdf",
                            "page_number": 1,
                            "quote": "Legacy dimension geometry finding.",
                        }
                    ],
                }
            ],
        }
        payload = self._payload_for_docs(docs, team2_output=team2_output)
        doc = payload["documents"][0]
        self.assertIsNone(doc["pages"][0]["masked_image_url"])
        self.assertFalse(doc["masked_available"])
        citation = payload["clinical_facts"][0]["citations"][0]
        self.assertIsNone(citation["page_url"])
        # Legacy dimensions may still normalize pixel geometry without unlocking the URL.
        self.assertEqual(len(citation["regions"]), 1)
        region = citation["regions"][0]
        self.assertEqual(region["x"], 0.1)
        self.assertEqual(region["y"], 0.2)
        self.assertEqual(region["width"], 0.5)
        self.assertEqual(region["height"], 0.05)

    def test_invalid_explicit_document_id_never_falls_back_to_filename(self):
        from integration.evidence_service import build_policy_match_payload

        team2_output = {
            "case_number": self.case_number,
            "clinical_facts": [
                {
                    "fact_id": "F-BAD-IDS",
                    "name": "Invalid explicit document ids",
                    "citations": [
                        {
                            "document_id": "MISSING-DOC-ID",
                            "file_name": "MRI_Report.pdf",
                            "page_number": 1,
                            "quote": "Disc herniation at L4-L5 level.",
                        },
                        {
                            "doc_id": "MISSING-ALIAS",
                            "file_name": "MRI_Report.pdf",
                            "quote": "Left nerve root impingement noted.",
                        },
                    ],
                }
            ],
        }
        payload = build_policy_match_payload(
            case_row=self.case_row,
            docs=self.docs,
            team2_output=team2_output,
        )
        first, second = payload["clinical_facts"][0]["citations"]
        self.assertEqual(first["document_id"], "MISSING-DOC-ID")
        self.assertEqual(first["page_number"], 1)
        self.assertIsNone(first["page_url"])
        self.assertEqual(first["regions"], [])
        self.assertEqual(second["document_id"], "MISSING-ALIAS")
        self.assertIsNone(second["page_number"])
        self.assertIsNone(second["page_url"])
        self.assertEqual(second["regions"], [])

    def test_valid_explicit_document_ids_resolve_without_filename_matching(self):
        from integration.evidence_service import build_policy_match_payload

        team2_output = {
            "case_number": self.case_number,
            "clinical_facts": [
                {
                    "fact_id": "F-VALID-IDS",
                    "name": "Valid explicit document ids",
                    "citations": [
                        {
                            "document_id": self.doc_id,
                            "file_name": "Not_The_Actual_File.pdf",
                            "page_number": 1,
                            "quote": "Disc herniation at L4-L5 level.",
                        },
                        {
                            "doc_id": self.doc_id,
                            "file_name": "MRI_Report.pdf",
                            "quote": "Left nerve root impingement noted.",
                        },
                    ],
                }
            ],
        }
        payload = build_policy_match_payload(
            case_row=self.case_row,
            docs=self.docs,
            team2_output=team2_output,
        )
        p1_url = f"/api/reviewer/cases/{self.case_id}/documents/{self.doc_id}/pages/1/masked-image/"
        p2_url = f"/api/reviewer/cases/{self.case_id}/documents/{self.doc_id}/pages/2/masked-image/"
        first, second = payload["clinical_facts"][0]["citations"]
        self.assertEqual(first["document_id"], self.doc_id)
        self.assertEqual(first["page_url"], p1_url)
        self.assertEqual(first["regions"][0]["block_id"], 10)
        self.assertEqual(second["document_id"], self.doc_id)
        self.assertEqual(second["page_number"], 2)
        self.assertEqual(second["page_url"], p2_url)
        self.assertEqual(second["regions"][0]["block_id"], 21)

    def test_filename_only_citations_still_resolve_by_normalized_name(self):
        from integration.evidence_service import build_policy_match_payload

        team2_output = {
            "case_number": self.case_number,
            "clinical_facts": [
                {
                    "fact_id": "F-FILENAME",
                    "name": "Filename-only resolution",
                    "citations": [
                        {
                            "file_name": "mri_report_1_.pdf",
                            "quote": "Left nerve root impingement noted.",
                        },
                        {
                            "file_name": "MRI_Report.pdf",
                            "page_number": 1,
                            "quote": "Disc herniation at L4-L5 level.",
                        },
                    ],
                }
            ],
        }
        payload = build_policy_match_payload(
            case_row=self.case_row,
            docs=self.docs,
            team2_output=team2_output,
        )
        p1_url = f"/api/reviewer/cases/{self.case_id}/documents/{self.doc_id}/pages/1/masked-image/"
        p2_url = f"/api/reviewer/cases/{self.case_id}/documents/{self.doc_id}/pages/2/masked-image/"
        first, second = payload["clinical_facts"][0]["citations"]
        self.assertEqual(first["document_id"], self.doc_id)
        self.assertEqual(first["page_number"], 2)
        self.assertEqual(first["page_url"], p2_url)
        self.assertEqual(first["regions"][0]["block_id"], 21)
        self.assertEqual(second["document_id"], self.doc_id)
        self.assertEqual(second["page_url"], p1_url)
        self.assertEqual(second["regions"][0]["block_id"], 10)

    def test_preserves_existing_evidence_when_new_sources_are_unavailable(self):
        import copy

        from integration.evidence_service import build_policy_match_payload

        initial = build_policy_match_payload(
            case_row=self.case_row,
            docs=self.docs,
            team2_output=self.team2_output,
            team4_output=self.team4_output,
        )
        existing_payload = copy.deepcopy(initial)
        empty = build_policy_match_payload(case_row=self.case_row, docs=[],
                                           team2_output={"clinical_facts": []}, existing_payload=initial)
        self.assertEqual(empty["documents"], [])
        self.assertEqual(empty["clinical_facts"], [])
        unavailable_team2 = {"case_number": self.case_number}

        absent_docs = build_policy_match_payload(
            case_row=self.case_row,
            docs=[],
            team2_output=unavailable_team2,
            existing_payload=existing_payload,
        )
        self.assertEqual(absent_docs["documents"], initial["documents"])
        self.assertEqual(absent_docs["clinical_facts"], initial["clinical_facts"])

        no_ocr_doc = {
            "doc_id": self.doc_id,
            "case_id": self.case_id,
            "file_name": "MRI_Report.pdf",
            "document_type": "INVESTIGATION",
        }
        missing_ocr = build_policy_match_payload(
            case_row=self.case_row,
            docs=[no_ocr_doc],
            team2_output=unavailable_team2,
            existing_payload=existing_payload,
        )
        self.assertEqual(missing_ocr["documents"], initial["documents"])
        self.assertEqual(missing_ocr["clinical_facts"], initial["clinical_facts"])

        empty_ocr_doc = copy.deepcopy(no_ocr_doc)
        empty_ocr_doc["redacted_ocr_json"] = {"pages": []}
        empty_ocr = build_policy_match_payload(
            case_row=self.case_row,
            docs=[empty_ocr_doc],
            team2_output=unavailable_team2,
            existing_payload=existing_payload,
        )
        self.assertEqual(empty_ocr["documents"], initial["documents"])
        self.assertEqual(empty_ocr["clinical_facts"], initial["clinical_facts"])

        no_facts = build_policy_match_payload(
            case_row=self.case_row,
            docs=self.docs,
            team2_output=unavailable_team2,
            existing_payload=existing_payload,
        )
        self.assertEqual(no_facts["documents"], initial["documents"])
        self.assertEqual(no_facts["clinical_facts"], initial["clinical_facts"])

        updated_team2 = {
            "case_number": self.case_number,
            "clinical_facts": [
                {
                    "fact_id": "F-NEW",
                    "category": "DIAGNOSIS",
                    "name": "Updated new fact",
                    "citations": [],
                }
            ],
        }
        updated = build_policy_match_payload(
            case_row=self.case_row,
            docs=self.docs,
            team2_output=updated_team2,
            existing_payload=existing_payload,
        )
        self.assertEqual(updated["documents"], initial["documents"])
        self.assertEqual(len(updated["clinical_facts"]), 1)
        self.assertEqual(updated["clinical_facts"][0]["fact_id"], "F-NEW")
