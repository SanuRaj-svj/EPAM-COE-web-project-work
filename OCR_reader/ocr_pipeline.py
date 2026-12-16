import json
import os
import re
import unicodedata
from datetime import date
from pathlib import Path

import cv2
import numpy as np


try:
    load_document_pages              
except NameError:
    def load_document_pages(file_path, output_dir="pages"):
        p = Path(file_path)
        if p.suffix.lower() in {".png", ".jpg", ".jpeg"}:
            return [str(p)]
        if p.suffix.lower() == ".pdf":
            from pdf2image import convert_from_path
            Path(output_dir).mkdir(parents=True, exist_ok=True)
            paths = []
            poppler_path = os.getenv("POPPLER_PATH") or None
            for i, im in enumerate(convert_from_path(str(p), dpi=300, poppler_path=poppler_path), start=1):
                out = Path(output_dir) / f"{p.stem}_page_{i:03d}.png"
                im.save(out, "PNG")
                paths.append(str(out))
            return paths
        raise ValueError(f"Unsupported file type: {p.suffix}")


                       
def check_image_quality(image_path):
    img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return {"quality_pass": False, "sharpness": 0.0, "contrast": 0.0, "brightness": 0.0}

    blurred = cv2.GaussianBlur(img, (3, 3), 0)
    lap = cv2.Laplacian(blurred, cv2.CV_64F)

    abs_lap = np.abs(lap)
    p90 = np.percentile(abs_lap, 90)
    edge_pixels = lap[abs_lap >= p90]
    sharpness = float(edge_pixels.var()) if edge_pixels.size > 0 else float(lap.var())

    contrast = float(img.std())
    brightness = float(img.mean())

    quality_pass = (sharpness >= 25.0) and (contrast >= 8.0) and (35.0 <= brightness <= 252.0)
    return {
        "quality_pass": bool(quality_pass),
        "sharpness": round(sharpness, 3),
        "contrast": round(contrast, 3),
        "brightness": round(brightness, 3),
    }


                                  
def _estimate_skew_angle(gray, max_angle=15.0, work_width=1000):
    h, w = gray.shape
    scale = min(1.0, work_width / w)
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else gray
    _, bw = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    mh, mw = int(bw.shape[0] * 0.03), int(bw.shape[1] * 0.03)
    bw = bw[mh: bw.shape[0] - mh, mw: bw.shape[1] - mw]
    if cv2.countNonZero(bw) < 0.001 * bw.size:
        return 0.0

    sh, sw = bw.shape
    center = (sw / 2.0, sh / 2.0)

    def score(angle):
        M = cv2.getRotationMatrix2D(center, angle, 1.0)
        rot = cv2.warpAffine(bw, M, (sw, sh), flags=cv2.INTER_NEAREST, borderValue=0)
        return np.var(rot.sum(axis=1, dtype=np.float64) / 255.0)

    best = max(np.arange(-max_angle, max_angle + 1e-9, 1.0), key=score)
    fine = np.arange(max(best - 1.0, -max_angle), min(best + 1.0, max_angle) + 1e-9, 0.1)
    return float(max(fine, key=score))


