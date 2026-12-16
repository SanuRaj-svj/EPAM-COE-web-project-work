from __future__ import annotations

from pathlib import Path
import sys
from typing import Any
import uuid

from policy_intelligence.models import PolicyClause, PolicyDocument
from policy_intelligence.serializers import PolicyClauseSerializer

from integration.org_utils import is_insurer_name

ROOT = Path(__file__).resolve().parents[2]
SPRINT3_TEAM2_DIR = ROOT / "sprint-3-team-2"
SPRINT3_TEAM4_DIR = ROOT / "sprint-3-team-4"

REVIEWER_STATUS_PROCESSING = "PROCESSING"
REVIEWER_STATUS_READY = "READY_FOR_REVIEW"
REVIEWER_STATUS_FAILED = "PROCESSING_FAILED"

_IN_PROGRESS_DOC_STATUSES = {
    "UPLOADED",
    "QUEUED",
    "PROCESSING_OCR",
    "ACTION_REQUIRED",
    "RFI_RESCAN_REQUIRED",
    "WAITING_FOR_REPLACEMENT",
    "REPROCESSING",
    "FAILED",
}


REVIEWER_DECISION_CHOICES = {
    "RECOMMEND_APPROVAL": "Recommend Approval",
    "RECOMMEND_REJECTION": "Recommend Rejection",
    "REQUEST_ADDITIONAL_INFO": "Request Additional Information",
}


class ReviewerDecisionError(ValueError):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _ensure_sprint3_paths() -> None:
    for directory in (SPRINT3_TEAM4_DIR, SPRINT3_TEAM2_DIR):
        if directory.exists() and str(directory) not in sys.path:
            sys.path.insert(0, str(directory))


def _load_team1_clauses() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    try:
        approved_qs = (
            PolicyClause.objects.filter(review_status="APPROVED")
            .select_related("attributes", "document")
            .prefetch_related("evidence")
            .order_by("page_start", "clause_number", "id")
        )
        clauses_list = list(approved_qs)
        serialized = PolicyClauseSerializer(clauses_list, many=True).data
        total_clauses = PolicyClause.objects.count()
        pending_clauses = PolicyClause.objects.filter(
            review_status__in=["PENDING", "NEEDS_REVIEW"]
        ).count()
        first_doc = (
            clauses_list[0].document
            if clauses_list
            else PolicyDocument.objects.order_by("-created_at").first()
        )
        categories = sorted({
            str(c.primary_category).strip()
            for c in clauses_list
            if getattr(c, "primary_category", None)
        })
        policy_meta = {
            "available": True,
            "insurer": first_doc.insurer_name if first_doc else None,
            "product": first_doc.product_name if first_doc else None,
            "version": first_doc.policy_version if first_doc else None,
            "effective_from": first_doc.effective_from.isoformat() if first_doc and first_doc.effective_from else None,
            "effective_to": first_doc.effective_to.isoformat() if first_doc and first_doc.effective_to else None,
            "categories": categories,
            "approved_clauses_count": len(serialized),
            "pending_clauses_count": pending_clauses,
            "total_clauses_count": total_clauses,
        }
        return serialized, policy_meta
    except Exception:
        return [], {
            "available": False,
            "insurer": None,
            "product": None,
            "version": None,
            "effective_from": None,
            "effective_to": None,
            "categories": [],
            "approved_clauses_count": 0,
            "pending_clauses_count": 0,
            "total_clauses_count": 0,
        }


def _load_jobs_by_case(case_ids: list[str] | None = None) -> dict[str, list[Any]]:
    by_case: dict[str, list[Any]] = {}
    try:
        from uploader.models import ProcessingJob

        qs = ProcessingJob.objects.order_by("-created_at")
        if case_ids is not None:
            valid_uuids = []
            for raw_id in case_ids:
                try:
                    valid_uuids.append(uuid.UUID(str(raw_id)))
                except (ValueError, TypeError):
                    continue
            if not valid_uuids:
                return {}
            qs = qs.filter(case_id__in=valid_uuids)
        for job in qs:
            by_case.setdefault(str(job.case_id), []).append(job)
    except Exception:
        return {}
    return by_case


