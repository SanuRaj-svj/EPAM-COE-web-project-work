import json
import os
import posixpath
import re
import shutil
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from .ocr_pipeline import (
    COORDINATE_SYSTEM,
    SCHEMA_VERSION,
    get_ocr_engine,
    is_photo_document_kind,
    load_document_pages,
    process_document_to_json,
    process_single_page_to_json,
    rebuild_document_ocr_summary,
    replace_pdf_page_bytes,
)

supabase = None


RAW_BUCKET = "raw-medical-docs"
PREVIEW_BUCKET = "processed-previews"
TMP_ROOT = Path(os.getenv("OCR_TMP_DIR") or (Path(tempfile.gettempdir()) / "ocr_case_runner"))

SUPPORTED_EXTS = {".pdf", ".png", ".jpg", ".jpeg"}

                                    
STAGE_PENDING_OCR = "PENDING_OCR"
STAGE_PENDING_PII = "PENDING_PII"
STAGE_RFI_RESCAN = "RFI_RESCAN_REQUIRED"

                                          
DOC_PENDING_OCR = "PENDING_OCR"
DOC_PENDING_PII = "PENDING_PII"
DOC_RFI = "RFI_BLURRY_SCAN"
DOC_FAILED = "FAILED"
_NON_CACHEABLE_STATUSES = {DOC_PENDING_OCR, "OCR_PROCESSING", DOC_FAILED}


                  
def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _safe_name(name):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", str(name)).strip("_") or "UNNAMED"


def _safe_filename(name):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(name)) or "UNNAMED"


def _doc_id_from_name(name):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", Path(name).stem)


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def _json_safe(obj):
    return json.loads(json.dumps(obj, ensure_ascii=False, default=str))


def _annotate(doc, **extra):
    out = {}
    for k, v in doc.items():
        if k in extra:
            continue
        out[k] = v
        if k == "source_file":
            out.update(extra)
    if "source_file" not in doc:
        out.update(extra)
    return out


def _clean_error(e):
    return " ".join(f"{type(e).__name__}: {e}".split())[:300]  


def _upload_png(bucket, key, data, retries=3):
    for attempt in range(1, retries + 1):
        try:
            supabase.storage.from_(bucket).upload(
                path=key,
                file=data,
                file_options={"content-type": "image/png", "upsert": "true"},
            )
            return
        except Exception:
            if attempt == retries:
                raise
            time.sleep(1.5 * attempt)

                                       
_CATEGORY_LEXICON = {
    "DISCHARGE_SUMMARY": {
        r"discharge\s+(?:summary|card|advice|medications?|instructions?)": 5,
        r"date\s+of\s+(?:admission|discharge)": 4,
        r"condition\s+at\s+discharge": 3,
        r"hospital\s+course|course\s+in\s+(?:the\s+)?hospital": 3,
        r"final\s+diagnosis": 2,
        r"\b(?:doa|dod|ipd)\b": 2,
        r"\bdischarged?\b": 1,
        r"\badmi(?:tted|ssion)\b": 1,
        r"follow[\s-]?up": 1,
    },
    "LAB_REPORT": {
        r"reference\s+(?:range|interval|value)s?|\bnormal\s+range\b|bio\.?\s*ref": 4,
        r"laborator(?:y|ies)|pathology|h(?:a)?ematology|biochemistry|microbiology": 3,
        r"g/dl|mg/dl|mmol/l|iu/l|\bu/l\b|/cumm|\bfl\b|\bpg\b": 2,
        r"\b(?:specimen|sample\s+collected|collected\s+on)\b": 2,
        r"h(?:a)?emoglobin|\bhb\b|\bwbc\b|\brbc\b|platelet|\bcbc\b|creatinine|bilirubin": 1,
        r"\b(?:sgpt|sgot|alt|ast|hba1c|tsh|lft|kft|urea|serum|glucose|cholesterol|lipid)\b": 1,
    },
    "PRESCRIPTION": {
        r"\brx\b|\u211e": 4,
        r"prescription": 3,
        r"(?:after|before)\s+(?:food|meals?)": 2,
        r"\bx\s*\d+\s*(?:days?|weeks?)\b|\bfor\s+\d+\s*days?\b": 2,
        r"\b(?:tabs?|tablets?|caps?|capsules?|syp|syrup|inj|injections?|oint|drops)\b": 1,
        r"\b(?:tds|bd|od|qid|bid|tid|sos|hs|stat)\b": 1,
        r"\b\d+\s*(?:mg|ml|mcg)\b": 1,
    },
    "CLINICAL_NOTE": {
        r"chief\s+complaints?|presenting\s+complaints?|\bc/o\b": 3,
        r"\bh/o\b|history\s+of|\bhpi\b|past\s+history": 2,
        r"\bo/e\b|on\s+examination|general\s+examination": 2,
        r"assessment|impression|progress\s+note|\bopd\b|consultation": 2,
        r"\b(?:bp|pulse|spo2|temp(?:erature)?|rr)\b\s*[:\-]?\s*\d": 1,
    },
}
_CATEGORY_RE = {
    cat: [(re.compile(p, re.IGNORECASE), w) for p, w in patterns.items()]
    for cat, patterns in _CATEGORY_LEXICON.items()
}
_MIN_CATEGORY_SCORE = 3      


