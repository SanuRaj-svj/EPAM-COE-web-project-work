from __future__ import annotations

from datetime import date, datetime
import logging
from pathlib import Path
import sys
from typing import Any
import uuid

from django.db.models import Q

from policy_intelligence.models import PolicyClause, PolicyDocument
from policy_intelligence.serializers import PolicyClauseSerializer

from integration.review_checks import consistent_payload, review_revision, supersede_decision
from integration.org_utils import is_insurer_name

ROOT = Path(__file__).resolve().parents[2]
SPRINT3_TEAM2_DIR = ROOT / "sprint-3-team-2"
SPRINT3_TEAM4_DIR = ROOT / "sprint-3-team-4"

logger = logging.getLogger(__name__)

REVIEWER_STATUS_PROCESSING = "PROCESSING"
REVIEWER_STATUS_READY = "READY_FOR_REVIEW"
REVIEWER_STATUS_FAILED = "PROCESSING_FAILED"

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


_POLICY_LOOKUP_MESSAGES = {
    "POLICY_IDENTITY_MISSING": (
        "A complete policy identity (insurer, product, policy version, and "
        "applicable date) is required for this case."
    ),
    "POLICY_IDENTITY_AMBIGUOUS": (
        "Conflicting policy identity metadata was found for this case."
    ),
    "POLICY_IDENTITY_INVALID": (
        "The policy identity for this case contains invalid metadata."
    ),
    "POLICY_VERSION_NOT_FOUND": (
        "No policy version matches this case's insurer, product, policy version, "
        "and applicable date."
    ),
    "POLICY_VERSION_AMBIGUOUS": (
        "Multiple policy documents match this case's policy identity; refusing "
        "to select one arbitrarily."
    ),
    "POLICY_RETRIEVAL_FAILED": (
        "Approved policy clauses could not be retrieved for this case."
    ),
}

_INSURER_FIELD_ALIASES = (
    "insurer_name",
    "policy_insurer",
    "policy_insurer_name",
    "insurer",
)
_PRODUCT_FIELD_ALIASES = (
    "product_name",
    "policy_product",
    "policy_product_name",
    "product",
)
_VERSION_FIELD_ALIASES = (
    "policy_version",
    "policy_version_label",
    "version",
)
_APPLICABLE_DATE_FIELD_ALIASES = (
    "applicable_date",
    "policy_effective_date",
    "effective_date",
    "policy_applicable_date",
)


def _log_retrieval_failure(operation: str, exc: Exception) -> None:
    """Log a safe server-side retrieval failure without sensitive details."""
    logger.error("Reviewer %s failed (%s).", operation, type(exc).__name__)


def _parse_iso_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if len(cleaned) < 10:
        return None
    try:
        parsed = date.fromisoformat(cleaned[:10])
    except ValueError:
        return None
    if len(cleaned) > 10 and cleaned[10] not in {"T", " ", "t"}:
        return None
    return parsed


def _extract_explicit_field(
    sources: list[Any],
    aliases: tuple[str, ...],
) -> tuple[str | None, str | None]:
    found: dict[str, str] = {}
    invalid = False
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key in aliases:
            if key not in source:
                continue
            raw = source.get(key)
            if raw is None:
                continue
            if not isinstance(raw, str):
                invalid = True
                continue
            cleaned = raw.strip()
            if cleaned:
                found.setdefault(cleaned.casefold(), cleaned)
    if len(found) > 1 or invalid:
        return None, (
            "POLICY_IDENTITY_AMBIGUOUS"
            if len(found) > 1
            else "POLICY_IDENTITY_INVALID"
        )
    if not found:
        return None, None
    return next(iter(found.values())), None


def _extract_explicit_date(
    sources: list[Any],
    aliases: tuple[str, ...],
) -> tuple[date | None, str | None]:
    found: dict[date, date] = {}
    invalid = False
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key in aliases:
            if key not in source:
                continue
            raw = source.get(key)
            if raw is None or (isinstance(raw, str) and not raw.strip()):
                continue
            parsed = _parse_iso_date(raw)
            if parsed is None:
                invalid = True
                continue
            found.setdefault(parsed, parsed)
    if len(found) > 1 or invalid:
        return None, (
            "POLICY_IDENTITY_AMBIGUOUS"
            if len(found) > 1
            else "POLICY_IDENTITY_INVALID"
        )
    if not found:
        return None, None
    return next(iter(found.values())), None


