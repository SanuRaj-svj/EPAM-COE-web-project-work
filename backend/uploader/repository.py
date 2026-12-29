from __future__ import annotations

from datetime import datetime, timezone
import logging
import uuid
from typing import Any

from orchestrator.human_review import MIN_ALNUM_CHARS

logger = logging.getLogger("uploader.repository")

MINIMAL_TABLES = {
    "document_review_tasks",
    "rfi_missing_doc_responses",
    "uploader_audit_logs",
}

CASE_SUMMARY_COLUMNS = (
    "case_id, case_number, patient_pseudo_id, hospital_reg_no, "
    "uploaded_by_reviewer_id, pipeline_stage, total_documents, "
    "created_at, updated_at, case_audit_summary"
)

DOC_STATUS_COLUMNS = (
    "doc_id, case_id, file_name, document_type, "
    "processing_status"
)

RFI_STATUS_COLUMNS = "rfi_id, case_id, rfi_status, updated_at, created_at"

RFI_LIST_COLUMNS = (
    "rfi_id, case_id, matched_package_code, match_status, "
    "rfi_status, rfi_message, missing_documents, created_at, updated_at"
)

REVIEW_TASK_COLUMNS = (
    "task_id, case_id, doc_id, page_number, task_type, task_status, "
    "block_id, original_text, corrected_text, confidence, is_critical, "
    "bounding_box, rescan_reason, file_reference, created_by, resolved_by, "
    "resolved_at, created_at"
)

RFI_MISSING_DOC_COLUMNS = (
    "item_id, rfi_id, case_id, requirement_id, document_name, "
    "requirement_type, reason, fulfilment_status, uploaded_doc_id, "
    "uploaded_by, created_at, updated_at"
)

AUDIT_LOG_COLUMNS = "audit_id, actor_id, case_id, doc_id, action, created_at"

TABLE_DEFAULT_COLUMNS = {
    "document_review_tasks": REVIEW_TASK_COLUMNS,
    "rfi_missing_doc_responses": RFI_MISSING_DOC_COLUMNS,
    "uploader_audit_logs": AUDIT_LOG_COLUMNS,
}


class CanonicalPersistenceError(RuntimeError):
    """Raised when the canonical Supabase schema/table or connection is unavailable.
    Never silently falls back to Django ORM or another store.
    """


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _rows(query) -> list[dict[str, Any]]:
    resp = query.execute()
    return resp.data or []


def _is_missing_schema_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        needle in msg
        for needle in (
            "pgrst205",
            "pgrst204",
            "could not find the table",
            "could not find the",
            "column",
            "does not exist",
            "relation",
        )
    )


def _raise_canonical_error(operation: str, table_name: str, exc: Exception) -> None:
    if isinstance(exc, CanonicalPersistenceError):
        raise exc
    if _is_missing_schema_error(exc):
        raise CanonicalPersistenceError(
            f"Canonical Supabase table/column for '{table_name}' is unavailable during {operation}. "
            "Apply supabase/migrations/20261216000001_uploader_workflow.sql."
        ) from exc
    raise CanonicalPersistenceError(
        f"Supabase persistence failed during {operation} on '{table_name}': {type(exc).__name__}"
    ) from exc


def _table_insert(sb, table_name: str, payload: dict[str, Any], *, id_field: str = "id") -> dict[str, Any]:
    record = dict(payload)
    if id_field not in record:
        record[id_field] = str(uuid.uuid4())
    try:
        rows = _rows(sb.table(table_name).insert(record))
        return rows[0] if rows else record
    except Exception as exc:
        logger.error("Canonical Supabase insert failed on %s: %s", table_name, type(exc).__name__)
        _raise_canonical_error("insert", table_name, exc)