def guess_document_category(text):
    text = text or ""
    scores = {
        cat: sum(w for rx, w in rules if rx.search(text))
        for cat, rules in _CATEGORY_RE.items()
    }
    best_cat, best = "CLINICAL_NOTE", 0
    for cat in ("DISCHARGE_SUMMARY", "LAB_REPORT", "PRESCRIPTION", "CLINICAL_NOTE"):
        if scores[cat] > best:
            best_cat, best = cat, scores[cat]
    return best_cat if best >= _MIN_CATEGORY_SCORE else "CLINICAL_NOTE"


                              
def fetch_cases_to_process(case_numbers=None):
    cols = "case_id, case_number, pipeline_stage"
    if case_numbers:
        rows = (supabase.table("claims_cases").select(cols)
                .in_("case_number", list(case_numbers)).execute().data or [])
    else:
        rows = (supabase.table("claims_cases").select(cols)
                .eq("pipeline_stage", STAGE_PENDING_OCR).execute().data or [])
        have = {r["case_id"] for r in rows}
        pending_docs = (supabase.table("claim_documents").select("case_id")
                        .eq("processing_status", DOC_PENDING_OCR).execute().data or [])
        extra = sorted({r["case_id"] for r in pending_docs} - have)
        if extra:
            rows += (supabase.table("claims_cases").select(cols)
                     .in_("case_id", extra).execute().data or [])
    return sorted(rows, key=lambda r: str(r["case_number"]))


def fetch_case_documents(case_id):
    return (supabase.table("claim_documents")
            .select("doc_id, case_id, file_name, raw_storage_path, processing_status, "
                    "raw_ocr_json, source_size_bytes")
            .eq("case_id", case_id)
            .order("file_name")
            .execute().data or [])


                  
def _remote_size(raw_path, size_index):
    folder, name = posixpath.split(raw_path)
    if folder not in size_index:
        sizes, offset = {}, 0
        while True:
            items = supabase.storage.from_(RAW_BUCKET).list(
                path=folder, options={"limit": 1000, "offset": offset}
            ) or []
            for it in items:
                meta = _g(it, "metadata") or {}
                size = _g(meta, "size") or _g(meta, "contentLength")
                if _g(it, "name") and size is not None:
                    sizes[_g(it, "name")] = int(size)
            if len(items) < 1000:
                break
            offset += 1000
        size_index[folder] = sizes
    return size_index[folder].get(name)


def _download_raw(raw_path):
    return supabase.storage.from_(RAW_BUCKET).download(raw_path)


                                                      