def _evaluate_health(
    case_row: dict[str, Any],
    docs: list[dict[str, Any]],
    jobs: list[Any],
    *,
    exclude_job_id: str | None = None,
) -> dict[str, Any]:
    relevant_jobs = [j for j in jobs if not exclude_job_id or str(j.job_id) != str(exclude_job_id)]
    has_active_job = any(j.status in {"QUEUED", "RUNNING"} for j in relevant_jobs)

    pipeline_stage = str(case_row.get("pipeline_stage") or "").upper()
    raw_case_status = str(case_row.get("case_status") or "").upper()

    docs_by_id = {str(d.get("doc_id") or ""): d for d in docs}
    latest_failed_job = None
    seen_targets: set[tuple[str, str]] = set()
    for j in relevant_jobs:
        target = (str(j.job_type or ""), str(j.doc_id or ""))
        if target in seen_targets:
            continue
        seen_targets.add(target)
        if j.status != "FAILED":
            continue
        if j.doc_id and str(j.doc_id) in docs_by_id:
            doc_ps = str(docs_by_id[str(j.doc_id)].get("processing_status") or "").upper()
            if doc_ps == "COMPLETED" and pipeline_stage == "COMPLETED":
                continue
        elif pipeline_stage == "COMPLETED" and j.job_type not in {
            "CASE_PACKAGE_MATCHING",
            "CASE_RFI_EVALUATION",
        }:
            continue
        latest_failed_job = j
        break

    failed_doc = next(
        (
            d
            for d in docs
            if str(d.get("processing_status") or "").upper() == "FAILED"
            or str(d.get("document_status") or "").upper() == "FAILED"
        ),
        None,
    )

    is_failed = (not has_active_job) and (
        pipeline_stage == "OCR_FAILED"
        or raw_case_status in {"FAILED", "PROCESSING_FAILED"}
        or failed_doc is not None
        or latest_failed_job is not None
    )

    docs_ready = bool(docs) and all(
        str(d.get("processing_status") or "").upper() == "COMPLETED"
        and str(d.get("document_status") or "").upper() not in _IN_PROGRESS_DOC_STATUSES
        for d in docs
    )

    pipeline_done = (not has_active_job) and (not is_failed) and pipeline_stage == "COMPLETED" and docs_ready

    failure_reason = None
    if is_failed:
        if latest_failed_job is not None and latest_failed_job.error_message:
            failure_reason = f"Processing failed ({latest_failed_job.job_type}): {latest_failed_job.error_message}"
        elif failed_doc is not None:
            reason = failed_doc.get("rfi_reason") or "Document processing failed."
            failure_reason = f"{failed_doc.get('file_name') or 'Document'}: {reason}"
        else:
            failure_reason = "Case document processing failed."

    pending_reason = None
    if not pipeline_done and not is_failed:
        if pipeline_stage == "RFI_RESCAN_REQUIRED" or any(
            str(d.get("processing_status") or "").upper() == "RFI_BLURRY_SCAN"
            or str(d.get("document_status") or "").upper() == "RFI_RESCAN_REQUIRED"
            for d in docs
        ):
            pending_reason = "Waiting for coordinator page replacement / clearer scan before downstream matching."
        elif pipeline_stage == "PENDING_HUMAN_REVIEW" or any(
            str(d.get("document_status") or "").upper() == "ACTION_REQUIRED" for d in docs
        ):
            pending_reason = "Waiting for coordinator OCR text verification before downstream matching."
        else:
            pending_reason = (
                "Case documents are currently processing through OCR, PII redaction, "
                "clinical extraction, and policy matching."
            )

    return {
        "has_active_job": has_active_job,
        "is_failed": is_failed,
        "docs_ready": docs_ready,
        "pipeline_done": pipeline_done,
        "failure_reason": failure_reason,
        "pending_reason": pending_reason,
    }


def _has_team1_2_4_results(
    *,
    team2_output: dict[str, Any] | None,
    team4_output: dict[str, Any] | None,
    policy_meta: dict[str, Any] | None = None,
) -> bool:
    if policy_meta is not None and not policy_meta.get("available", True):
        return False
    if not isinstance(team2_output, dict) or not isinstance(team4_output, dict):
        return False
    pv = team2_output.get("policy_verification")
    if not isinstance(pv, dict) or not pv.get("overall_status"):
        return False
    if team4_output.get("admissibility_confidence_score") is None:
        return False
    return True