def _rotate(img, angle):
    h, w = img.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _remove_red_stamp(img_bgr, max_coverage=0.35, verbose=True):
    h, w = img_bgr.shape[:2]
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (0, 40, 40), (15, 255, 255)) | cv2.inRange(
        hsv, (165, 40, 40), (180, 255, 255)
    )
    mask = cv2.dilate(mask, np.ones((3, 3), np.uint8), iterations=2)

    coverage = cv2.countNonZero(mask) / float(mask.size)
    if coverage == 0:
        return img_bgr
    if coverage > max_coverage:
        if verbose:
            print(f"[stamp] mask covers {coverage:.0%} of the page -> treated as colour cast, skipped")
        return img_bgr

                                               
    sub = img_bgr[::6, ::6]
    sub_mask = mask[::6, ::6] == 0
    paper = np.median(sub[sub_mask], axis=0) if sub_mask.any() else np.array([255, 255, 255])

                                                                                
    fill = img_bgr.copy()
    fill[mask > 0] = paper.astype(np.uint8)
    scale = 0.25 if max(h, w) > 1600 else 1.0
    small = cv2.resize(fill, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else fill
    k = max(15, (int(max(small.shape[:2]) / 60) | 1))              
    bg_small = cv2.medianBlur(small, k)
    bg = cv2.resize(bg_small, (w, h), interpolation=cv2.INTER_LINEAR) if scale < 1 else bg_small

    out = img_bgr.copy()
    out[mask > 0] = bg[mask > 0]
    if verbose:
        print(f"[stamp] removed red/pink ink from {coverage:.1%} of pixels")
    return out


def remove_red_stamp_and_preprocess(image_path, output_path, verbose=True):
    img = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"Could not read image: {image_path}")

                      
    img = _remove_red_stamp(img, verbose=verbose)

                  
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

                                          
    h, w = gray.shape
    scale = 0.25 if max(h, w) > 1200 else 1.0
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else gray
    k = max(15, min(51, int(min(small.shape) / 12) | 1))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    bg_small = cv2.GaussianBlur(cv2.morphologyEx(small, cv2.MORPH_CLOSE, kernel), (0, 0), k / 4.0)
    bg = cv2.resize(bg_small, (w, h), interpolation=cv2.INTER_LINEAR) if scale < 1 else bg_small
    normalized = cv2.divide(gray, np.maximum(bg, 1), scale=255)

                             
    denoised = cv2.fastNlMeansDenoising(normalized, None, h=10, templateWindowSize=7, searchWindowSize=21)

              
    enhanced = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(denoised)

                                  
    angle = _estimate_skew_angle(enhanced, max_angle=15.0)
    if abs(angle) >= 0.3:
        enhanced = _rotate(enhanced, angle)
    if verbose:
        print(f"[preprocess] {Path(image_path).name}: skew correction {angle:+.1f} deg")

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(output_path), enhanced)
    return str(output_path)


                                            
_CLINICAL_RE = re.compile(
    r"(?<![a-z])(?:diagnos\w*|procedure\w*|rx|tabs?|tablets?|inj|injections?|caps?|capsules?"
    r"|mg|ml|tds|bd|od|admit\w*|admission|discharge\w*|surg\w*)(?![a-z])",
    re.IGNORECASE,
)
_DATE_RE = re.compile(r"(?<!\d)(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})(?!\d)")


def _has_valid_date(text):
    """Day-first (Indian) dates; 2- or 4-digit years; rejects 31/02/2024 etc."""
    for d, m, y in _DATE_RE.findall(text):
        if len(y) not in (2, 4):
            continue
        year = int(y) + 2000 if len(y) == 2 else int(y)
        try:
            if 1900 <= year <= 2100:
                date(year, int(m), int(d))
                return True
        except ValueError:
            continue
    return False


def _is_noisy(text):
    s = "".join(text.split())
    if len(s) <= 1:
        return True
    meaningful = sum(unicodedata.category(c)[0] in "LNM" for c in s)                          
    return meaningful / len(s) < 0.5


_ROUTING_THRESHOLDS = {                                           
    True: (0.90, 0.60),                              
    False: (0.80, 0.50),                    
}


def calibrate_and_route(text, raw_score):
    raw_score = float(raw_score)
    text = text or ""

    has_date_pattern = bool(_DATE_RE.search(text))
    has_clinical_term = bool(_CLINICAL_RE.search(text))
    is_critical = has_clinical_term or has_date_pattern

                                        
    calibrated = raw_score
    if has_clinical_term or _has_valid_date(text):
        calibrated = max(calibrated, min(0.99, calibrated + 0.03))
    if _is_noisy(text):
        calibrated -= 0.08
    calibrated = float(min(1.0, max(0.0, calibrated)))

    auto_t, confirm_t = _ROUTING_THRESHOLDS[is_critical]
    if calibrated >= auto_t:
        routing = "AUTO"
    elif calibrated >= confirm_t:
        routing = "SUGGEST_CONFIRM"
    else:
        routing = "HUMAN_REVIEW"

                                                                           
    if routing == "AUTO":
        verified_status, blocked, downstream_value = "AUTO_ACCEPTED", False, text
    elif routing == "SUGGEST_CONFIRM":
        verified_status, blocked, downstream_value = "PENDING_CONFIRMATION", True, None
    else:
        verified_status, blocked, downstream_value = "UNVERIFIED", True, None

    return {
        "is_critical": is_critical,
        "calibrated_score": round(calibrated, 4),
        "routing_decision": routing,
        "verified_status": verified_status,
        "blocked_downstream": blocked,
        "downstream_value": downstream_value,
    }


                                          