def _has_valid_geometry_contract(doc, expected_claim_document_id=None):
    if not isinstance(doc, dict):
        return False
    if doc.get("schema_version") != SCHEMA_VERSION:
        return False
    if doc.get("coordinate_system") != COORDINATE_SYSTEM:
        return False
    claim_doc_id = doc.get("claim_document_id")
    if not isinstance(claim_doc_id, str) or not claim_doc_id:
        return False
    if expected_claim_document_id is not None and claim_doc_id != str(expected_claim_document_id):
        return False

    pages = doc.get("pages")
    if not isinstance(pages, list):
        return False

    for page in pages:
        if not isinstance(page, dict):
            return False
        w = page.get("image_width_px")
        h = page.get("image_height_px")
        if not isinstance(w, int) or isinstance(w, bool) or w <= 0:
            return False
        if not isinstance(h, int) or isinstance(h, bool) or h <= 0:
            return False
        blocks = page.get("text_blocks")
        if not isinstance(blocks, list):
            return False
        page_no = page.get("page_number")
        for block in blocks:
            if not isinstance(block, dict):
                return False
            if "block_id" not in block or "bounding_box" not in block:
                return False
            expected_ev_id = f"{claim_doc_id}:p{page_no}:b{block['block_id']}"
            if block.get("evidence_id") != expected_ev_id:
                return False
            for key in ("x", "y", "width", "height"):
                val = block.get(key)
                if not isinstance(val, (int, float)) or isinstance(val, bool) or not (0.0 <= val <= 1.0):
                    return False
            if not isinstance(block.get("polygon"), list):
                return False
    return True


def _is_cache_candidate(row):
    j = row.get("raw_ocr_json")
    return (
        isinstance(j, dict)
        and "document_id" in j and "pages" in j
        and row.get("processing_status") not in _NON_CACHEABLE_STATUSES
        and row.get("source_size_bytes") is not None
        and _has_valid_geometry_contract(j, expected_claim_document_id=row.get("doc_id"))
    )


def _doc_db_status(doc):
    if doc.get("document_status") in ("RFI_RESCAN_REQUIRED", "PARTIAL_RFI_RESCAN"):
        return DOC_RFI
    return DOC_PENDING_PII


def _rfi_reason_text(doc):
    parts = []
    for p in doc.get("pages", []):
        if p.get("page_action") == "TRIGGER_PAGE_RFI_RESCAN":
            parts.append(f"page {p['page_number']}: {', '.join(p.get('rfi_reasons', []))}")
    if not parts:
        return None
    return "Automated RFI - please upload a clearer scan. " + "; ".join(parts)


def _save_document_row(row, doc, size_bytes, preview_paths):
    blocks = [b for p in doc["pages"] for b in p["text_blocks"]]
    scores = [b["raw_confidence"] for b in blocks]
    status = _doc_db_status(doc)
    update = {
        "raw_ocr_json": doc,
        "is_raw_pii_purged": False,
        "source_size_bytes": size_bytes,
        "processing_status": status,
        "preview_storage_paths": preview_paths,
        "avg_ocr_confidence": round(sum(scores) / len(scores), 4) if scores else 0.0,
        "low_conf_line_count": sum(b["routing_decision"] == "HUMAN_REVIEW" for b in blocks),
        "is_confidence_acceptable": status == DOC_PENDING_PII,
        "rfi_reason": _rfi_reason_text(doc) if status == DOC_RFI else None,
        "ocr_completed_at": _now_iso(),
    }
    supabase.table("claim_documents").update(update).eq("doc_id", row["doc_id"]).execute()
    return status


def _resolve_document_kind(row):
    audit_summary = row.get("audit_summary")
    if isinstance(audit_summary, dict):
        kind = str(audit_summary.get("document_kind") or "").upper()
        if is_photo_document_kind(kind):
            return "PATIENT_PHOTO"
    raw_ocr = row.get("raw_ocr_json")
    if isinstance(raw_ocr, dict) and is_photo_document_kind(raw_ocr.get("detected_doc_category")):
        return "PATIENT_PHOTO"
    return None