def _resolve_insurer_and_hospital(
    case_row: dict[str, Any],
    *,
    policy_meta: dict[str, Any] | None = None,
) -> dict[str, str | None]:
    """Resolve distinct insurer_name, hospital_name, and hospital_reg_no without
    ever exposing an insurer name or coordinator org as hospital info.
    """
    audit = case_row.get("case_audit_summary") if isinstance(case_row.get("case_audit_summary"), dict) else {}
    ctx = audit.get("case_context") if isinstance(audit.get("case_context"), dict) else {}
    s2 = audit.get("sprint2_team2") if isinstance(audit.get("sprint2_team2"), dict) else {}
    s2_out = s2.get("output") if isinstance(s2.get("output"), dict) else {}

    ctx_insurer = str(ctx.get("insurer_name") or "").strip() or None
    policy_insurer = str((policy_meta or {}).get("insurer") or "").strip() or None

    raw_reg = str(case_row.get("hospital_reg_no") or "").strip() or None
    reg_is_insurer = bool(
        raw_reg
        and (
            is_insurer_name(raw_reg)
            or (ctx_insurer and raw_reg.lower() == ctx_insurer.lower())
            or (policy_insurer and raw_reg.lower() == policy_insurer.lower())
        )
    )
    inferred_insurer = raw_reg if (raw_reg and is_insurer_name(raw_reg)) else None
    hospital_reg_no = None if reg_is_insurer else raw_reg

    ctx_hospital = str(ctx.get("hospital_name") or "").strip() or None
    s2_hospital = str(s2_out.get("hospital_name") or "").strip() or None
    hospital_name = None
    for candidate in (ctx_hospital, s2_hospital):
        if candidate and not is_insurer_name(candidate):
            hospital_name = candidate
            break

    insurer_name = ctx_insurer or policy_insurer or inferred_insurer
    return {
        "insurer_name": insurer_name,
        "hospital_name": hospital_name,
        "hospital_reg_no": hospital_reg_no,
    }


def _build_team2_raw_case(
    case_row: dict[str, Any],
    docs: list[dict[str, Any]],
) -> dict[str, Any] | None:
    bundle = case_row.get("master_fhir_bundle_json")
    if not isinstance(bundle, dict) or ("diagnoses" not in bundle and "procedures" not in bundle):
        return None
    audit = case_row.get("case_audit_summary") if isinstance(case_row.get("case_audit_summary"), dict) else {}
    identity = _resolve_insurer_and_hospital(case_row)
    return {
        "case_number": case_row.get("case_number") or str(case_row.get("case_id")),
        "hospital": identity["hospital_name"],
        "admission_date": bundle.get("admission_date") or case_row.get("admission_date"),
        "discharge_date": bundle.get("discharge_date") or case_row.get("discharge_date"),
        "diagnoses": list(bundle.get("diagnoses") or []),
        "procedures": list(bundle.get("procedures") or []),
        "documents": [
            {
                "doc_id": str(d.get("doc_id") or ""),
                "file_name": d.get("file_name") or "",
            }
            for d in docs
            if d.get("file_name")
        ],
        "case_context": audit.get("case_context") if isinstance(audit.get("case_context"), dict) else {},
    }


def _evaluate_with_team2_and_team4(
    case_row: dict[str, Any],
    docs: list[dict[str, Any]],
    approved_clauses: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None]:
    raw_case = _build_team2_raw_case(case_row, docs)
    if raw_case is None:
        return None, None, "Clinical findings extraction has not completed for this case yet."

    _ensure_sprint3_paths()
    from policy_matching.adapters import document_key, normalize_case
    from policy_matching.engine import match_case
    from policy_matching.export import export_clinical_facts
    from admissibility_engine import calculate_admissibility_confidence

    audit = case_row.get("case_audit_summary") if isinstance(case_row.get("case_audit_summary"), dict) else {}
    sprint2_pkg = None
    if isinstance(audit.get("sprint2_team2"), dict) and isinstance(audit["sprint2_team2"].get("output"), dict):
        sprint2_pkg = audit["sprint2_team2"]["output"]

    masked_index: dict[str, str] = {}
    for d in docs:
        red = d.get("redacted_ocr_json")
        fname = d.get("file_name")
        if isinstance(red, dict) and fname:
            text = red.get("masked_text")
            if isinstance(text, str):
                masked_index[document_key(fname)] = text

    patient = normalize_case(raw_case)
    raw_result = match_case(patient, approved_clauses, masked_index or None, sprint2_pkg)
    team2_output = export_clinical_facts(raw_case, raw_result)
    team4_output = calculate_admissibility_confidence(team2_output)
    return team2_output, team4_output, None