_OCR_ENGINE = None


def get_ocr_engine():
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        from paddleocr import PaddleOCR
        _OCR_ENGINE = PaddleOCR(
            lang=os.getenv("OCR_LANG", "en"),
            device=os.getenv("OCR_DEVICE", "cpu"),
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
        )
    return _OCR_ENGINE


def _get(res, key, default=None):
    try:
        return res[key]
    except (KeyError, TypeError):
        return default


SCHEMA_VERSION = "1.0"
COORDINATE_SYSTEM = {
    "type": "normalized",
    "origin": "top_left",
    "units": "ratio_0_to_1",
    "reference_image": "preprocessed_page_image",
    "geometry": "bounding_box_and_polygon",
}


def _poly_to_list(poly):
    return [[int(round(float(x))), int(round(float(y)))] for x, y in np.asarray(poly).reshape(-1, 2)]


def _clamp01(value):
    return min(1.0, max(0.0, float(value)))


def _normalize_geometry(bounding_box, image_width_px, image_height_px):
    if image_width_px <= 0 or image_height_px <= 0:
        raise ValueError(f"Invalid preprocessed image dimensions: {image_width_px}x{image_height_px}")
    if not bounding_box:
        return {"x": 0.0, "y": 0.0, "width": 0.0, "height": 0.0, "polygon": []}

    polygon = [
        [
            round(_clamp01(pt[0] / image_width_px), 6),
            round(_clamp01(pt[1] / image_height_px), 6),
        ]
        for pt in bounding_box
    ]
    xs = [pt[0] for pt in polygon]
    ys = [pt[1] for pt in polygon]
    x = round(_clamp01(min(xs)), 6)
    y = round(_clamp01(min(ys)), 6)
    width = round(_clamp01(min(1.0 - x, max(xs) - min(xs))), 6)
    height = round(_clamp01(min(1.0 - y, max(ys) - min(ys))), 6)
    return {
        "x": x,
        "y": y,
        "width": width,
        "height": height,
        "polygon": polygon,
    }


def _save_snippet(gray_img, poly_pts, path, pad=6):
    pts = np.asarray(poly_pts)
    h, w = gray_img.shape[:2]
    x0, y0 = max(int(pts[:, 0].min()) - pad, 0), max(int(pts[:, 1].min()) - pad, 0)
    x1, y1 = min(int(pts[:, 0].max()) + pad, w), min(int(pts[:, 1].max()) + pad, h)
    if x1 <= x0 or y1 <= y0:
        return None
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), gray_img[y0:y1, x0:x1])
    return str(path)


def is_photo_document_kind(document_kind):
    return str(document_kind or "").strip().upper() in {"PATIENT_PHOTO", "PHOTO"}