def _resolve_case_policy_identity(
    case_row: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Extract an explicit, authoritative policy identity from claims-case metadata.

    The Team 2 claims-case schema has no dedicated policy product/version/date
    columns, so this deliberately reads only explicit metadata supplied by the
    case (``case_audit_summary.case_context`` and explicit policy fields) rather
    than inferring identity from a policy document or an unrelated case column.
    """
    if not isinstance(case_row, dict):
        return None, "POLICY_IDENTITY_MISSING"

    audit = (
        case_row.get("case_audit_summary")
        if isinstance(case_row.get("case_audit_summary"), dict)
        else {}
    )
    context = (
        audit.get("case_context")
        if isinstance(audit.get("case_context"), dict)
        else {}
    )
    policy_identity = (
        audit.get("policy_identity")
        if isinstance(audit.get("policy_identity"), dict)
        else {}
    )
    policy_context = (
        audit.get("policy_context")
        if isinstance(audit.get("policy_context"), dict)
        else {}
    )
    sources = [context, policy_identity, policy_context, case_row]

    insurer, error = _extract_explicit_field(sources, _INSURER_FIELD_ALIASES)
    if error:
        return None, error
    product, error = _extract_explicit_field(sources, _PRODUCT_FIELD_ALIASES)
    if error:
        return None, error
    version, error = _extract_explicit_field(sources, _VERSION_FIELD_ALIASES)
    if error:
        return None, error

    applicable_date, error = _extract_explicit_date(
        sources, _APPLICABLE_DATE_FIELD_ALIASES
    )
    if error:
        return None, error
    if applicable_date is None:
        bundle = (
            case_row.get("master_fhir_bundle_json")
            if isinstance(case_row.get("master_fhir_bundle_json"), dict)
            else {}
        )
        raw_admission_date = case_row.get("admission_date") or bundle.get(
            "admission_date"
        )
        if raw_admission_date is None or (
            isinstance(raw_admission_date, str)
            and not raw_admission_date.strip()
        ):
            return None, "POLICY_IDENTITY_MISSING"
        applicable_date = _parse_iso_date(raw_admission_date)
        if applicable_date is None:
            return None, "POLICY_IDENTITY_INVALID"

    if not insurer or not product or not version:
        return None, "POLICY_IDENTITY_MISSING"

    return {
        "insurer_name": insurer,
        "product_name": product,
        "policy_version": version,
        "applicable_date": applicable_date,
    }, None


def _unavailable_policy_meta(
    code: str,
    identity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    identity = identity or {}
    applicable_date = identity.get("applicable_date")
    return {
        "available": False,
        "status": code,
        "message": _POLICY_LOOKUP_MESSAGES.get(
            code, "Policy clauses are unavailable for this case."
        ),
        "document_id": None,
        "insurer": identity.get("insurer_name"),
        "product": identity.get("product_name"),
        "version": identity.get("policy_version"),
        "effective_from": None,
        "effective_to": None,
        "applicable_date": (
            applicable_date.isoformat()
            if isinstance(applicable_date, (date, datetime))
            else None
        ),
        "categories": [],
        "approved_clauses_count": 0,
        "pending_clauses_count": 0,
        "total_clauses_count": 0,
    }


def _policy_identity_snapshot(
    policy_meta: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not isinstance(policy_meta, dict) or not policy_meta.get("available"):
        return None
    return {
        "document_id": policy_meta.get("document_id"),
        "insurer": policy_meta.get("insurer"),
        "product": policy_meta.get("product"),
        "version": policy_meta.get("version"),
        "effective_from": policy_meta.get("effective_from"),
        "effective_to": policy_meta.get("effective_to"),
        "applicable_date": policy_meta.get("applicable_date"),
    }


def _load_team1_clauses(
    case_row: dict[str, Any] | None = None,
    *,
    include_clauses: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Load approved clauses scoped to this case's authoritative policy identity.

    Missing, invalid, ambiguous, or unmatched identities fail closed: no clauses
    are returned and no global/first-document fallback is performed.
    """
    identity, identity_error = _resolve_case_policy_identity(case_row)
    if identity_error:
        return [], _unavailable_policy_meta(identity_error)

    try:
        applicable_date = identity["applicable_date"]
        matching_documents = list(
            PolicyDocument.objects.filter(
                insurer_name__iexact=identity["insurer_name"],
                product_name__iexact=identity["product_name"],
                policy_version__iexact=identity["policy_version"],
                status=PolicyDocument.Status.COMPLETED,
            )
            .filter(
                Q(effective_from__isnull=True)
                | Q(effective_from__lte=applicable_date)
            )
            .filter(
                Q(effective_to__isnull=True)
                | Q(effective_to__gte=applicable_date)
            )
            .order_by("created_at", "id")[:2]
        )
        if not matching_documents:
            return [], _unavailable_policy_meta(
                "POLICY_VERSION_NOT_FOUND", identity
            )
        if len(matching_documents) > 1:
            return [], _unavailable_policy_meta(
                "POLICY_VERSION_AMBIGUOUS", identity
            )

        document = matching_documents[0]
        context = (case_row.get("case_audit_summary") or {}).get("case_context") or {}
        if context.get("policy_document_id") and str(document.id) != str(context["policy_document_id"]):
            return [], _unavailable_policy_meta("POLICY_VERSION_NOT_FOUND", identity)
        approved_qs = (
            PolicyClause.objects.filter(
                document=document,
                review_status="APPROVED",
            )
            .select_related("attributes", "document")
            .prefetch_related("evidence")
            .order_by("page_start", "clause_number", "id")
        )
        if include_clauses:
            clauses_list = list(approved_qs)
            serialized = PolicyClauseSerializer(clauses_list, many=True).data
            approved_count = len(serialized)
            categories = sorted({
                str(c.primary_category).strip()
                for c in clauses_list
                if getattr(c, "primary_category", None)
            })
        else:
            serialized = []
            approved_count = approved_qs.count()
            categories = sorted({
                str(cat).strip()
                for cat in PolicyClause.objects.filter(
                    document=document,
                    review_status="APPROVED",
                ).values_list("primary_category", flat=True)
                if cat
            })
        total_clauses = PolicyClause.objects.filter(document=document).count()
        pending_clauses = PolicyClause.objects.filter(
            document=document,
            review_status__in=["PENDING", "NEEDS_REVIEW"],
        ).count()
        policy_meta = {
            "available": True,
            "status": "RESOLVED",
            "message": None,
            "document_id": str(document.id),
            "insurer": document.insurer_name,
            "product": document.product_name,
            "version": document.policy_version,
            "effective_from": (
                document.effective_from.isoformat()
                if document.effective_from
                else None
            ),
            "effective_to": (
                document.effective_to.isoformat()
                if document.effective_to
                else None
            ),
            "applicable_date": applicable_date.isoformat(),
            "categories": categories,
            "approved_clauses_count": approved_count,
            "pending_clauses_count": pending_clauses,
            "total_clauses_count": total_clauses,
        }
        return serialized, policy_meta
    except Exception as exc:
        _log_retrieval_failure("policy clause retrieval", exc)
        return [], _unavailable_policy_meta("POLICY_RETRIEVAL_FAILED", identity)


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
    except Exception as exc:
        _log_retrieval_failure("processing job retrieval", exc)
        raise RuntimeError("Cannot verify processing status. Retry shortly.") from exc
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
    # Jobs arrive newest first. A retry supersedes earlier failures even while
    # the current worker itself is excluded from the active-job check.
    for j in jobs:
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
        for d in docs
    )

    pipeline_done = (not has_active_job) and (not is_failed) and pipeline_stage == "COMPLETED" and docs_ready

    failure_reason = None
    if is_failed:
        if latest_failed_job is not None:
            failure_reason = (f"Processing failed ({latest_failed_job.job_type}). "
                              f"Ask the coordinator to retry job {latest_failed_job.job_id}.")
        else:
            failure_reason = "Processing failed. Ask the coordinator to check the document and retry."

    pending_reason = None
    if not pipeline_done and not is_failed:
        if pipeline_stage == "RFI_RESCAN_REQUIRED" or any(
            str(d.get("processing_status") or "").upper() == "RFI_BLURRY_SCAN"
            for d in docs
        ):
            pending_reason = "Waiting for coordinator page replacement / clearer scan before downstream matching."
        elif pipeline_stage == "PENDING_HUMAN_REVIEW":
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
    extracted = {str(item["doc_id"]): item.get("extraction") for item in bundle.get("documents", [])
                 if isinstance(item.get("extraction"), dict)}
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
                "extraction": extracted.get(str(d.get("doc_id")), {}),
                "visual_document": extracted.get(str(d.get("doc_id")), {}).get("visual_document") is True,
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
    from integration.review_checks import blocked_result, input_problem, score_blockers
    _ensure_sprint3_paths()
    from policy_matching.adapters import document_key, normalize_case
    problem = input_problem(case_row, docs, document_key)
    if problem:
        return None, None, problem
    raw_case = _build_team2_raw_case(case_row, docs)
    if raw_case is None:
        return None, None, "Clinical findings extraction has not completed for this case yet."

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

    try:
        patient = normalize_case(raw_case)
        # The export needs only the inventory, not a copy of per-document clinical records.
        for doc in raw_case["documents"]:
            doc.pop("extraction", None)
        raw_result = match_case(patient, approved_clauses, masked_index or None, sprint2_pkg)
        team2_output = export_clinical_facts(raw_case, raw_result)
    except (TypeError, ValueError, AttributeError, KeyError):
        return None, None, "Invalid clinical data or policy format. Check matching inputs."
    flags = score_blockers(team2_output)
    if flags:
        return blocked_result(team2_output, flags)
    team4_output = calculate_admissibility_confidence(team2_output)
    package = team2_output["policy_verification"].get("package") or {}
    if package.get("status") != "MATCHED" or package.get("completeness") not in {"COMPLETE", "KNOWN_REQUIREMENTS_MET"}:
        team4_output["flags"].append("PACKAGE_REVIEW_REQUIRED")
    if raw_result["overall_status"] == "CONFLICT_FOUND":
        team4_output["flags"].append("CONFLICT_FOUND")
    for item in raw_result.get("missing_evidence") or []:
        status = item.get("requirement_status")
        if status and "PACKAGE_" + status not in team4_output["flags"]:
            team4_output["flags"].append("PACKAGE_" + status)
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

    if not policy_meta.get("available", True):
        return None, None, policy_meta.get("message") or "Policy unavailable."
    revision = review_revision(case_row, docs, team1_clauses, _policy_identity_snapshot(policy_meta))
    if audit.get("sprint3_revision") != revision or not stored_team2 or not stored_team4:
        return None, None, "Evaluation missing or out of date. Re-check completeness."
    return stored_team2, stored_team4, None