def _resolve_team2_and_team4(
    case_row: dict[str, Any],
    docs: list[dict[str, Any]],
    team1_clauses: list[dict[str, Any]],
    policy_meta: dict[str, Any],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None]:
    audit = case_row.get("case_audit_summary") if isinstance(case_row.get("case_audit_summary"), dict) else {}
    stored_team2 = audit.get("sprint3_team2") if isinstance(audit.get("sprint3_team2"), dict) else None
    stored_team4 = audit.get("sprint3_team4") if isinstance(audit.get("sprint3_team4"), dict) else None

    stored_pv = (stored_team2 or {}).get("policy_verification") or {}
    clause_count_matches = stored_pv.get("approved_clauses_used") == len(team1_clauses)

    if (
        policy_meta.get("available", True)
        and stored_team2 is not None
        and stored_team4 is not None
        and clause_count_matches
        and _has_team1_2_4_results(
            team2_output=stored_team2,
            team4_output=stored_team4,
            policy_meta=policy_meta,
        )
    ):
        return stored_team2, stored_team4, None

    if not policy_meta.get("available", True):
        return None, None, "Policy clause catalogue is currently unavailable."

    try:
        return _evaluate_with_team2_and_team4(case_row, docs, team1_clauses)
    except Exception as exc:
        return None, None, f"Evaluation pending: {type(exc).__name__}"


def evaluate_and_persist_reviewer_results(
    sb,
    case_id: str,
    *,
    current_job_id: str | None = None,
) -> bool:
    """Persist Team 1/2/4 evaluation on claims_cases once case processing finishes."""
    case_rows = (
        sb.table("claims_cases")
        .select("*")
        .eq("case_id", str(case_id))
        .execute()
        .data
        or []
    )
    if not case_rows:
        return False
    case_row = case_rows[0]

    docs = (
        sb.table("claim_documents")
        .select("doc_id, case_id, file_name, processing_status, document_status, redacted_ocr_json")
        .eq("case_id", str(case_id))
        .execute()
        .data
        or []
    )
    jobs = _load_jobs_by_case([str(case_id)]).get(str(case_id), [])
    health = _evaluate_health(case_row, docs, jobs, exclude_job_id=current_job_id)
    if not health["pipeline_done"]:
        return False

    team1_clauses, policy_meta = _load_team1_clauses()
    if not policy_meta.get("available", True):
        return False

    team2_output, team4_output, _ = _evaluate_with_team2_and_team4(case_row, docs, team1_clauses)
    if not _has_team1_2_4_results(
        team2_output=team2_output,
        team4_output=team4_output,
        policy_meta=policy_meta,
    ):
        return False

    audit = dict(case_row.get("case_audit_summary") or {})
    audit["sprint3_team2"] = team2_output
    audit["sprint3_team4"] = team4_output

    score = team4_output["admissibility_confidence_score"]
    sb.table("claims_cases").update({
        "case_audit_summary": audit,
        "admissibility_score": score,
    }).eq("case_id", str(case_id)).execute()
    return True


