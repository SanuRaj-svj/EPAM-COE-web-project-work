from __future__ import annotations

import copy
from datetime import datetime, timezone
import math
import re
from typing import Any
import uuid

COORDINATE_SYSTEM = {
    "type": "normalized",
    "origin": "top_left",
    "units": "ratio_0_to_1",
    "reference_image": "masked_page_image",
    "geometry": "bounding_box_and_polygon",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _document_key(file_name: str | None) -> str:
    return re.sub(r"_\d+_(?=\.[a-z0-9]+$)", "", str(file_name or "").strip().lower())


def _norm_text(text: Any) -> str:
    return " ".join(str(text or "").lower().split())


def _to_finite(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if num != num or num in (float("inf"), float("-inf")):
        return None
    return num


def _to_positive_int(value: Any) -> int | None:
    """Strict positive integer coercion.

    Rejects booleans, zero/negative numbers, fractional floats, non-finite values and invalid
    numeric strings instead of silently truncating or coercing them.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer() or value <= 0:
            return None
        return int(value)
    if isinstance(value, str):
        cleaned = value.strip()
        if not re.fullmatch(r"[0-9]+", cleaned):
            return None
        parsed = int(cleaned, 10)
        return parsed if parsed > 0 else None
    return None


def _page_number_of(raw_page: Any) -> int | None:
    """Read a page number from actual PII Shield output (``page``) or legacy fixtures (``page_number``)."""
    if not isinstance(raw_page, dict):
        return None
    if raw_page.get("page") is not None:
        return _to_positive_int(raw_page.get("page"))
    return _to_positive_int(raw_page.get("page_number"))


def _page_dimension(raw_page: dict[str, Any], primary_key: str, legacy_key: str) -> int | None:
    if raw_page.get(primary_key) is not None:
        return _to_positive_int(raw_page.get(primary_key))
    return _to_positive_int(raw_page.get(legacy_key))


def _is_safe_masked_key(key: Any) -> bool:
    if not isinstance(key, str) or not key.strip():
        return False
    cleaned = key.strip()
    return (
        not cleaned.startswith("/")
        and ".." not in cleaned
        and "\\" not in cleaned
        and cleaned.startswith("masked/")
    )


RELEASED_MASKED_IMAGE_STATUS = "MASKED"


def _is_page_eligible_for_masked_url(
    raw_page: dict[str, Any],
    redacted: dict[str, Any],
    *,
    width_px: int | None,
    height_px: int | None,
) -> bool:
    """Fail-closed masked URL eligibility aligned with Task 1 release validation.

    A page may receive a masked_image_url only when its image_status is exactly MASKED
    (case-insensitive), human review is cleared (page does not need review or the document is
    approved), canonical PII Shield dimensions (``image_width_px``/``image_height_px``) are
    positive integers, and the storage key is a safe masked/ key. Legacy dimension aliases must
    not be passed here and cannot satisfy the release gate.
    """
    image_status = raw_page.get("image_status")
    if not isinstance(image_status, str) or image_status.strip().upper() != RELEASED_MASKED_IMAGE_STATUS:
        return False
    if raw_page.get("needs_human_review") is not False and redacted.get("human_review_approved") is not True:
        return False
    if (
        _to_positive_int(raw_page.get("image_width_px")) is None
        or _to_positive_int(raw_page.get("image_height_px")) is None
    ):
        return False
    if width_px is None or height_px is None or width_px <= 0 or height_px <= 0:
        return False
    return _is_safe_masked_key(raw_page.get("masked_image_path"))


_GEOMETRY_EPS = 1e-9


def _polygon_area(points: list[tuple[float, float]]) -> float:
    area = 0.0
    count = len(points)
    for i in range(count):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % count]
        area += x1 * y2 - x2 * y1
    return abs(area) / 2.0


def _normalize_polygon(
    raw_poly: Any,
    width_px: int | None,
    height_px: int | None,
    *,
    pixel_mode: bool | None = None,
) -> list[list[float]] | None:
    """Normalize an OCR polygon into 0..1 page coordinates, rejecting bad geometry.

    ``polygon`` fields are normalized coordinates (``pixel_mode=False``); ``bounding_box`` fields
    are pixel coordinates and require positive image dimensions (``pixel_mode=True``). Out-of-bounds
    points are rejected rather than clamped into the page.
    """
    if not isinstance(raw_poly, (list, tuple)) or len(raw_poly) < 3:
        return None
    raw_points: list[tuple[float, float]] = []
    for pt in raw_poly:
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            return None
        px = _to_finite(pt[0])
        py = _to_finite(pt[1])
        if px is None or py is None or px < 0 or py < 0:
            return None
        raw_points.append((px, py))

    if pixel_mode is None:
        pixel_mode = any(px > 1.0 or py > 1.0 for px, py in raw_points)

    if pixel_mode:
        if (
            not isinstance(width_px, int)
            or isinstance(width_px, bool)
            or width_px <= 0
            or not isinstance(height_px, int)
            or isinstance(height_px, bool)
            or height_px <= 0
        ):
            return None
        scaled = [(px / width_px, py / height_px) for px, py in raw_points]
    else:
        scaled = raw_points

    normalized: list[tuple[float, float]] = []
    for nx, ny in scaled:
        if nx < 0 or ny < 0 or nx > 1.0 + _GEOMETRY_EPS or ny > 1.0 + _GEOMETRY_EPS:
            return None
        if nx > 1.0 or ny > 1.0:
            nx, ny = min(nx, 1.0), min(ny, 1.0)
        normalized.append((round(nx, 6), round(ny, 6)))

    if _polygon_area(normalized) <= 0:
        return None
    return [[px, py] for px, py in normalized]


def _is_geometry_provided(value: Any) -> bool:
    return value is not None and value != [] and value != ()


def _normalize_block_rect(
    block: dict[str, Any],
) -> tuple[tuple[float, float, float, float] | None, bool]:
    raw_values = [block.get("x"), block.get("y"), block.get("width"), block.get("height")]
    if not any(value is not None for value in raw_values):
        return None, False
    values = [_to_finite(value) for value in raw_values]
    if any(value is None for value in values):
        return None, True
    x, y, w, h = values[0], values[1], values[2], values[3]
    if x < 0 or y < 0 or w <= 0 or h <= 0 or x > 1.0 or y > 1.0:
        return None, True
    if (x + w) > 1.0 + _GEOMETRY_EPS or (y + h) > 1.0 + _GEOMETRY_EPS:
        return None, True
    rect = (round(x, 6), round(y, 6), round(w, 6), round(h, 6))
    if rect[2] <= 0 or rect[3] <= 0:
        return None, True
    return rect, True


def _extract_region_from_block(
    block: dict[str, Any],
    *,
    doc_id: str,
    page_number: int,
    block_index: int,
    width_px: int | None,
    height_px: int | None,
) -> dict[str, Any] | None:
    if not isinstance(block, dict) or block.get("released") is not True:
        return None

    polygon: list[list[float]] | None = None
    raw_polygon = block.get("polygon")
    if _is_geometry_provided(raw_polygon):
        polygon = _normalize_polygon(raw_polygon, width_px, height_px, pixel_mode=False)
        if polygon is None:
            return None

    raw_bounding_box = block.get("bounding_box")
    if _is_geometry_provided(raw_bounding_box):
        bbox_polygon = _normalize_polygon(raw_bounding_box, width_px, height_px, pixel_mode=True)
        if bbox_polygon is None:
            return None
        if polygon is None:
            polygon = bbox_polygon

    rect, rect_provided = _normalize_block_rect(block)
    if rect is None:
        if rect_provided or polygon is None:
            return None
        xs = [pt[0] for pt in polygon]
        ys = [pt[1] for pt in polygon]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        if max_x <= min_x or max_y <= min_y:
            return None
        rect = (
            round(min_x, 6),
            round(min_y, 6),
            round(max_x - min_x, 6),
            round(max_y - min_y, 6),
        )
        if rect[2] <= 0 or rect[3] <= 0:
            return None

    x, y, w, h = rect
    if x < 0 or y < 0 or w <= 0 or h <= 0:
        return None
    if (x + w) > 1.0 + _GEOMETRY_EPS or (y + h) > 1.0 + _GEOMETRY_EPS:
        return None

    block_id = block.get("block_id")
    raw_ev_id = block.get("evidence_id")
    if isinstance(block_id, bool) or not isinstance(block_id, (str, int)) or not str(block_id).strip():
        return None
    evidence_id = f"{doc_id}:p{page_number}:b{block_id}"
    if raw_ev_id is not None and str(raw_ev_id).strip() != evidence_id:
        return None

    return {
        "evidence_id": evidence_id,
        "block_id": block_id,
        "x": round(x, 6),
        "y": round(y, 6),
        "width": round(w, 6),
        "height": round(h, 6),
        "polygon": polygon,
    }


def _match_blocks_for_quote(
    quote: str | None,
    blocks: list[dict[str, Any]],
) -> list[tuple[int, dict[str, Any]]]:
    norm_quote = _norm_text(quote)
    if len(norm_quote) < 4:
        return []

    released = [
        (idx, b)
        for idx, b in enumerate(blocks)
        if isinstance(b, dict) and b.get("released") is True and _norm_text(b.get("text"))
    ]
    if not released:
        return []

    # Match only a unique occurrence. Never stitch across a withheld or missing block.
    matches = []
    for pos, (idx, block) in enumerate(released):
        text = _norm_text(block["text"])
        if norm_quote in text:
            if text.count(norm_quote) > 1:
                return []
            matches.append([(idx, block)])
        elif norm_quote.startswith(text + " "):
            for end in range(pos + 1, len(released)):
                j, following = released[end]
                if j != idx + end - pos:
                    break
                text += " " + _norm_text(following["text"])
                if text == norm_quote:
                    matches.append(released[pos:end + 1])
                    break
                if not norm_quote.startswith(text + " "):
                    break
        if len(matches) > 1:
            return []
    return matches[0] if matches else []


def has_inspectable_sources(payload):
    facts = payload.get("clinical_facts")
    return bool(isinstance(facts, list) and facts and all(
        isinstance(fact, dict) and isinstance(fact.get("citations"), list)
        and any(isinstance(c, dict) and c.get("verified") is True and c.get("page_url")
                and c.get("regions") for c in fact["citations"])
        for fact in facts
    ))


def build_masked_image_url(case_id: str, doc_id: str, page_number: int) -> str:
    return f"/api/reviewer/cases/{case_id}/documents/{doc_id}/pages/{page_number}/masked-image/"


def _find_unique_page_for_quote(
    quote: str | None,
    pages_by_num: dict[int, dict[str, Any]],
) -> int | None:
    if not quote:
        return None
    matched_pages = [
        pno
        for pno, pg_info in pages_by_num.items()
        if _match_blocks_for_quote(quote, pg_info.get("text_blocks") or [])
    ]
    return matched_pages[0] if len(matched_pages) == 1 else None


def build_policy_match_payload(
    *,
    case_row: dict[str, Any],
    docs: list[dict[str, Any]],
    team2_output: dict[str, Any],
    team4_output: dict[str, Any] | None = None,
    policy_meta: dict[str, Any] | None = None,
    existing_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    case_id = str(case_row.get("case_id") or "")
    team2_output = team2_output if isinstance(team2_output, dict) else {}
    case_number = str(case_row.get("case_number") or team2_output.get("case_number") or "")

    source_docs = docs if isinstance(docs, list) else []
    existing_payload_data = copy.deepcopy(existing_payload) if isinstance(existing_payload, dict) else {}
    # Omitted facts mean an unavailable read; an explicit list is authoritative, even when empty.
    if isinstance(team2_output.get("clinical_facts"), list):
        for field in ("clinical_facts", "documents", "policy_verification", "team4_confidence",
                      "policy_metadata", "hospital", "evaluation_id", "findings", "documents_index"):
            existing_payload_data.pop(field, None)
    existing_documents = (
        existing_payload_data.get("documents")
        if isinstance(existing_payload_data.get("documents"), list)
        else []
    )
    existing_facts = (
        existing_payload_data.get("clinical_facts")
        if isinstance(existing_payload_data.get("clinical_facts"), list)
        else []
    )

    documents_out: list[dict[str, Any]] = []
    doc_index_by_id: dict[str, dict[str, Any]] = {}
    doc_index_by_key: dict[str, dict[str, Any] | None] = {}

    for d in source_docs:
        if not isinstance(d, dict):
            continue
        doc_id = str(d.get("doc_id") or "").strip()
        file_name = str(d.get("file_name") or "").strip()
        if not doc_id:
            continue
        red = d.get("redacted_ocr_json") if isinstance(d.get("redacted_ocr_json"), dict) else {}
        raw_pages = red.get("pages") if isinstance(red.get("pages"), list) else []

        pages_out: list[dict[str, Any]] = []
        pages_by_num: dict[int, dict[str, Any]] = {}

        seen_pages = set()
        for pg in raw_pages:
            if not isinstance(pg, dict):
                continue
            pno = _page_number_of(pg)
            if pno is None:
                continue

            if pno in seen_pages:
                raise ValueError("Duplicate page number. Reprocess document before publishing.")
            seen_pages.add(pno)

            canonical_width_px = _to_positive_int(pg.get("image_width_px"))
            canonical_height_px = _to_positive_int(pg.get("image_height_px"))
            width_px = _page_dimension(pg, "image_width_px", "width_px")
            height_px = _page_dimension(pg, "image_height_px", "height_px")
            masked_url = (
                build_masked_image_url(case_id, doc_id, pno)
                if _is_page_eligible_for_masked_url(
                    pg,
                    red,
                    width_px=canonical_width_px,
                    height_px=canonical_height_px,
                )
                else None
            )

            page_entry = {
                "page_number": pno,
                "masked_image_url": masked_url,
                "width_px": width_px,
                "height_px": height_px,
            }
            pages_out.append(page_entry)
            pages_by_num[pno] = {
                **page_entry,
                "text_blocks": pg.get("text_blocks") if isinstance(pg.get("text_blocks"), list) else [],
            }

        pages_out.sort(key=lambda p: p["page_number"])
        masked_available = any(bool(p.get("masked_image_url")) for p in pages_out)
        doc_entry = {
            "document_id": doc_id,
            "file_name": file_name,
            "document_type": d.get("document_type") or red.get("doc_category"),
            "page_count": len(pages_out) or None,
            "masked_available": masked_available,
            "pages": pages_out,
        }
        documents_out.append(doc_entry)

        indexed = {
            "doc_id": doc_id,
            "file_name": file_name,
            "pages_by_num": pages_by_num,
        }
        if doc_id in doc_index_by_id:
            raise ValueError("Duplicate document ID. Check the extraction before publishing.")
        doc_index_by_id[doc_id] = indexed
        if file_name:
            doc_key = _document_key(file_name)
            doc_index_by_key[doc_key] = indexed if doc_key not in doc_index_by_key else None

    facts_out: list[dict[str, Any]] = []
    for f_idx, fact in enumerate(team2_output.get("clinical_facts") or [], start=1):
        if not isinstance(fact, dict):
            continue
        fact_id = str(fact.get("fact_id") or f"F-{f_idx:03d}").strip()
        citations_out: list[dict[str, Any]] = []

        for c_idx, cit in enumerate(fact.get("citations") or [], start=1):
            if not isinstance(cit, dict):
                continue
            cit_id = str(cit.get("citation_id") or f"C-{fact_id}-{c_idx:03d}").strip()
            raw_doc_id = str(cit.get("document_id") or cit.get("doc_id") or "").strip()
            raw_file_name = str(cit.get("file_name") or "").strip()
            if raw_doc_id:
                # An explicit document ID is authoritative; never fall back to a filename.
                matched_doc = doc_index_by_id.get(raw_doc_id)
            else:
                matched_doc = (
                    doc_index_by_key.get(_document_key(raw_file_name))
                    if raw_file_name
                    else None
                )

            doc_id = matched_doc["doc_id"] if matched_doc else (raw_doc_id or None)
            file_name = raw_file_name or (matched_doc["file_name"] if matched_doc else None)
            quote = cit.get("quote")

            page_number = _to_positive_int(cit.get("page_number"))
            if page_number is None and matched_doc:
                page_number = _find_unique_page_for_quote(quote, matched_doc["pages_by_num"])

            page_info = (
                matched_doc["pages_by_num"].get(page_number)
                if matched_doc and page_number is not None
                else None
            )

            regions: list[dict[str, Any]] = []
            if page_info and doc_id and page_number is not None:
                matched_blocks = _match_blocks_for_quote(quote, page_info.get("text_blocks") or [])
                for b_idx, blk in matched_blocks:
                    region = _extract_region_from_block(
                        blk,
                        doc_id=doc_id,
                        page_number=page_number,
                        block_index=b_idx,
                        width_px=page_info.get("width_px"),
                        height_px=page_info.get("height_px"),
                    )
                    if region is not None:
                        regions.append(region)
                if len(regions) != len(matched_blocks) or len({r["evidence_id"] for r in regions}) != len(regions):
                    regions = []

            cit_record: dict[str, Any] = {
                "citation_id": cit_id,
                "document_id": doc_id,
                "file_name": file_name,
                "page_number": page_number,
                "page_url": page_info.get("masked_image_url") if page_info else None,
                "quote": quote,
                "regions": regions,
            }
            for check_key in ("verified", "quote_match", "issues", "warnings"):
                if check_key in cit:
                    cit_record[check_key] = cit[check_key]
            citations_out.append(cit_record)

        fact_record: dict[str, Any] = {
            "fact_id": fact_id,
            "category": fact.get("category") or "CLINICAL_FINDING",
            "name": fact.get("name"),
            "event_date": fact.get("event_date"),
            "citations": citations_out,
        }
        quotes = {c["quote"] for c in citations_out if isinstance(c.get("quote"), str) and c["quote"].strip()}
        fact_record["source_text"] = next(iter(quotes)) if len(quotes) == 1 else None
        if fact.get("policy_match") is not None:
            fact_record["policy_match"] = copy.deepcopy(fact["policy_match"])
        facts_out.append(fact_record)

    payload = existing_payload_data
    payload["schema_version"] = "1.0"
    if case_id:
        payload["case_id"] = case_id
    if case_number:
        payload["case_number"] = case_number

    hospital = team2_output.get("hospital")
    if isinstance(hospital, str) and hospital.strip():
        payload["hospital"] = hospital.strip()

    payload["coordinate_system"] = dict(COORDINATE_SYSTEM)

    has_constructed_document_evidence = any(
        isinstance(doc.get("pages"), list) and len(doc["pages"]) > 0
        for doc in documents_out
    )
    if documents_out and has_constructed_document_evidence:
        payload["documents"] = documents_out
    elif existing_documents:
        payload["documents"] = copy.deepcopy(existing_documents)
    else:
        payload["documents"] = documents_out

    if facts_out:
        payload["clinical_facts"] = facts_out
    elif existing_facts:
        payload["clinical_facts"] = copy.deepcopy(existing_facts)
    else:
        payload["clinical_facts"] = facts_out

    pv = team2_output.get("policy_verification")
    if isinstance(pv, dict) and pv:
        payload["policy_verification"] = copy.deepcopy(pv)

    if isinstance(team4_output, dict) and team4_output:
        payload["team4_confidence"] = copy.deepcopy(team4_output)

    if isinstance(policy_meta, dict) and policy_meta.get("available"):
        payload["policy_metadata"] = copy.deepcopy(policy_meta)

    return payload


def upsert_policy_match_result(
    sb,
    *,
    case_row: dict[str, Any],
    docs: list[dict[str, Any]],
    team2_output: dict[str, Any],
    team4_output: dict[str, Any] | None = None,
    policy_meta: dict[str, Any] | None = None,
    evaluation_id: str | None = None,
) -> dict[str, Any]:
    """Idempotently persist or update public.policy_match_results keyed by case_id."""
    case_id = str(case_row.get("case_id") or "").strip()
    if not case_id:
        raise ValueError("case_id is required to persist policy_match_results.")

    existing_rows = (
        sb.table("policy_match_results")
        .select("*")
        .eq("case_id", case_id)
        .execute()
        .data
        or []
    )
    existing = existing_rows[0] if existing_rows else None
    existing_payload = existing.get("match_payload") if isinstance(existing, dict) else None

    payload = build_policy_match_payload(
        case_row=case_row,
        docs=docs,
        team2_output=team2_output,
        team4_output=team4_output,
        policy_meta=policy_meta,
        existing_payload=existing_payload if isinstance(existing_payload, dict) else None,
    )

    if evaluation_id:
        payload["evaluation_id"] = evaluation_id
    overall_status = (team2_output.get("policy_verification") or {}).get("overall_status")
    case_number = str(case_row.get("case_number") or "").strip() or None

    if existing:
        update_fields: dict[str, Any] = {
            "match_payload": payload,
            "updated_at": _now_iso(),
        }
        if case_number:
            update_fields["case_number"] = case_number
        if overall_status:
            update_fields["overall_status"] = overall_status

        updated = (
            sb.table("policy_match_results")
            .update(update_fields)
            .eq("case_id", case_id)
            .execute()
            .data
            or []
        )
        if len(updated) != 1:
            raise RuntimeError("Evidence update not confirmed.")
        return updated[0]

    record: dict[str, Any] = {
        "match_id": str(uuid.uuid4()),
        "case_id": case_id,
        "case_number": case_number,
        "overall_status": overall_status,
        "match_payload": payload,
        "updated_at": _now_iso(),
    }
    inserted = (
        sb.table("policy_match_results")
        .upsert(record, on_conflict="case_id")
        .execute()
        .data
        or []
    )
    if len(inserted) != 1:
        raise RuntimeError("Evidence insert not confirmed.")
    return inserted[0]