def _published(sb, row, docs, clauses, meta):
    matching, confidence, note = _resolve_team2_and_team4(row, docs, clauses, meta)
    if note:
        return None, None, note
    revision = row["case_audit_summary"]["sprint3_revision"]
    try:
        snapshots = sb.table("policy_match_results").select(
            "case_id, case_number, match_payload").eq("case_id", str(row["case_id"])).execute().data or []
    except Exception as exc:
        _log_retrieval_failure("evidence snapshot", exc)
        return None, None, "Evidence storage unavailable. Retry the review."
    if len(snapshots) != 1 or not consistent_payload(row, snapshots[0], revision):
        return None, None, "Evidence snapshot missing or stale. Re-check completeness."
    # A text score does not guarantee the reviewer can inspect the cited source.
    from integration.evidence_service import has_inspectable_sources
    if not has_inspectable_sources(snapshots[0]["match_payload"]):
        confidence = {**confidence, "flags": [*(confidence.get("flags") or []), "SOURCE_PREVIEW_UNAVAILABLE"]}
    if confidence.get("admissibility_confidence_score") is None:
        note = "Review blocked: " + ", ".join(confidence.get("flags") or ["insufficient evidence"])
    return matching, confidence, note


def _conditional_write(sb, row, values):
    from datetime import timezone
    request = sb.table("claims_cases").update({
        **values, "updated_at": datetime.now(timezone.utc).isoformat()
    }).eq("case_id", str(row["case_id"])).eq("pipeline_stage", "COMPLETED")
    if row.get("updated_at"):
        request = request.eq("updated_at", row["updated_at"])
    else:
        request = request.is_("updated_at", "null")
    return bool(request.execute().data)