def list_reviewer_cases(sb, *, limit: int = 100) -> list[dict[str, Any]]:
    raw_cases = (
        sb.table("claims_cases")
        .select(
            "case_id, case_number, patient_pseudo_id, hospital_reg_no, "
            "package_code, primary_diagnosis, requested_procedure, "
            "admissibility_score, case_status, pipeline_stage, "
            "total_documents, created_at, updated_at, case_audit_summary, master_fhir_bundle_json"
        )
        .order("created_at", desc=True)
        .execute()
        .data
        or []
    )

    cases: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for row in raw_cases:
        cid = str(row.get("case_id") or "")
        if not cid or cid in seen_ids:
            continue
        seen_ids.add(cid)
        cases.append(row)
        if len(cases) >= limit:
            break

    docs_by_case: dict[str, list[dict[str, Any]]] = {}
    try:
        doc_rows = (
            sb.table("claim_documents")
            .select("doc_id, case_id, file_name, processing_status, document_status, redacted_ocr_json")
            .execute()
            .data
            or []
        )
        for doc in doc_rows:
            cid = str(doc.get("case_id") or "")
            if cid:
                docs_by_case.setdefault(cid, []).append(doc)
    except Exception:
        docs_by_case = {}

    rfis_by_case: dict[str, dict[str, Any]] = {}
    try:
        rfi_rows = (
            sb.table("rfi_records")
            .select("case_id, rfi_status, matched_package_code, missing_documents")
            .execute()
            .data
            or []
        )
        for row in rfi_rows:
            cid = str(row.get("case_id") or "")
            if cid:
                rfis_by_case[cid] = row
    except Exception:
        pass

    jobs_by_case = _load_jobs_by_case([str(c["case_id"]) for c in cases])
    team1_clauses, policy_meta = _load_team1_clauses()

    items: list[dict[str, Any]] = []
    for c in cases:
        cid = str(c.get("case_id") or "")
        case_docs = docs_by_case.get(cid, [])
        case_jobs = jobs_by_case.get(cid, [])
        audit = c.get("case_audit_summary") if isinstance(c.get("case_audit_summary"), dict) else {}
        team2_sprint2 = audit.get("sprint2_team2") if isinstance(audit.get("sprint2_team2"), dict) else {}
        rfi = rfis_by_case.get(cid, {})

        health = _evaluate_health(c, case_docs, case_jobs)
        team2_out = None
        team4_out = None
        if health["pipeline_done"]:
            team2_out, team4_out, _ = _resolve_team2_and_team4(c, case_docs, team1_clauses, policy_meta)

        has_ready_results = health["pipeline_done"] and _has_team1_2_4_results(
            team2_output=team2_out,
            team4_output=team4_out,
            policy_meta=policy_meta,
        )

        if health["is_failed"]:
            reviewer_status = REVIEWER_STATUS_FAILED
        elif has_ready_results:
            reviewer_status = REVIEWER_STATUS_READY
        else:
            reviewer_status = REVIEWER_STATUS_PROCESSING

        pv = (team2_out or {}).get("policy_verification") or {}
        score = team4_out.get("admissibility_confidence_score") if has_ready_results and team4_out else None
        identity = _resolve_insurer_and_hospital(c, policy_meta=policy_meta)

        items.append({
            "case_id": cid,
            "case_number": c.get("case_number"),
            "patient_pseudo_id": c.get("patient_pseudo_id"),
            "insurer_name": identity["insurer_name"],
            "hospital_name": identity["hospital_name"],
            "hospital_reg_no": identity["hospital_reg_no"],
            "package_code": (
                c.get("package_code")
                or (pv.get("package") or {}).get("package_code")
                or team2_sprint2.get("package_code")
                or rfi.get("matched_package_code")
            ),
            "primary_diagnosis": c.get("primary_diagnosis"),
            "requested_procedure": c.get("requested_procedure"),
            "case_status": reviewer_status,
            "policy_verification_status": pv.get("overall_status") if has_ready_results else None,
            "pipeline_stage": c.get("pipeline_stage"),
            "admissibility_score": float(score) if score is not None else None,
            "total_documents": len(case_docs) if cid in docs_by_case else (c.get("total_documents") or 0),
            "rfi_status": rfi.get("rfi_status"),
            "created_at": c.get("created_at"),
            "updated_at": c.get("updated_at"),
        })
    return items