def process_single_page_to_json(
    page_path,
    page_no,
    *,
    doc_id,
    resolved_claim_doc_id,
    clean_dir,
    snippet_dir,
    ocr_engine=None,
    version_tag=None,
    document_kind=None,
):
    is_visual_photo = is_photo_document_kind(document_kind)
    engine = ocr_engine or get_ocr_engine()
    Path(clean_dir).mkdir(parents=True, exist_ok=True)
    Path(snippet_dir).mkdir(parents=True, exist_ok=True)

    quality = check_image_quality(page_path)
    suffix = f"_v{version_tag}" if version_tag is not None else ""
    clean_path = str(Path(clean_dir) / f"{doc_id}_p{page_no}{suffix}_clean.png")
    if is_visual_photo:
        img_color = cv2.imread(str(page_path), cv2.IMREAD_COLOR)
        if img_color is None:
            raise ValueError(f"Could not read image: {page_path}")
        Path(clean_path).parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(clean_path, img_color)
        clean_gray = cv2.cvtColor(img_color, cv2.COLOR_BGR2GRAY)
    else:
        remove_red_stamp_and_preprocess(page_path, clean_path)
        clean_gray = cv2.imread(clean_path, cv2.IMREAD_GRAYSCALE)
        if clean_gray is None:
            raise ValueError(f"Could not read preprocessed image: {clean_path}")
    image_height_px, image_width_px = (int(v) for v in clean_gray.shape[:2])

    blocks = []
    for res in engine.predict(clean_path):
        texts = list(_get(res, "rec_texts", []))
        scores = list(_get(res, "rec_scores", []))
        polys = _get(res, "dt_polys", None)
        if polys is None or len(polys) != len(texts):
            polys = _get(res, "rec_polys", [])

        for text, score, poly in zip(texts, scores, polys):
            if not str(text).strip():
                continue
            block_id = len(blocks) + 1
            routed = calibrate_and_route(str(text), score)

            snippet_path = None
            if routed["routing_decision"] in ("HUMAN_REVIEW", "SUGGEST_CONFIRM"):
                snippet_path = _save_snippet(
                    clean_gray,
                    poly,
                    Path(snippet_dir) / f"{doc_id}_p{page_no}{suffix}_b{block_id}.png",
                )

            bounding_box = _poly_to_list(poly)
            geom = _normalize_geometry(bounding_box, image_width_px, image_height_px)
            evidence_id = f"{resolved_claim_doc_id}:p{page_no}:b{block_id}"

            blocks.append({
                "block_id": block_id,
                "evidence_id": evidence_id,
                "raw_text": str(text),
                "downstream_value": routed["downstream_value"],
                "verified_status": routed["verified_status"],
                "is_critical_field": routed["is_critical"],
                "raw_confidence": round(float(score), 4),
                "calibrated_confidence": routed["calibrated_score"],
                "routing_decision": routed["routing_decision"],
                "blocked_downstream": routed["blocked_downstream"],
                "bounding_box": bounding_box,
                "x": geom["x"],
                "y": geom["y"],
                "width": geom["width"],
                "height": geom["height"],
                "polygon": geom["polygon"],
                "cropped_snippet_path": snippet_path,
            })

    total = len(blocks)
    n_human = sum(b["routing_decision"] == "HUMAN_REVIEW" for b in blocks)
    ratio = (n_human / total) if total else 1.0
    rfi_reasons = []
    if not quality["quality_pass"]:
        rfi_reasons.append("IMAGE_QUALITY_FAIL")
    if not is_visual_photo:
        if total == 0:
            rfi_reasons.append("NO_TEXT_DETECTED")
        elif ratio > 0.40:
            rfi_reasons.append(f"HUMAN_REVIEW_RATIO_{ratio:.2f}_EXCEEDS_0.40")
    page_action = "TRIGGER_PAGE_RFI_RESCAN" if rfi_reasons else "PARTIAL_OR_FULL_EXTRACTION"

    if page_action == "TRIGGER_PAGE_RFI_RESCAN":
        for b in blocks:
            if b["routing_decision"] == "AUTO":
                b["downstream_value"] = None
                b["blocked_downstream"] = True
                b["verified_status"] = "HELD_PAGE_RESCAN"

    return {
        "page_number": page_no,
        "image_width_px": image_width_px,
        "image_height_px": image_height_px,
        "quality_metrics": quality,
        "page_action": page_action,
        "rfi_reasons": rfi_reasons,
        "preprocessed_image_path": clean_path,
        "text_blocks": blocks,
    }


def rebuild_document_ocr_summary(doc_dict):
    pages_out = sorted(doc_dict.get("pages", []), key=lambda p: int(p.get("page_number", 0)))
    doc_dict["pages"] = pages_out

    summary = {"AUTO": 0, "SUGGEST_CONFIRM": 0, "HUMAN_REVIEW": 0}
    held_by_rfi = 0
    safe_lines, raw_lines = [], []

    for page in pages_out:
        is_rfi_page = page.get("page_action") == "TRIGGER_PAGE_RFI_RESCAN"
        for b in page.get("text_blocks", []):
            routing = b.get("routing_decision")
            if routing in summary:
                summary[routing] += 1
            if is_rfi_page and b.get("verified_status") == "HELD_PAGE_RESCAN":
                held_by_rfi += 1
            raw_lines.append(b.get("raw_text", ""))
            if not b.get("blocked_downstream") and b.get("downstream_value"):
                safe_lines.append(str(b["downstream_value"]))

    rfi_pages = sum(p.get("page_action") == "TRIGGER_PAGE_RFI_RESCAN" for p in pages_out)
    if rfi_pages and rfi_pages == len(pages_out):
        status = "RFI_RESCAN_REQUIRED"
    elif rfi_pages:
        status = "PARTIAL_RFI_RESCAN"
    elif any(
        b.get("routing_decision") in {"HUMAN_REVIEW", "SUGGEST_CONFIRM"}
        and not b.get("human_review")
        and sum(ch.isalnum() for ch in str(b.get("raw_text") or "")) >= 2
        for page in pages_out
        for b in page.get("text_blocks", [])
    ):
        status = "PENDING_HUMAN_REVIEW"
    else:
        status = "AUTO_COMPLETE"

    doc_dict["total_pages"] = len(pages_out)
    doc_dict["document_status"] = status
    doc_dict["safe_downstream_text"] = "\n".join(safe_lines)
    doc_dict["full_raw_audit_text"] = "\n".join(raw_lines)
    doc_dict["audit_summary"] = {**summary, "auto_blocks_held_by_page_rfi": held_by_rfi}
    return doc_dict