def _process_one_document(row, case_number, size_index, force=False, document_kind=None):
    raw_path = row.get("active_processed_storage_path") or row.get("raw_storage_path")
    if not raw_path or raw_path == "PENDING_UPLOAD":
        raise ValueError("file has not been uploaded to raw-medical-docs yet")

    safe_case = _safe_name(case_number)
    data = None

                                                                  
    if not force and _is_cache_candidate(row):
        remote_size = _remote_size(raw_path, size_index)
        if remote_size is None:                       
            data = _download_raw(raw_path)
            remote_size = len(data)
        if remote_size == row["source_size_bytes"]:
            cached = row["raw_ocr_json"]
            cat = (
                "PATIENT_PHOTO"
                if is_photo_document_kind(document_kind)
                else guess_document_category(cached.get("full_raw_audit_text", ""))
            )
            if cached.get("detected_doc_category") != cat:        
                cached = _annotate(cached, detected_doc_category=cat)
                supabase.table("claim_documents").update(
                    {"raw_ocr_json": cached}
                ).eq("doc_id", row["doc_id"]).execute()
            return {"status": "CACHED", "doc": cached, "gpu_time": 0.0, "snippets_uploaded": 0}

    if data is None:
        data = _download_raw(raw_path)
    size_bytes = len(data)

    work_dir = TMP_ROOT / str(row["doc_id"])
    local_file = work_dir / _safe_filename(row["file_name"])
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
        local_file.write_bytes(data)

        engine = get_ocr_engine()          
        t0 = time.perf_counter()
        result = process_document_to_json(
            str(local_file),
            output_dir=str(work_dir / "ocr_output"),
            ocr_engine=engine,
            claim_document_id=row["doc_id"],
            document_kind=document_kind,
        )
        gpu_time = time.perf_counter() - t0

        preview_paths, n_snippets = [], 0
        for page in result["pages"]:
            pre = page.get("preprocessed_image_path")
            if pre and Path(pre).exists():
                key = f"{safe_case}/preprocessed/{Path(pre).name}"
                _upload_png(PREVIEW_BUCKET, key, Path(pre).read_bytes())
                page["preprocessed_image_path"] = key
                preview_paths.append(key)

            for b in page["text_blocks"]:
                snip = b.get("cropped_snippet_path")
                if not snip:
                    continue                                                                 
                if Path(snip).exists():
                    key = f"{safe_case}/snippets/{Path(snip).name}"
                    _upload_png(PREVIEW_BUCKET, key, Path(snip).read_bytes())
                    b["cropped_snippet_path"] = key
                    n_snippets += 1
                else:
                    b["cropped_snippet_path"] = None

        result["source_file"] = raw_path
        resolved_cat = (
            "PATIENT_PHOTO"
            if is_photo_document_kind(document_kind)
            else guess_document_category(result.get("full_raw_audit_text", ""))
        )
        doc = _annotate(
            result,
            source_size_bytes=size_bytes,
            detected_doc_category=resolved_cat,
        )
        doc = _json_safe(doc)

        _save_document_row(row, doc, size_bytes, preview_paths)
        return {"status": "SUCCESS", "doc": doc, "gpu_time": gpu_time, "snippets_uploaded": n_snippets}
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
                                                                                 
        for leftover in Path("pages").glob(f"{local_file.stem}_page_*.png"):
            leftover.unlink(missing_ok=True)


                                             
def _build_case_bundle(case_id, documents, failed_docs):
    """`documents` is a list of (file_name, doc_dict) pairs; the bundle itself only stores doc_dicts."""
    audit = {"AUTO": 0, "SUGGEST_CONFIRM": 0, "HUMAN_REVIEW": 0, "auto_blocks_held_by_page_rfi": 0}
    rescan, safe_parts, raw_parts = [], [], []

    for file_name, d in documents:
        a = d.get("audit_summary") or {}
        for k in audit:
            audit[k] += int(a.get(k, 0))

        rfi_pages = [p for p in d["pages"] if p["page_action"] == "TRIGGER_PAGE_RFI_RESCAN"]
        if rfi_pages:
            rescan.append({
                "document_id": d["document_id"],
                "file_name": file_name,
                "pages": [p["page_number"] for p in rfi_pages],
                "rfi_reasons": sorted({r for p in rfi_pages for r in p.get("rfi_reasons", [])}),
            })

        header = f"--- DOCUMENT: {file_name} ({d['detected_doc_category']}) ---"
        if d.get("safe_downstream_text"):
            safe_parts.append(f"{header}\n{d['safe_downstream_text']}")
        if d.get("full_raw_audit_text"):
            raw_parts.append(f"{header}\n{d['full_raw_audit_text']}")

    docs_only = [d for _, d in documents]
    if failed_docs:
        status = "INCOMPLETE_PROCESSING_ERROR"
    elif not docs_only:
        status = "EMPTY_CASE"
    elif rescan:
        status = "RFI_RESCAN_REQUIRED" if len(rescan) == len(docs_only) else "PARTIAL_RFI_RESCAN"
    elif any(d["document_status"] == "PENDING_HUMAN_REVIEW" for d in docs_only):
        status = "PENDING_HUMAN_REVIEW"
    else:
        status = "AUTO_COMPLETE"

    return {
        "case_id": case_id,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total_documents": len(docs_only),
        "total_pages_across_case": sum(int(d.get("total_pages", 0)) for d in docs_only),
        "case_status": status,
        "case_audit_summary": {**audit, "documents_needing_rescan_rfi": rescan},
        "documents_failed": failed_docs,
        "combined_safe_downstream_text": "\n\n".join(safe_parts),
        "combined_raw_audit_text": "\n\n".join(raw_parts),
        "documents": docs_only,
    }