def get_reviewer_case_detail(sb, case_id: str) -> dict[str, Any] | None:
    case_rows = (
        sb.table("claims_cases")
        .select("*")
        .eq("case_id", str(case_id))
        .execute()
        .data
        or []
    )
    if not case_rows:
        return None
    case_row = case_rows[0]

    docs = (
        sb.table("claim_documents")
        .select(
            "doc_id, case_id, file_name, document_type, processing_status, "
            "document_status, redacted_ocr_json, extracted_clinical_facts, uploaded_at, audit_summary, rfi_reason"
        )
        .eq("case_id", str(case_id))
        .order("uploaded_at", desc=False)
        .execute()
        .data
        or []
    )

    rfi_rows = (
        sb.table("rfi_records")
        .select("rfi_id, rfi_status, matched_package_code, missing_documents, rfi_message, updated_at")
        .eq("case_id", str(case_id))
        .execute()
        .data
        or []
    )
    rfi_row = rfi_rows[0] if rfi_rows else None

    team1_clauses, policy_meta = _load_team1_clauses()
    jobs = _load_jobs_by_case([str(case_id)]).get(str(case_id), [])
    health = _evaluate_health(case_row, docs, jobs)

    team2_output: dict[str, Any] | None = None
    team4_output: dict[str, Any] | None = None
    eval_note: str | None = None

    if health["is_failed"]:
        reviewer_status = REVIEWER_STATUS_FAILED
        eval_note = health["failure_reason"]
    elif not health["pipeline_done"]:
        reviewer_status = REVIEWER_STATUS_PROCESSING
        eval_note = health["pending_reason"]
    else:
        team2_output, team4_output, eval_note = _resolve_team2_and_team4(
            case_row,
            docs,
            team1_clauses,
            policy_meta,
        )
        if _has_team1_2_4_results(
            team2_output=team2_output,
            team4_output=team4_output,
            policy_meta=policy_meta,
        ):
            reviewer_status = REVIEWER_STATUS_READY
        else:
            reviewer_status = REVIEWER_STATUS_PROCESSING
            team2_output = None
            team4_output = None
            if not eval_note:
                eval_note = "Waiting for Team 1, Team 2, and Team 4 evaluation results."

    audit = case_row.get("case_audit_summary") if isinstance(case_row.get("case_audit_summary"), dict) else {}
    pv = (team2_output or {}).get("policy_verification") or {}
    sprint2_info = audit.get("sprint2_team2") if isinstance(audit.get("sprint2_team2"), dict) else {}
    sprint2_output = sprint2_info.get("output") if isinstance(sprint2_info.get("output"), dict) else {}
    sprint2_selected = sprint2_info.get("selected_package") if isinstance(sprint2_info.get("selected_package"), dict) else {}
    sprint2_patient = sprint2_info.get("patient") if isinstance(sprint2_info.get("patient"), dict) else {}
    case_context = audit.get("case_context") if isinstance(audit.get("case_context"), dict) else {}
    bundle = case_row.get("master_fhir_bundle_json") if isinstance(case_row.get("master_fhir_bundle_json"), dict) else {}

    diagnoses_list = [
        d.get("name")
        for d in (bundle.get("diagnoses") or [])
        if isinstance(d, dict) and d.get("name")
    ]
    procedures_list = [
        p.get("name")
        for p in (bundle.get("procedures") or [])
        if isinstance(p, dict) and p.get("name")
    ]
    if not diagnoses_list and isinstance(sprint2_info.get("diagnoses"), list):
        diagnoses_list = [str(x) for x in sprint2_info["diagnoses"] if x]
    if not procedures_list and isinstance(sprint2_info.get("procedures"), list):
        procedures_list = [str(x) for x in sprint2_info["procedures"] if x]

    score = team4_output.get("admissibility_confidence_score") if reviewer_status == REVIEWER_STATUS_READY and team4_output else None
    reviewer_decision = audit.get("reviewer_decision") if isinstance(audit.get("reviewer_decision"), dict) else None
    identity = _resolve_insurer_and_hospital(case_row, policy_meta=policy_meta)

    return {
        "case": {
            "case_id": str(case_row.get("case_id") or ""),
            "case_number": case_row.get("case_number"),
            "claim_reference": (
                case_context.get("claim_reference")
                or sprint2_output.get("medication_number")
                or (rfi_row or {}).get("rfi_id")
            ),
            "patient_name": case_context.get("patient_name"),
            "patient_pseudo_id": case_row.get("patient_pseudo_id"),
            "patient_age": sprint2_patient.get("age") if sprint2_patient.get("age") is not None else case_context.get("patient_age"),
            "patient_gender": case_row.get("patient_gender") or sprint2_patient.get("sex"),
            "contact_details": None,
            "insurer_name": identity["insurer_name"],
            "policy_number": case_context.get("policy_number") or case_row.get("policy_number"),
            "sum_insured": case_context.get("sum_insured"),
            "hospital_name": identity["hospital_name"],
            "hospital_reg_no": identity["hospital_reg_no"],
            "doctor_reg_no": case_row.get("doctor_reg_no"),
            "package_code": (
                case_row.get("package_code")
                or (pv.get("package") or {}).get("package_code")
                or sprint2_info.get("package_code")
                or (rfi_row or {}).get("matched_package_code")
            ),
            "package_name": sprint2_selected.get("package_name"),
            "procedure_code": sprint2_selected.get("procedure_code"),
            "primary_diagnosis": case_row.get("primary_diagnosis") or (diagnoses_list[0] if diagnoses_list else None),
            "requested_procedure": case_row.get("requested_procedure") or (procedures_list[0] if procedures_list else None),
            "diagnoses": diagnoses_list,
            "procedures": procedures_list,
            "admission_date": case_row.get("admission_date") or bundle.get("admission_date"),
            "discharge_date": case_row.get("discharge_date") or bundle.get("discharge_date"),
            "admissibility_score": float(score) if score is not None else None,
            "case_status": reviewer_status,
            "policy_verification_status": pv.get("overall_status") if reviewer_status == REVIEWER_STATUS_READY else None,
            "pipeline_stage": case_row.get("pipeline_stage"),
            "total_documents": len(docs) or case_row.get("total_documents") or 0,
            "created_at": case_row.get("created_at"),
            "updated_at": case_row.get("updated_at"),
        },
        "policy": {
            **policy_meta,
            "insurer": identity["insurer_name"],
            "clauses": team1_clauses,
        },
        "team2_matching": team2_output,
        "team4_confidence": team4_output,
        "rfi": rfi_row,
        "reviewer_decision": reviewer_decision,
        "documents": [
            {
                "doc_id": str(d.get("doc_id") or ""),
                "file_name": d.get("file_name"),
                "document_kind": (d.get("audit_summary") or {}).get("document_kind")
                if isinstance(d.get("audit_summary"), dict)
                else None,
                "processing_status": d.get("processing_status"),
                "document_status": d.get("document_status"),
                "uploaded_at": d.get("uploaded_at"),
            }
            for d in docs
        ],
        "evaluation_note": eval_note,
    }