def replace_pdf_page_bytes(original_pdf_bytes: bytes, page_number: int, replacement_bytes: bytes, replacement_ext: str) -> bytes:
    """Create a non-destructive updated PDF replacing only `page_number` (1-indexed)."""
    import pymupdf as fitz

    src_pdf = fitz.open(stream=original_pdf_bytes, filetype="pdf")
    try:
        total_pages = len(src_pdf)
        if page_number < 1 or page_number > total_pages:
            raise ValueError(f"Page number {page_number} out of range for {total_pages}-page PDF.")

        target_rect = src_pdf[page_number - 1].rect
        ext = replacement_ext.lower().lstrip(".")
        if ext == "pdf":
            rep_pdf = fitz.open(stream=replacement_bytes, filetype="pdf")
            try:
                if len(rep_pdf) != 1:
                    raise ValueError(f"Replacement PDF must contain exactly 1 page (got {len(rep_pdf)}).")
                out_pdf = fitz.open()
                if page_number > 1:
                    out_pdf.insert_pdf(src_pdf, from_page=0, to_page=page_number - 2)
                out_pdf.insert_pdf(rep_pdf, from_page=0, to_page=0)
                if page_number < total_pages:
                    out_pdf.insert_pdf(src_pdf, from_page=page_number, to_page=total_pages - 1)
                data = out_pdf.tobytes()
                out_pdf.close()
                return data
            finally:
                rep_pdf.close()
        else:
            out_pdf = fitz.open()
            if page_number > 1:
                out_pdf.insert_pdf(src_pdf, from_page=0, to_page=page_number - 2)
            new_page = out_pdf.new_page(width=target_rect.width, height=target_rect.height)
            new_page.insert_image(new_page.rect, stream=replacement_bytes, keep_proportion=True)
            if page_number < total_pages:
                out_pdf.insert_pdf(src_pdf, from_page=page_number, to_page=total_pages - 1)
            data = out_pdf.tobytes()
            out_pdf.close()
            return data
    finally:
        src_pdf.close()


def process_document_to_json(
    file_path,
    output_dir="ocr_output",
    ocr_engine=None,
    claim_document_id=None,
    document_kind=None,
):
    engine = ocr_engine or get_ocr_engine()
    out_dir = Path(output_dir)
    snippet_dir = out_dir / "snippets"
    clean_dir = out_dir / "preprocessed"
    for d in (snippet_dir, clean_dir):
        d.mkdir(parents=True, exist_ok=True)

    doc_id = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(file_path).stem)
    resolved_claim_doc_id = str(claim_document_id) if claim_document_id else doc_id
    page_paths = load_document_pages(file_path, out_dir / "pages")

    pages_out = [
        process_single_page_to_json(
            page_path,
            page_no,
            doc_id=doc_id,
            resolved_claim_doc_id=resolved_claim_doc_id,
            clean_dir=clean_dir,
            snippet_dir=snippet_dir,
            ocr_engine=engine,
            document_kind=document_kind,
        )
        for page_no, page_path in enumerate(page_paths, start=1)
    ]

    result = rebuild_document_ocr_summary({
        "schema_version": SCHEMA_VERSION,
        "coordinate_system": dict(COORDINATE_SYSTEM),
        "claim_document_id": resolved_claim_doc_id,
        "document_id": doc_id,
        "source_file": str(file_path),
        "pages": pages_out,
    })

    json_path = out_dir / f"{doc_id}_ocr.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"Saved JSON contract -> {json_path}")
    return result