def _next_pipeline_stage(bundle):
    if bundle["documents_failed"] or bundle["total_documents"] == 0:
        return None
    if bundle["case_audit_summary"]["documents_needing_rescan_rfi"]:
        return STAGE_RFI_RESCAN
    return STAGE_PENDING_PII


                 
def _upload_raw_bytes(bucket, key, data, content_type="application/octet-stream", retries=3):
    for attempt in range(1, retries + 1):
        try:
            supabase.storage.from_(bucket).upload(
                path=key,
                file=data,
                file_options={"content-type": content_type, "upsert": "true"},
            )
            return
        except Exception:
            if attempt == retries:
                raise
            time.sleep(1.5 * attempt)


def process_single_document_by_id(supabase_client, case_id, case_number, doc_id, force=False):
    """Run OCR for exactly one document without altering sibling documents."""
    global supabase
    supabase = supabase_client
    rows = (
        supabase.table("claim_documents")
        .select(
            "doc_id, case_id, file_name, raw_storage_path, active_processed_storage_path, "
            "processing_status, raw_ocr_json, source_size_bytes, audit_summary"
        )
        .eq("doc_id", str(doc_id))
        .execute()
        .data
        or []
    )
    if not rows:
        raise ValueError(f"claim_documents row {doc_id} not found")
    row = rows[0]
    if str(row.get("case_id")) != str(case_id):
        raise ValueError("document does not belong to the requested case")
    size_index = {}
    document_kind = _resolve_document_kind(row)
    return _process_one_document(row, case_number, size_index, force=force, document_kind=document_kind)