REVIEW_CASE_COLUMNS = "case_id,case_number,package_code,primary_diagnosis,requested_procedure,missing_mandatory_docs,admissibility_score,case_status,patient_pseudo_id,patient_gender,hospital_reg_no,doctor_reg_no,admission_date,discharge_date,claimed_amount,fraud_risk_score,fraud_flags,created_at,updated_at,pipeline_stage,total_documents,case_audit_summary,is_master_pii_purged,master_fhir_bundle_json,uploaded_by_reviewer_id,policy_document_id,policy_start_date,preauthorization_number,pre_existing_conditions"


def evaluate_and_persist_reviewer_results(
    sb,
    case_id: str,
    *,
    current_job_id: str | None = None,
) -> bool:
    """Persist Team 1/2/4 evaluation on claims_cases once case processing finishes."""
    case_rows = (
        sb.table("claims_cases")
        .select(REVIEW_CASE_COLUMNS)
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
        .select("doc_id, case_id, file_name, document_type, processing_status, redacted_ocr_json")
        .eq("case_id", str(case_id))
        .execute()
        .data
        or []
    )
    jobs = _load_jobs_by_case([str(case_id)]).get(str(case_id), [])
    health = _evaluate_health(case_row, docs, jobs, exclude_job_id=current_job_id)
    if not health["pipeline_done"]:
        return False

    team1_clauses, policy_meta = _load_team1_clauses(case_row)
    if not policy_meta.get("available", True):
        return False

    team2_output, team4_output, problem = _evaluate_with_team2_and_team4(case_row, docs, team1_clauses)
    if not team2_output or not team4_output:
        raise ValueError(problem or "Invalid review inputs.")
    audit = dict(case_row.get("case_audit_summary") or {})
    revision = review_revision(case_row, docs, team1_clauses, _policy_identity_snapshot(policy_meta))
    if audit.get("sprint3_revision") != revision:
        supersede_decision(audit)
    audit["sprint3_revision"] = revision
    audit["sprint3_team2"] = team2_output
    audit["sprint3_team4"] = team4_output
    policy_identity_snapshot = _policy_identity_snapshot(policy_meta)
    if policy_identity_snapshot is not None:
        audit["sprint3_policy_identity"] = policy_identity_snapshot

    from integration.evidence_service import upsert_policy_match_result

    snapshot = upsert_policy_match_result(
        sb,
        evaluation_id=revision,
        case_row=case_row,
        docs=docs,
        team2_output=team2_output,
        team4_output=team4_output,
        policy_meta=policy_meta,
    )
    if not consistent_payload({**case_row, "case_audit_summary": audit}, snapshot, revision):
        raise RuntimeError("Evidence storage did not confirm the current evaluation.")
    if not _conditional_write(sb, case_row, {
        "case_audit_summary": audit,
        "admissibility_score": team4_output["admissibility_confidence_score"],
    }):
        raise RuntimeError("Case changed during publication. Re-check completeness.")
    return True