def _table_select(
    sb,
    table_name: str,
    filters: dict[str, Any] | None = None,
    order_col: str | None = None,
    desc: bool = True,
) -> list[dict[str, Any]]:
    filters = {k: v for k, v in (filters or {}).items() if v is not None}
    columns = TABLE_DEFAULT_COLUMNS.get(table_name, "*")
    try:
        q = sb.table(table_name).select(columns)
        for k, v in filters.items():
            q = q.eq(k, v)
        if order_col and hasattr(q, "order"):
            q = q.order(order_col, desc=desc)
        return _rows(q)
    except Exception as exc:
        logger.error("Canonical Supabase select failed on %s: %s", table_name, type(exc).__name__)
        _raise_canonical_error("select", table_name, exc)


def _table_update(sb, table_name: str, match_filters: dict[str, Any], fields: dict[str, Any]) -> list[dict[str, Any]]:
    try:
        q = sb.table(table_name).update(fields)
        for k, v in match_filters.items():
            q = q.eq(k, v)
        return _rows(q)
    except Exception as exc:
        logger.error("Canonical Supabase update failed on %s: %s", table_name, type(exc).__name__)
        _raise_canonical_error("update", table_name, exc)


def _table_insert_many(sb, table_name: str, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not records:
        return []
    try:
        return _rows(sb.table(table_name).insert(records)) or records
    except Exception as exc:
        logger.error("Canonical Supabase insert failed on %s: %s", table_name, type(exc).__name__)
        _raise_canonical_error("insert", table_name, exc)


def _table_update_in(sb, table_name: str, id_field: str, ids: list[str], fields: dict[str, Any]) -> list[dict[str, Any]]:
    if not ids:
        return []
    try:
        return _rows(sb.table(table_name).update(fields).in_(id_field, ids))
    except Exception as exc:
        logger.error("Canonical Supabase update failed on %s: %s", table_name, type(exc).__name__)
        _raise_canonical_error("update", table_name, exc)


def delete_storage_objects(sb, bucket: str, paths: list[str | None]) -> None:
    """Best-effort cleanup of temporary files in private storage."""
    clean = [p for p in dict.fromkeys(paths) if isinstance(p, str) and p.strip()]
    if not clean:
        return
    try:
        storage_bucket = sb.storage.from_(bucket)
        if hasattr(storage_bucket, "remove"):
            storage_bucket.remove(clean)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Existing canonical tables: claims_cases, claim_documents, rfi_records
# ---------------------------------------------------------------------------

CASE_DETAIL_COLUMNS = (
    "case_id,case_number,package_code,primary_diagnosis,requested_procedure,missing_mandatory_docs,"
    "admissibility_score,case_status,patient_pseudo_id,patient_gender,hospital_reg_no,doctor_reg_no,"
    "admission_date,discharge_date,claimed_amount,fraud_risk_score,fraud_flags,created_at,updated_at,"
    "pipeline_stage,total_documents,case_audit_summary,is_master_pii_purged,uploaded_by_reviewer_id,"
    "policy_document_id,policy_start_date,preauthorization_number,pre_existing_conditions"
)
DOC_DETAIL_COLUMNS = (
    "doc_id,case_id,file_name,document_type,raw_storage_path,preview_storage_paths,processing_status,"
    "avg_ocr_confidence,low_conf_line_count,is_confidence_acceptable,rfi_reason,raw_ocr_json,"
    "redacted_ocr_json,is_raw_pii_purged,uploaded_at,ocr_completed_at,pii_completed_at,"
    "fhir_completed_at,source_size_bytes,audit_summary,uploaded_by_reviewer_id,active_processed_storage_path"
)


def get_case(sb, *, case_id: str | None = None, case_number: str | None = None) -> dict[str, Any] | None:
    if case_id:
        rows = _rows(sb.table("claims_cases").select(CASE_DETAIL_COLUMNS).eq("case_id", str(case_id)))
        return rows[0] if rows else None
    if case_number:
        rows = _rows(sb.table("claims_cases").select(CASE_DETAIL_COLUMNS).eq("case_number", str(case_number).strip()))
        return rows[0] if rows else None
    return None


def safe_update_case(sb, case_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
    payload = {**fields, "updated_at": now_iso()}
    rows = _rows(sb.table("claims_cases").update(payload).eq("case_id", str(case_id)))
    return rows[0] if rows else get_case(sb, case_id=case_id)


def safe_update_document(sb, doc_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
    payload = dict(fields)
    try:
        rows = _rows(sb.table("claim_documents").update(payload).eq("doc_id", str(doc_id)))
        return rows[0] if rows else get_document(sb, doc_id)
    except Exception as exc:
        logger.error("Canonical Supabase update failed on claim_documents: %s", type(exc).__name__)
        _raise_canonical_error("update", "claim_documents", exc)


def _owner_organization(sb, owner_id: str | None, cache: dict[str, str]) -> str:
    if not owner_id:
        return ""
    key = str(owner_id)
    if key in cache:
        return cache[key]
    try:
        rows = _rows(sb.table("reviewers").select("reviewer_id, organization_name").eq("reviewer_id", key))
        org = str(rows[0].get("organization_name") or "") if rows else ""
    except Exception:
        org = ""
    cache[key] = org
    return org


def user_can_access_case(case_row: dict[str, Any], user, sb=None, _org_cache: dict[str, str] | None = None) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    role = getattr(user, "role", "")
    if role == "ADMIN":
        return True
    if role != "UPLOADER":
        return False

    uid = str(getattr(user, "reviewer_id", "") or "")
    if not uid:
        return False
    owner = str(case_row.get("uploaded_by_reviewer_id") or "")
    if owner == uid:
        return True

    user_org = str(getattr(user, "organization_name", "") or "").strip().lower()
    if user_org:
        audit = case_row.get("case_audit_summary")
        ctx = audit.get("case_context") if isinstance(audit, dict) and isinstance(audit.get("case_context"), dict) else {}
        case_org_candidates = {
            str(ctx.get("coordinator_organization") or "").strip().lower(),
            str(ctx.get("hospital_name") or "").strip().lower(),
            str(ctx.get("insurer_name") or "").strip().lower(),
            str(case_row.get("hospital_reg_no") or "").strip().lower(),
        }
        case_org_candidates.discard("")
        if owner and sb is not None:
            owner_org = _owner_organization(sb, owner, _org_cache if _org_cache is not None else {}).strip().lower()
            if owner_org and owner_org == user_org:
                return True
        if not owner and user_org in case_org_candidates:
            return True
    return False


def _batch_owner_organizations(sb, owner_ids: set[str]) -> dict[str, str]:
    clean = [oid for oid in owner_ids if oid]
    if not clean:
        return {}
    try:
        rows = _rows(
            sb.table("reviewers")
            .select("reviewer_id, organization_name")
            .in_("reviewer_id", clean)
        )
        return {
            str(r.get("reviewer_id") or ""): str(r.get("organization_name") or "")
            for r in rows
            if r.get("reviewer_id")
        }
    except Exception:
        return {}


def list_cases_for_user(
    sb,
    user,
    *,
    columns: str = "*",
) -> list[dict[str, Any]]:
    rows = _rows(sb.table("claims_cases").select(columns))
    owner_ids = {
        str(r.get("uploaded_by_reviewer_id") or "")
        for r in rows
        if r.get("uploaded_by_reviewer_id")
    }
    org_cache = (
        _batch_owner_organizations(sb, owner_ids)
        if getattr(user, "role", "") == "UPLOADER"
        and str(getattr(user, "organization_name", "") or "").strip()
        else {}
    )
    filtered = [r for r in rows if user_can_access_case(r, user, sb=sb, _org_cache=org_cache)]
    filtered.sort(key=lambda r: str(r.get("updated_at") or r.get("created_at") or ""), reverse=True)
    return filtered


def list_case_documents(sb, case_id: str, *, columns: str = "*") -> list[dict[str, Any]]:
    rows = _rows(sb.table("claim_documents").select(columns).eq("case_id", str(case_id)))
    rows.sort(key=lambda r: str(r.get("file_name") or ""))
    return rows


def list_documents_for_cases(
    sb,
    case_ids: list[str],
    *,
    columns: str = DOC_STATUS_COLUMNS,
) -> dict[str, list[dict[str, Any]]]:
    clean = [str(cid) for cid in dict.fromkeys(case_ids) if cid]
    if not clean:
        return {}
    rows = _rows(sb.table("claim_documents").select(columns).in_("case_id", clean))
    grouped: dict[str, list[dict[str, Any]]] = {cid: [] for cid in clean}
    for r in rows:
        cid = str(r.get("case_id") or "")
        if cid in grouped:
            grouped[cid].append(r)
    for docs in grouped.values():
        docs.sort(key=lambda r: str(r.get("file_name") or ""))
    return grouped


def get_document(sb, doc_id: str) -> dict[str, Any] | None:
    rows = _rows(sb.table("claim_documents").select(DOC_DETAIL_COLUMNS).eq("doc_id", str(doc_id)))
    return rows[0] if rows else None


def list_rfi_records(sb, *, case_id: str | None = None, columns: str = "*") -> list[dict[str, Any]]:
    q = sb.table("rfi_records").select(columns)
    if case_id:
        q = q.eq("case_id", str(case_id))
    rows = _rows(q)
    rows.sort(key=lambda r: str(r.get("updated_at") or r.get("created_at") or ""), reverse=True)
    return rows


def list_rfi_records_for_cases(
    sb,
    case_ids: list[str],
    *,
    columns: str = RFI_STATUS_COLUMNS,
) -> dict[str, list[dict[str, Any]]]:
    clean = [str(cid) for cid in dict.fromkeys(case_ids) if cid]
    if not clean:
        return {}
    rows = _rows(sb.table("rfi_records").select(columns).in_("case_id", clean))
    grouped: dict[str, list[dict[str, Any]]] = {cid: [] for cid in clean}
    for r in rows:
        cid = str(r.get("case_id") or "")
        if cid in grouped:
            grouped[cid].append(r)
    for rfis in grouped.values():
        rfis.sort(key=lambda r: str(r.get("updated_at") or r.get("created_at") or ""), reverse=True)
    return grouped


# ---------------------------------------------------------------------------
# Minimal table 1: document_review_tasks (TEXT_CORRECTION & PAGE_RESCAN)
# ---------------------------------------------------------------------------

def list_review_tasks(
    sb,
    *,
    case_id: str | None = None,
    doc_id: str | None = None,
    task_type: str | None = None,
    task_status: str | None = None,
) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {}
    if case_id:
        filters["case_id"] = str(case_id)
    if doc_id:
        filters["doc_id"] = str(doc_id)
    if task_type:
        filters["task_type"] = task_type
    if task_status:
        filters["task_status"] = task_status
    return _table_select(sb, "document_review_tasks", filters, order_col="created_at", desc=True)


def list_review_tasks_for_cases(
    sb,
    case_ids: list[str],
    *,
    doc_id: str | None = None,
    task_type: str | None = None,
    task_status: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    clean = [str(cid) for cid in dict.fromkeys(case_ids) if cid]
    if not clean:
        return {}
    try:
        q = sb.table("document_review_tasks").select(REVIEW_TASK_COLUMNS).in_("case_id", clean)
        if doc_id:
            q = q.eq("doc_id", str(doc_id))
        if task_type:
            q = q.eq("task_type", task_type)
        if task_status:
            q = q.eq("task_status", task_status)
        if hasattr(q, "order"):
            q = q.order("created_at", desc=True)
        rows = _rows(q)
    except Exception as exc:
        logger.error("Canonical Supabase batch select failed on document_review_tasks: %s", type(exc).__name__)
        _raise_canonical_error("select", "document_review_tasks", exc)
    grouped: dict[str, list[dict[str, Any]]] = {cid: [] for cid in clean}
    for r in rows:
        cid = str(r.get("case_id") or "")
        if cid in grouped:
            grouped[cid].append(r)
    return grouped


def get_review_task(sb, task_id: str) -> dict[str, Any] | None:
    rows = _table_select(sb, "document_review_tasks", {"task_id": str(task_id)})
    return rows[0] if rows else None


def update_review_task(sb, task_id: str, fields: dict[str, Any]) -> list[dict[str, Any]]:
    return _table_update(sb, "document_review_tasks", {"task_id": str(task_id)}, fields)


def _meaningful_text(text: Any) -> bool:
    return sum(ch.isalnum() for ch in str(text or "")) >= MIN_ALNUM_CHARS


def sync_review_tasks_from_ocr(
    sb,
    *,
    case_id: str,
    doc_id: str,
    ocr_doc: dict[str, Any],
    created_by: str | None = None,
    resolved_by: str | None = None,
    specific_page: int | None = None,
) -> list[dict[str, Any]]:
    """Create tasks ONLY for uncertain OCR blocks or poor-quality pages needing uploader action.
    Never creates rows for AUTO blocks or clean pages. Cleans up temp files on resolved tasks.
    """
    existing = list_review_tasks(sb, case_id=case_id, doc_id=doc_id)
    created_or_updated: list[dict[str, Any]] = []
    files_to_cleanup: list[str] = []
    new_rescans: list[dict[str, Any]] = []
    new_texts: list[dict[str, Any]] = []
    superseded_ids: list[str] = []
    resolved_ids: list[str] = []

    for pg in (ocr_doc or {}).get("pages", []):
        pno = int(pg.get("page_number", 0))
        if specific_page is not None and pno != int(specific_page):
            continue

        open_rescans = [
            t for t in existing
            if int(t.get("page_number", 0)) == pno
            and t.get("task_type") == "PAGE_RESCAN"
            and t.get("task_status") in {"OPEN", "UPLOADED"}
        ]
        open_text = [
            t for t in existing
            if int(t.get("page_number", 0)) == pno
            and t.get("task_type") == "TEXT_CORRECTION"
            and t.get("task_status") == "OPEN"
        ]

        if pg.get("page_action") == "TRIGGER_PAGE_RFI_RESCAN":
            # Supersede any prior open text/rescan tasks on this page when rescan is required
            for old in open_text + (open_rescans if specific_page is not None else []):
                if old.get("file_reference"):
                    files_to_cleanup.append(old["file_reference"])
                superseded_ids.append(old["task_id"])
            if specific_page is not None or not open_rescans:
                reasons = ", ".join(pg.get("rfi_reasons") or ["IMAGE_QUALITY_FAIL"])
                new_rescans.append({
                    "task_id": str(uuid.uuid4()),
                    "case_id": str(case_id),
                    "doc_id": str(doc_id),
                    "page_number": pno,
                    "task_type": "PAGE_RESCAN",
                    "task_status": "OPEN",
                    "rescan_reason": f"Page {pno} could not be processed reliably ({reasons}). Please upload a clearer image of page {pno}.",
                    "file_reference": pg.get("preprocessed_image_path"),
                    "created_by": str(created_by) if created_by else None,
                })
            continue

        # Page quality passed -> resolve any open PAGE_RESCAN tasks and clean up temp preview
        for old_rescan in open_rescans:
            if old_rescan.get("file_reference"):
                files_to_cleanup.append(old_rescan["file_reference"])
            resolved_ids.append(old_rescan["task_id"])

        # Create TEXT_CORRECTION tasks ONLY for uncertain blocks requiring uploader action
        open_by_block = {int(t.get("block_id")): t for t in open_text if t.get("block_id") is not None}
        seen_blocks: set[int] = set()
        for b in pg.get("text_blocks", []):
            if (
                b.get("routing_decision") in {"HUMAN_REVIEW", "SUGGEST_CONFIRM"}
                and not b.get("human_review")
                and _meaningful_text(b.get("raw_text"))
            ):
                bid = int(b["block_id"])
                seen_blocks.add(bid)
                if bid not in open_by_block:
                    new_texts.append({
                        "task_id": str(uuid.uuid4()),
                        "case_id": str(case_id),
                        "doc_id": str(doc_id),
                        "page_number": pno,
                        "task_type": "TEXT_CORRECTION",
                        "task_status": "OPEN",
                        "block_id": bid,
                        "original_text": str(b.get("raw_text") or ""),
                        "confidence": b.get("calibrated_confidence") if b.get("calibrated_confidence") is not None else b.get("raw_confidence"),
                        "is_critical": bool(b.get("is_critical_field")),
                        "bounding_box": b.get("bounding_box") or [],
                        "file_reference": b.get("cropped_snippet_path"),
                        "created_by": str(created_by) if created_by else None,
                    })

        # Supersede stale open text tasks on this page if block no longer exists
        for bid, old_t in open_by_block.items():
            if bid not in seen_blocks:
                if old_t.get("file_reference"):
                    files_to_cleanup.append(old_t["file_reference"])
                superseded_ids.append(old_t["task_id"])

    _table_update_in(sb, "document_review_tasks", "task_id", superseded_ids, {
        "task_status": "SUPERSEDED",
        "file_reference": None,
        "resolved_at": now_iso(),
    })
    created_or_updated.extend(_table_update_in(sb, "document_review_tasks", "task_id", resolved_ids, {
        "task_status": "RESOLVED",
        "file_reference": None,
        "resolved_by": str(resolved_by) if resolved_by else None,
        "resolved_at": now_iso(),
    }))
    for batch in (new_rescans, new_texts):
        created_or_updated.extend(_table_insert_many(sb, "document_review_tasks", batch))

    if files_to_cleanup:
        delete_storage_objects(sb, "processed-previews", files_to_cleanup)
    return created_or_updated


def supersede_document_tasks(sb, doc_id: str) -> None:
    preview_cleanup: list[str] = []
    for t in list_review_tasks(sb, doc_id=doc_id):
        if t.get("task_status") in {"OPEN", "UPLOADED"}:
            ref = t.get("file_reference")
            if isinstance(ref, str) and ref.strip() and not ref.startswith("temp_pages/") and "/temp_pages/" not in ref:
                preview_cleanup.append(ref)
            update_review_task(sb, t["task_id"], {
                "task_status": "SUPERSEDED",
                "file_reference": None,
                "resolved_at": now_iso(),
            })
    if preview_cleanup:
        delete_storage_objects(sb, "processed-previews", preview_cleanup)


# ---------------------------------------------------------------------------
# Minimal table 2: rfi_missing_doc_responses
# ---------------------------------------------------------------------------

def list_rfi_missing_doc_items(
    sb,
    *,
    case_id: str | None = None,
    rfi_id: str | None = None,
) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {}
    if case_id:
        filters["case_id"] = str(case_id)
    if rfi_id:
        filters["rfi_id"] = str(rfi_id)
    rows = _table_select(sb, "rfi_missing_doc_responses", filters, order_col="created_at", desc=False)
    rows.sort(key=lambda r: (0 if r.get("requirement_type") == "MANDATORY" else 1, str(r.get("requirement_id") or "")))
    return rows


def list_rfi_missing_doc_items_for_cases(
    sb,
    case_ids: list[str],
) -> dict[str, list[dict[str, Any]]]:
    clean = [str(cid) for cid in dict.fromkeys(case_ids) if cid]
    if not clean:
        return {}
    try:
        q = sb.table("rfi_missing_doc_responses").select(RFI_MISSING_DOC_COLUMNS).in_("case_id", clean)
        if hasattr(q, "order"):
            q = q.order("created_at", desc=False)
        rows = _rows(q)
    except Exception as exc:
        logger.error("Canonical Supabase batch select failed on rfi_missing_doc_responses: %s", type(exc).__name__)
        _raise_canonical_error("select", "rfi_missing_doc_responses", exc)
    grouped: dict[str, list[dict[str, Any]]] = {cid: [] for cid in clean}
    for r in rows:
        cid = str(r.get("case_id") or "")
        if cid in grouped:
            grouped[cid].append(r)
    for items in grouped.values():
        items.sort(key=lambda r: (0 if r.get("requirement_type") == "MANDATORY" else 1, str(r.get("requirement_id") or "")))
    return grouped


def update_rfi_missing_doc_item(sb, item_id: str, fields: dict[str, Any]) -> list[dict[str, Any]]:
    return _table_update(
        sb,
        "rfi_missing_doc_responses",
        {"item_id": str(item_id)},
        {**fields, "updated_at": now_iso()},
    )


def sync_rfi_missing_doc_items(
    sb,
    rfi_record: dict[str, Any],
    *,
    team2_audit: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    rfi_id = str(rfi_record.get("rfi_id") or "")
    case_id = str(rfi_record.get("case_id") or "")
    payload = rfi_record.get("rfi_payload") or {}
    existing_items = list_rfi_missing_doc_items(sb, case_id=case_id)
    by_key = {(it.get("document_name"), it.get("requirement_type")): it for it in existing_items}

    desired: list[dict[str, Any]] = []
    for item in payload.get("missing_documents") or []:
        if isinstance(item, dict) and item.get("document_name"):
            desired.append({
                "requirement_id": str(item.get("requirement_id") or item["document_name"]),
                "document_name": str(item["document_name"]),
                "requirement_type": "MANDATORY",
                "reason": item.get("reason") or "Mandatory package requirement missing.",
            })

    cond_list = list(payload.get("recommended_not_mandatory") or [])
    if not cond_list and team2_audit:
        cond_list = list(team2_audit.get("provisional_gaps") or [])
    for idx, name in enumerate(cond_list, start=1):
        if isinstance(name, str) and name.strip():
            desired.append({
                "requirement_id": f"COND-{idx:03d}",
                "document_name": name.strip(),
                "requirement_type": "CONDITIONAL",
                "reason": "Recommended/conditional supporting document (not unconditional rejection criteria).",
            })

    desired_keys = {(d["document_name"], d["requirement_type"]) for d in desired}

    verified_ids = [
        prev["item_id"] for prev in existing_items
        if (prev.get("document_name"), prev.get("requirement_type")) not in desired_keys
        and prev.get("fulfilment_status") in {"PENDING", "UPLOADED", "PROCESSING", "STILL_MISSING"}
    ]
    _table_update_in(sb, "rfi_missing_doc_responses", "item_id", verified_ids,
                     {"fulfilment_status": "VERIFIED", "updated_at": now_iso()})

    new_items: list[dict[str, Any]] = []
    for d in desired:
        key = (d["document_name"], d["requirement_type"])
        prev = by_key.get(key)
        if prev:
            cur = prev.get("fulfilment_status")
            new_status = (
                "STILL_MISSING" if cur in {"UPLOADED", "PROCESSING"}
                else ("PENDING" if cur == "VERIFIED" else cur)
            )
            update_rfi_missing_doc_item(sb, prev["item_id"], {
                "rfi_id": rfi_id or prev.get("rfi_id"),
                "requirement_id": d["requirement_id"],
                "reason": d["reason"],
                "fulfilment_status": new_status,
            })
        else:
            new_items.append({
                    "item_id": str(uuid.uuid4()),
                    "rfi_id": rfi_id,
                    "case_id": case_id,
                    "requirement_id": d["requirement_id"],
                    "document_name": d["document_name"],
                    "requirement_type": d["requirement_type"],
                    "reason": d["reason"],
                    "fulfilment_status": "PENDING",
                })
    _table_insert_many(sb, "rfi_missing_doc_responses", new_items)
    return list_rfi_missing_doc_items(sb, case_id=case_id)


# ---------------------------------------------------------------------------
# Minimal table 3: uploader_audit_logs (actor_id, case_id, doc_id, action, ts)
# ---------------------------------------------------------------------------

def log_audit(
    sb,
    *,
    case_id: str,
    action: str,
    doc_id: str | None = None,
    actor=None,
) -> dict[str, Any]:
    actor_id = getattr(actor, "reviewer_id", None) if actor else None
    return _table_insert(
        sb,
        "uploader_audit_logs",
        {
            "audit_id": str(uuid.uuid4()),
            "actor_id": str(actor_id) if actor_id else None,
            "case_id": str(case_id),
            "doc_id": str(doc_id) if doc_id else None,
            "action": str(action)[:60],
        },
        id_field="audit_id",
    )


def list_audit_logs(sb, case_id: str) -> list[dict[str, Any]]:
    return _table_select(sb, "uploader_audit_logs", {"case_id": str(case_id)}, order_col="created_at", desc=True)