def reprocess_single_page_by_id(
    supabase_client,
    case_id,
    case_number,
    doc_id,
    page_number,
    replacement_bytes,
    replacement_filename,
    version_number=2,
):
    """Reprocess ONLY `page_number` for `doc_id`, preserving all other pages' OCR output."""
    global supabase
    supabase = supabase_client

    rows = (
        supabase.table("claim_documents")
        .select(
            "doc_id, case_id, file_name, raw_storage_path, active_processed_storage_path, "
            "processing_status, raw_ocr_json, source_size_bytes, preview_storage_paths, audit_summary"
        )
        .eq("doc_id", str(doc_id))
        .execute()
        .data
        or []
    )
    if not rows:
        raise ValueError(f"claim_documents row {doc_id} not found")
    row = rows[0]
    if str(row.get("case_id")) != str(case_id):
        raise ValueError("document does not belong to the requested case")

    existing_doc = row.get("raw_ocr_json")
    if not isinstance(existing_doc, dict) or not isinstance(existing_doc.get("pages"), list):
        raise ValueError("Existing OCR document structure is missing; full document OCR is required.")

    page_number = int(page_number)
    target_indices = [
        idx for idx, p in enumerate(existing_doc["pages"])
        if int(p.get("page_number", 0)) == page_number
    ]
    if not target_indices:
        raise ValueError(f"Page {page_number} does not exist in document {row['file_name']}.")

    safe_case = _safe_name(case_number)
    doc_slug = _doc_id_from_name(_safe_filename(row["file_name"]))
    ext = Path(replacement_filename).suffix.lower() or ".png"
    if ext not in SUPPORTED_EXTS:
        raise ValueError(f"Unsupported replacement page file type: {ext}")

    # Non-destructive PDF page replacement: preserve original raw_storage_path and maintain
    # only a single active processed PDF path (no historical intermediate PDFs or temp page uploads).
    active_processed_path = row.get("active_processed_storage_path")
    if Path(row["file_name"]).suffix.lower() == ".pdf":
        base_pdf_key = active_processed_path or row.get("raw_storage_path")
        if base_pdf_key:
            base_pdf_bytes = _download_raw(base_pdf_key)
            updated_pdf_bytes = replace_pdf_page_bytes(
                base_pdf_bytes,
                page_number,
                replacement_bytes,
                ext,
            )
            processed_pdf_key = f"{safe_case}/processed/{doc_id}_active.pdf"
            _upload_raw_bytes(RAW_BUCKET, processed_pdf_key, updated_pdf_bytes, content_type="application/pdf")
            active_processed_path = processed_pdf_key

    work_dir = TMP_ROOT / f"{row['doc_id']}_p{page_number}_v{version_number}"
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
        local_rep = work_dir / _safe_filename(replacement_filename)
        local_rep.write_bytes(replacement_bytes)

        if ext == ".pdf":
            extracted_pages = load_document_pages(str(local_rep), work_dir / "pages")
            if len(extracted_pages) != 1:
                raise ValueError(f"Replacement PDF must contain exactly 1 page (found {len(extracted_pages)}).")
            page_image_path = extracted_pages[0]
        else:
            page_image_path = str(local_rep)

        document_kind = _resolve_document_kind(row)
        engine = get_ocr_engine()
        t0 = time.perf_counter()
        new_page = process_single_page_to_json(
            page_image_path,
            page_number,
            doc_id=doc_slug,
            resolved_claim_doc_id=str(row["doc_id"]),
            clean_dir=work_dir / "preprocessed",
            snippet_dir=work_dir / "snippets",
            ocr_engine=engine,
            version_tag=version_number,
            document_kind=document_kind,
        )
        gpu_time = time.perf_counter() - t0

        pre = new_page.get("preprocessed_image_path")
        if pre and Path(pre).exists():
            key = f"{safe_case}/preprocessed/{Path(pre).name}"
            _upload_png(PREVIEW_BUCKET, key, Path(pre).read_bytes())
            new_page["preprocessed_image_path"] = key

        n_snippets = 0
        for b in new_page.get("text_blocks", []):
            snip = b.get("cropped_snippet_path")
            if not snip:
                continue
            if Path(snip).exists():
                key = f"{safe_case}/snippets/{Path(snip).name}"
                _upload_png(PREVIEW_BUCKET, key, Path(snip).read_bytes())
                b["cropped_snippet_path"] = key
                n_snippets += 1
            else:
                b["cropped_snippet_path"] = None

        merged_doc = json.loads(json.dumps(existing_doc, ensure_ascii=False))
        merged_doc["pages"][target_indices[0]] = new_page
        merged_doc = rebuild_document_ocr_summary(merged_doc)
        merged_doc["detected_doc_category"] = (
            "PATIENT_PHOTO"
            if is_photo_document_kind(document_kind)
            else guess_document_category(merged_doc.get("full_raw_audit_text", ""))
        )
        merged_doc = _json_safe(merged_doc)

        preview_paths = [
            p.get("preprocessed_image_path")
            for p in merged_doc.get("pages", [])
            if p.get("preprocessed_image_path")
        ]
        size_bytes = row.get("source_size_bytes") or len(replacement_bytes)
        _save_document_row(row, merged_doc, size_bytes, preview_paths)

        return {
            "status": "SUCCESS",
            "doc": merged_doc,
            "page": _json_safe(new_page),
            "active_processed_storage_path": active_processed_path,
            "gpu_time": gpu_time,
            "snippets_uploaded": n_snippets,
        }
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def run_supabase_batch_pipeline(supabase_client, case_numbers=None, force_reprocess=False):
    global supabase
    supabase = supabase_client
    if "process_document_to_json" not in globals():
        raise RuntimeError("process_document_to_json is not defined. Run Cell 5 first.")
    if globals().get("supabase") is None:
        raise RuntimeError("`supabase` client is not defined. Run the Supabase connection cell first.")

    cases = fetch_cases_to_process(case_numbers)
    started = datetime.now(timezone.utc)
    manifest = {
        "run_id": started.strftime("%Y%m%dT%H%M%SZ"),
        "started_at_utc": started.isoformat(timespec="seconds"),
        "finished_at_utc": None,
        "batch_status": "RUNNING",
        "force_reprocess": force_reprocess,
        "total_cases": len(cases),
        "total_files": 0,
        "ocr_run": 0, "cached": 0, "failed": 0, "skipped": 0,
        "total_processing_time_sec": 0.0,
        "cases": [],
    }
    print(f"Found {len(cases)} case(s) waiting for OCR")
    batch_t0 = time.perf_counter()
    size_index = {}                                                                  

    for c_idx, case in enumerate(cases, start=1):
        case_uuid, case_number = case["case_id"], case["case_number"]
        rows = fetch_case_documents(case_uuid)
        manifest["total_files"] += len(rows)
        print(f"\n=== Case {c_idx}/{len(cases)}: {case_number} ({len(rows)} file(s)) ===")

        case_entry = {
            "case_uuid": case_uuid, "case_number": case_number,
            "case_status": None, "next_pipeline_stage": None,
            "total_documents": 0, "total_pages_across_case": 0,
            "audit_summary": None, "snippets_uploaded": 0, "documents": [],
        }
        manifest["cases"].append(case_entry)

        documents, failed_docs, seen_ids = [], [], {}

        for row in rows:
            file_name = row["file_name"]
            doc_id = _doc_id_from_name(_safe_filename(file_name))
            entry = {
                "file_name": file_name, "document_id": doc_id, "status": None,
                "detected_doc_category": None, "document_status": None,
                "total_pages": None, "audit_summary": None,
                "gpu_time_sec": 0.0, "error": None,
            }
            print(f"  - {file_name}")

            if Path(file_name).suffix.lower() not in SUPPORTED_EXTS:
                entry.update(status="SKIPPED_UNSUPPORTED_TYPE",
                             error=f"unsupported extension '{Path(file_name).suffix}'")
                manifest["skipped"] += 1
                failed_docs.append({"file_name": file_name, "status": entry["status"], "error": entry["error"]})
                print(f"    SKIPPED: {entry['error']}")

            elif doc_id in seen_ids:
                                                                                                
                entry.update(status="SKIPPED_DUPLICATE_ID",
                             error=f"document_id '{doc_id}' already used by {seen_ids[doc_id]}; rename this file")
                manifest["skipped"] += 1
                failed_docs.append({"file_name": file_name, "status": entry["status"], "error": entry["error"]})
                print(f"    SKIPPED: {entry['error']}")

            else:
                seen_ids[doc_id] = file_name
                try:
                    out = _process_one_document(row, case_number, size_index, force=force_reprocess)
                    doc = out["doc"]
                    documents.append((file_name, doc))
                    entry.update(
                        status=out["status"],
                        document_id=doc["document_id"],
                        detected_doc_category=doc["detected_doc_category"],
                        document_status=doc["document_status"],
                        total_pages=doc["total_pages"],
                        audit_summary=doc["audit_summary"],
                        gpu_time_sec=round(out["gpu_time"], 2),
                    )
                    case_entry["snippets_uploaded"] += out["snippets_uploaded"]
                    manifest["cached" if out["status"] == "CACHED" else "ocr_run"] += 1
                    if out["status"] == "CACHED":
                        print("    CACHED: raw_ocr_json reused (size unchanged); OCR skipped")
                except Exception as e:                                                          
                    entry.update(status="FAILED", error=_clean_error(e))
                    manifest["failed"] += 1
                    failed_docs.append({"file_name": file_name, "status": "FAILED", "error": entry["error"]})
                    print(f"    FAILED: {entry['error']}")
                    try:
                        supabase.table("claim_documents").update(
                            {"processing_status": DOC_FAILED, "rfi_reason": entry["error"]}
                        ).eq("doc_id", row["doc_id"]).execute()
                    except Exception as db_err:
                        print(f"    !! Could not record FAILED status either: {_clean_error(db_err)}")

            case_entry["documents"].append(entry)
            manifest["total_processing_time_sec"] = round(time.perf_counter() - batch_t0, 2)

                                        
        bundle = _json_safe(_build_case_bundle(case_number, documents, failed_docs))
        next_stage = _next_pipeline_stage(bundle)
        existing = supabase.table("claims_cases").select("case_audit_summary").eq("case_id", case_uuid).execute().data
        previous = (existing[0].get("case_audit_summary") if existing else None) or {}
        case_update = {
            "master_ocr_bundle_json": bundle,
            "is_master_pii_purged": False,
            "case_audit_summary": {**previous, **bundle["case_audit_summary"]},
        }
        if next_stage:
            case_update["pipeline_stage"] = next_stage
        supabase.table("claims_cases").update(case_update).eq("case_id", case_uuid).execute()

        case_entry.update(
            case_status=bundle["case_status"],
            next_pipeline_stage=next_stage or f"{case['pipeline_stage']} (unchanged)",
            total_documents=bundle["total_documents"],
            total_pages_across_case=bundle["total_pages_across_case"],
            audit_summary=bundle["case_audit_summary"],
        )
        print(f"  -> {bundle['case_status']}  |  pipeline_stage = {case_entry['next_pipeline_stage']}")

    manifest["finished_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    manifest["total_processing_time_sec"] = round(time.perf_counter() - batch_t0, 2)
    manifest["batch_status"] = (
        "COMPLETE" if not manifest["failed"] and not manifest["skipped"] else "COMPLETE_WITH_ISSUES"
    )
    return manifest


                          
def _print_table(headers, rows):
    widths = [max(len(h), *(len(r[i]) for r in rows)) if rows else len(h) for i, h in enumerate(headers)]
    sep = "-+-".join("-" * w for w in widths)
    print(" | ".join(h.ljust(w) for h, w in zip(headers, widths)))
    print(sep)
    for r in rows:
        print(" | ".join(v.ljust(w) for v, w in zip(r, widths)))
    return len(sep)


def print_batch_summary(manifest):
    rows = []
    for c in manifest["cases"]:
        for d in c["documents"]:
            a = d["audit_summary"] or {}
            rows.append((
                c["case_number"], d["file_name"], d["detected_doc_category"] or "-", d["status"] or "-",
                d["document_status"] or "-", str(d["total_pages"] or "-"),
                f"{a.get('AUTO', 0)} / {a.get('SUGGEST_CONFIRM', 0)} / {a.get('HUMAN_REVIEW', 0)}" if a else "-",
                f"{d['gpu_time_sec']:.1f}s",
            ))
    headers = ("Patient Case ID", "Uploaded Document File", "Detected Category", "OCR Run",
               "Final Document Status", "Pages", "A / C / R Blocks", "OCR Time (s)")

    print(f"\nBATCH {manifest['run_id']}: {manifest['total_cases']} case(s), {manifest['total_files']} file(s) | "
          f"OCR run {manifest['ocr_run']}, cached {manifest['cached']}, "
          f"failed {manifest['failed']}, skipped {manifest['skipped']} | "
          f"{manifest['total_processing_time_sec']}s")
    width = _print_table(headers, rows)
    print("=" * width)

                                
    case_rows = []
    for c in manifest["cases"]:
        a = c["audit_summary"] or {}
        case_rows.append((
            c["case_number"], c["case_status"] or "-", c["next_pipeline_stage"] or "-",
            str(c["total_documents"]), str(c["total_pages_across_case"]),
            f"{a.get('AUTO', 0)} / {a.get('SUGGEST_CONFIRM', 0)} / {a.get('HUMAN_REVIEW', 0)}",
            str(len(a.get("documents_needing_rescan_rfi", []))), str(c["snippets_uploaded"]),
        ))
    print("\nPer-case summary (claims_cases updated)")
    _print_table(("Patient Case ID", "Case Status", "Pipeline Stage", "Docs", "Pages",
                  "A / C / R Blocks", "Docs Needing Rescan", "Snippets Uploaded"), case_rows)

    for c in manifest["cases"]:
        for d in c["documents"]:
            if d["error"]:
                print(f"  ! {c['case_number']} / {d['file_name']}: {d['error']}")