def record_reviewer_decision(
    sb,
    *,
    case_id: str,
    decision: str,
    reason: str,
    remarks: str = "",
    reviewer,
) -> dict[str, Any]:
    """Record a reviewer recommendation against claims_cases without altering claim outcome."""
    from datetime import datetime, timezone

    normalized_decision = str(decision or "").strip().upper()
    if normalized_decision not in REVIEWER_DECISION_CHOICES:
        raise ReviewerDecisionError(
            400,
            "INVALID_DECISION",
            "Select Recommend Approval, Recommend Rejection, or Request Additional Information.",
        )

    cleaned_reason = str(reason or "").strip()
    if len(cleaned_reason) < 10:
        raise ReviewerDecisionError(
            400,
            "REASON_TOO_SHORT",
            "Provide a meaningful reason of at least 10 characters.",
        )

    cleaned_remarks = str(remarks or "").strip()

    rows = (
        sb.table("claims_cases")
        .select("*")
        .eq("case_id", str(case_id))
        .execute()
        .data
        or []
    )
    if not rows:
        raise ReviewerDecisionError(404, "CASE_NOT_FOUND", "Case not found.")
    case_row = rows[0]

    audit = dict(case_row.get("case_audit_summary") or {})
    if isinstance(audit.get("reviewer_decision"), dict) and audit["reviewer_decision"].get("decision"):
        raise ReviewerDecisionError(
            409,
            "REVIEW_DECISION_ALREADY_RECORDED",
            "A reviewer decision has already been recorded for this case.",
        )

    submitted_at = datetime.now(timezone.utc).isoformat()
    record = {
        "decision": normalized_decision,
        "decision_label": REVIEWER_DECISION_CHOICES[normalized_decision],
        "reason": cleaned_reason,
        "remarks": cleaned_remarks,
        "review_status": "RECOMMENDATION_RECORDED",
        "reviewer_id": str(getattr(reviewer, "reviewer_id", "") or ""),
        "reviewer_name": getattr(reviewer, "full_name", None) or getattr(reviewer, "official_email", None) or "Reviewer",
        "reviewer_email": getattr(reviewer, "official_email", None),
        "reviewer_role": getattr(reviewer, "role", "REVIEWER"),
        "submitted_at": submitted_at,
    }

    audit["reviewer_decision"] = record
    sb.table("claims_cases").update({
        "case_audit_summary": audit,
        "updated_at": submitted_at,
    }).eq("case_id", str(case_id)).execute()

    try:
        from uploader.repository import log_audit

        log_audit(sb, case_id=str(case_id), action=f"REVIEWER_{normalized_decision}", actor=reviewer)
    except Exception:
        pass

    return record