def list_reviewer_cases(sb, *, limit: int = 100) -> list[dict[str, Any]]:
    cases_query = (
        sb.table("claims_cases")
        .select(
            "case_id, case_number, patient_pseudo_id, hospital_reg_no, "
            "package_code, primary_diagnosis, requested_procedure, admission_date, "
            "admissibility_score, case_status, pipeline_stage, "
            "discharge_date, total_documents, created_at, updated_at, case_audit_summary"
        )
        .order("created_at", desc=True)
    )
    if hasattr(cases_query, "limit"):
        cases_query = cases_query.limit(limit)
    raw_cases = cases_query.execute().data or []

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

    case_ids = [str(c["case_id"]) for c in cases]
    docs_by_case: dict[str, list[dict[str, Any]]] = {}
    if case_ids:
        try:
            doc_query = sb.table("claim_documents").select(
                "doc_id, case_id, file_name, processing_status"
            )
            if hasattr(doc_query, "in_"):
                doc_query = doc_query.in_("case_id", case_ids)
            doc_rows = doc_query.execute().data or []
            for doc in doc_rows:
                cid = str(doc.get("case_id") or "")
                if cid:
                    docs_by_case.setdefault(cid, []).append(doc)
        except Exception as exc:
            _log_retrieval_failure("case document retrieval", exc)
            docs_by_case = {}

    rfis_by_case: dict[str, dict[str, Any]] = {}
    if case_ids:
        try:
            rfi_query = sb.table("rfi_records").select(
                "case_id, rfi_status, matched_package_code, missing_documents"
            )
            if hasattr(rfi_query, "in_"):
                rfi_query = rfi_query.in_("case_id", case_ids)
            rfi_rows = rfi_query.execute().data or []
            for row in rfi_rows:
                cid = str(row.get("case_id") or "")
                if cid:
                    rfis_by_case[cid] = row
        except Exception as exc:
            _log_retrieval_failure("RFI retrieval", exc)

    jobs_by_case = _load_jobs_by_case(case_ids)
    policy_meta_cache: dict[tuple[Any, ...], tuple[list[dict[str, Any]], dict[str, Any]]] = {}

    items: list[dict[str, Any]] = []
    for c in cases:
        cid = str(c.get("case_id") or "")
        case_docs = docs_by_case.get(cid, [])
        case_jobs = jobs_by_case.get(cid, [])
        audit = c.get("case_audit_summary") if isinstance(c.get("case_audit_summary"), dict) else {}
        team2_sprint2 = audit.get("sprint2_team2") if isinstance(audit.get("sprint2_team2"), dict) else {}
        rfi = rfis_by_case.get(cid, {})

        # Preserve fallback to master_fhir_bundle_json.admission_date only when
        # policy identity metadata actually exists on the case (avoid extra DB reads
        # for cases missing insurer/product/version).
        identity, identity_error = _resolve_case_policy_identity(c)
        if identity_error == "POLICY_IDENTITY_MISSING" and not c.get("admission_date"):
            ctx_sources = [
                audit.get("case_context") if isinstance(audit.get("case_context"), dict) else {},
                audit.get("policy_identity") if isinstance(audit.get("policy_identity"), dict) else {},
                audit.get("policy_context") if isinstance(audit.get("policy_context"), dict) else {},
                c,
            ]
            ins, _ = _extract_explicit_field(ctx_sources, _INSURER_FIELD_ALIASES)
            prod, _ = _extract_explicit_field(ctx_sources, _PRODUCT_FIELD_ALIASES)
            ver, _ = _extract_explicit_field(ctx_sources, _VERSION_FIELD_ALIASES)
            if ins and prod and ver:
                try:
                    fhir_rows = (
                        sb.table("claims_cases")
                        .select("master_fhir_bundle_json")
                        .eq("case_id", cid)
                        .execute()
                        .data
                        or []
                    )
                    if fhir_rows and fhir_rows[0].get("master_fhir_bundle_json"):
                        c = {**c, "master_fhir_bundle_json": fhir_rows[0]["master_fhir_bundle_json"]}
                        identity, identity_error = _resolve_case_policy_identity(c)
                except Exception as exc:
                    _log_retrieval_failure("case FHIR fallback retrieval", exc)

        health = _evaluate_health(c, case_docs, case_jobs)
        needs_revision = bool(health["pipeline_done"] and audit.get("sprint3_revision"))
        if identity and not identity_error:
            context = audit.get("case_context")
            pinned = context.get("policy_document_id") if isinstance(context, dict) else None
            cache_key = (
                str(pinned or ""), needs_revision,
                str(identity["insurer_name"]).lower(),
                str(identity["product_name"]).lower(),
                str(identity["policy_version"]).lower(),
                identity["applicable_date"],
            )
            if cache_key not in policy_meta_cache:
                policy_meta_cache[cache_key] = _load_team1_clauses(c, include_clauses=needs_revision)
            team1_clauses, policy_meta = policy_meta_cache[cache_key]
        else:
            team1_clauses, policy_meta = _load_team1_clauses(c, include_clauses=False)

        team2_out = None
        team4_out = None
        note = health["failure_reason"] or health["pending_reason"]
        if health["pipeline_done"]:
            # Validate published cases against the same inputs as the detail
            # endpoint. Never recompute a live score independently of its evidence.
            if needs_revision and policy_meta.get("available"):
                if "master_fhir_bundle_json" not in c:
                    fhir_rows = (
                        sb.table("claims_cases")
                        .select("master_fhir_bundle_json")
                        .eq("case_id", cid)
                        .execute()
                        .data
                        or []
                    )
                    if len(fhir_rows) == 1:
                        c = {**c, "master_fhir_bundle_json": fhir_rows[0].get("master_fhir_bundle_json")}
                case_docs = (
                    sb.table("claim_documents")
                    .select("doc_id, case_id, file_name, document_type, processing_status, redacted_ocr_json")
                    .eq("case_id", cid)
                    .execute()
                    .data
                    or []
                )
            team2_out, team4_out, note = _published(sb, c, case_docs, team1_clauses, policy_meta)

        has_ready_results = health["pipeline_done"] and _has_team1_2_4_results(
            team2_output=team2_out,
            team4_output=team4_out,
            policy_meta=policy_meta,
        )

        if health["is_failed"]:
            reviewer_status = REVIEWER_STATUS_FAILED
        elif has_ready_results:
            reviewer_status = REVIEWER_STATUS_READY
        elif health["pipeline_done"]:
            reviewer_status = "REVIEW_BLOCKED"
        else:
            reviewer_status = REVIEWER_STATUS_PROCESSING

        pv = (team2_out or {}).get("policy_verification") or {}
        score = team4_out.get("admissibility_confidence_score") if has_ready_results and team4_out else None
        identity = _resolve_insurer_and_hospital(c, policy_meta=policy_meta)

        items.append({
            "evaluation_note": note,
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
        .select(REVIEW_CASE_COLUMNS)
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
            "redacted_ocr_json, extracted_clinical_facts, uploaded_at, audit_summary, rfi_reason"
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

    team1_clauses, policy_meta = _load_team1_clauses(case_row)
    jobs = _load_jobs_by_case([str(case_id)]).get(str(case_id), [])
    from uploader.services import compute_document_status
    from uploader import repository as uploader_repo
    review_tasks = uploader_repo.list_review_tasks(sb, case_id=str(case_id))
    active_jobs = [j.to_dict() for j in jobs]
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
        team2_output, team4_output, eval_note = _published(
            sb, case_row,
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
            reviewer_status = "REVIEW_BLOCKED"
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
        for d in (bundle["diagnoses"] if isinstance(bundle.get("diagnoses"), list) else [])
        if isinstance(d, dict) and d.get("name")
    ]
    procedures_list = [
        p.get("name")
        for p in (bundle["procedures"] if isinstance(bundle.get("procedures"), list) else [])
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
        "evaluation_id": audit.get("sprint3_revision") if team2_output else None,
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
        "reviewer_decision": reviewer_decision if team2_output else None,
        "documents": [
            {
                "doc_id": str(d.get("doc_id") or ""),
                "file_name": d.get("file_name"),
                "document_kind": (d.get("audit_summary") or {}).get("document_kind")
                if isinstance(d.get("audit_summary"), dict)
                else None,
                "processing_status": d.get("processing_status"),
                "document_status": compute_document_status(sb, d, doc_tasks=[t for t in review_tasks if str(t.get("doc_id")) == str(d.get("doc_id"))], active_jobs=active_jobs),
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
    evaluation_id: str = "",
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
        .select("case_id, case_audit_summary")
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

    detail = get_reviewer_case_detail(sb, case_id)
    if (not detail or not evaluation_id or evaluation_id != detail["evaluation_id"]
            or evaluation_id != audit.get("sprint3_revision")
            or detail["case"]["case_status"] != REVIEWER_STATUS_READY):
        raise ReviewerDecisionError(409, "REVIEW_NOT_CURRENT", "Refresh and wait for a current evaluation.")
    pv = detail["team2_matching"]["policy_verification"]
    if normalized_decision == "RECOMMEND_APPROVAL" and (
            pv["overall_status"] != "SUPPORTS_COVERAGE" or pv.get("missing_evidence")
            or pv.get("mismatches") or detail["team4_confidence"].get("flags")):
        raise ReviewerDecisionError(409, "UNRESOLVED_EVIDENCE", "Resolve conflicts and missing evidence before approval.")

    submitted_at = datetime.now(timezone.utc).isoformat()
    record = {
        "evaluation_id": evaluation_id,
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
    if not _conditional_write(sb, case_row, {"case_audit_summary": audit}):
        raise ReviewerDecisionError(409, "REVIEW_CHANGED", "The case changed. Refresh before submitting.")

    try:
        from uploader.repository import log_audit

        log_audit(sb, case_id=str(case_id), action=f"REVIEWER_{normalized_decision}", actor=reviewer)
    except Exception:
        pass

    return record


class MaskedPreviewError(ValueError):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _validate_masked_storage_key(key: Any) -> str:
    if not isinstance(key, str) or not key.strip():
        raise MaskedPreviewError(404, "MASKED_IMAGE_UNAVAILABLE", "Masked page image is not available.")
    cleaned = key.strip()
    if (
        cleaned.startswith("/")
        or ".." in cleaned
        or "\\" in cleaned
        or not cleaned.startswith("masked/")
    ):
        raise MaskedPreviewError(
            403,
            "UNMASKED_DOCUMENT_FORBIDDEN",
            "Only server-verified masked page images may be accessed.",
        )
    return cleaned


RELEASED_MASKED_IMAGE_STATUS = "MASKED"
MASKED_PREVIEW_BUCKET = "processed-previews"


def _coerce_positive_page_dimension(value: Any) -> int | None:
    """Return a page dimension only when it is a present, positive integer.

    Anything else (missing, zero, negative, bool, NaN/inf, non-numeric) is treated as
    unusable geometry so the caller can fail closed.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float):
        return int(value) if value.is_integer() and value > 0 else None
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned.isdigit():
            parsed = int(cleaned)
            return parsed if parsed > 0 else None
    return None


def _is_page_released_for_review(page_entry: dict[str, Any], redacted: dict[str, Any]) -> bool:
    """Fail-closed release gate documented in squad2_pii/README.md ("Which masked pages may be displayed").

    A masked page may be served only when every condition holds:
      1. image_status is exactly MASKED (case-insensitive);
      2. the page does not need human review, or the document is human-review approved;
      3. image_width_px and image_height_px are present positive integers.
    The masked/ storage-key validation is applied by the caller.
    """
    image_status = page_entry.get("image_status")
    if not isinstance(image_status, str) or image_status.strip().upper() != RELEASED_MASKED_IMAGE_STATUS:
        return False

    page_needs_human_review = page_entry.get("needs_human_review")
    if page_needs_human_review is not False and redacted.get("human_review_approved") is not True:
        return False

    width = _coerce_positive_page_dimension(page_entry.get("image_width_px"))
    height = _coerce_positive_page_dimension(page_entry.get("image_height_px"))
    return width is not None and height is not None


def _page_entry_number(page_entry: Any) -> int | None:
    """Resolve a page number from production PII Shield ``page`` or legacy ``page_number``."""
    if not isinstance(page_entry, dict):
        return None
    if page_entry.get("page") is not None:
        return _coerce_positive_page_dimension(page_entry.get("page"))
    return _coerce_positive_page_dimension(page_entry.get("page_number"))


def get_reviewer_masked_page_image(
    sb,
    *,
    case_id: str,
    doc_id: str,
    page_number: int,
) -> bytes:
    """Fetch a server-verified masked page PNG from the private processed-previews bucket."""
    if int(page_number) < 1:
        raise MaskedPreviewError(400, "INVALID_PAGE_NUMBER", "Page number must be 1 or greater.")

    try:
        case_rows = (
            sb.table("claims_cases")
            .select("case_id")
            .eq("case_id", str(case_id))
            .execute()
            .data
            or []
        )
    except Exception as exc:
        raise MaskedPreviewError(503, "PREVIEW_STORAGE_UNAVAILABLE", "Unable to verify case access.") from exc

    if not case_rows:
        raise MaskedPreviewError(404, "CASE_NOT_FOUND", "Case not found.")

    try:
        doc_rows = (
            sb.table("claim_documents")
            .select("doc_id, case_id, redacted_ocr_json")
            .eq("doc_id", str(doc_id))
            .eq("case_id", str(case_id))
            .execute()
            .data
            or []
        )
    except Exception as exc:
        raise MaskedPreviewError(503, "PREVIEW_STORAGE_UNAVAILABLE", "Unable to load document metadata.") from exc

    if not doc_rows:
        raise MaskedPreviewError(404, "DOCUMENT_NOT_FOUND", "Document not found for this case.")

    redacted = doc_rows[0].get("redacted_ocr_json")
    if not isinstance(redacted, dict):
        raise MaskedPreviewError(404, "MASKED_IMAGE_UNAVAILABLE", "Masked document data is not available.")

    pages = redacted.get("pages") or []
    candidates = [pg for pg in pages if _page_entry_number(pg) == int(page_number)]
    if len(candidates) > 1:
        raise MaskedPreviewError(409, "AMBIGUOUS_PAGE", "Reprocess duplicate page numbers.")
    page_entry = candidates[0] if candidates else None
    if page_entry is None:
        raise MaskedPreviewError(404, "PAGE_NOT_FOUND", "Requested page was not found.")

    # Condition 4: the storage key must already be a masked/ key. Validate before any other
    # release check so no preprocessed/ or raw-medical-docs/ path is ever considered.
    storage_key = _validate_masked_storage_key(page_entry.get("masked_image_path"))

    # Conditions 1-3: exact MASKED status, human-review clearance, and verified geometry.
    # Every NOT_RELEASED_* status (residual PII, invalid geometry, size mismatch, coordinate
    # mismatch, ...) as well as NO_IMAGE/HELD/NOT_REQUESTED fails here.
    if not _is_page_released_for_review(page_entry, redacted):
        raise MaskedPreviewError(
            403,
            "MASKED_IMAGE_NOT_RELEASED",
            "Masked page image is not released for review.",
        )

    try:
        data = sb.storage.from_(MASKED_PREVIEW_BUCKET).download(storage_key)
    except Exception as exc:
        raise MaskedPreviewError(
            503,
            "PREVIEW_STORAGE_UNAVAILABLE",
            "Masked page image could not be retrieved from storage.",
        ) from exc

    if not data:
        raise MaskedPreviewError(404, "MASKED_IMAGE_UNAVAILABLE", "Masked page image is missing from storage.")

    return bytes(data)
