"""Check which required documents / investigations are actually present in a case."""
import json
import re
from datetime import date
from pathlib import Path

CONFIG = json.loads((Path(__file__).parents[1] / "config" / "requirements.json").read_text(encoding="utf-8"))


def classify(file_name, text, doc_category=None):
    """Type of one document. Explicit visual/RFI photo metadata first, then file name, then heading."""
    category = str(doc_category or "").strip().upper()
    name = re.sub(r"[^a-z0-9]+", " ", file_name.lower())
    if category == "PATIENT_PHOTO":
        return "PATIENT_PHOTO"
    if category in {"PHOTO", "TREATMENT_PHOTO"} or "photo" in name:
        if re.search(r"\b(pre|intra|post|before|during|after)\b", name):
            return "TREATMENT_PHOTO"
        if category != "TREATMENT_PHOTO" and re.search(r"\b(patient|portrait)\b", name):
            return "PATIENT_PHOTO"
        return "PHOTO"
    for source in (file_name.lower(), text[:300].lower()):
        s = re.sub(r"[_\-]+", " ", source)
        for kind, pattern in (
                ("CLINICAL_NOTES", r"clinical notes?"),
                ("DISCHARGE_MEDICATIONS", r"discharge medication"),
                ("DISCHARGE_SUMMARY", r"discharge summary"),
                ("OPERATIVE_NOTE", r"operative|surgical procedur|ot note"),
                ("BIOMETRY", r"biometry|a scan|keratometry"),
                ("ANAESTHESIA_RECORD", r"an(a)?esthesia record"),
                ("CONSENT", r"consent"),
                ("ECG", r"\becg\b|electrocardiogra"),
                ("RADIOLOGY", r"x ?ray report|\bmri\b|ct scan|radiology|usg report|\busg\b|ultrasound|\bx ?ray\b"),
                ("LAB_REPORT", r"lab report|haemogram|biochemistry|pathology"),
                ("IOL_STICKER", r"iol sticker|lens sticker|implant sticker|barcode"),
                ("HISTOPATHOLOGY", r"histopath"),
                ("PHOTO", r"photo")):
            if re.search(pattern, s):
                return kind
    return "OTHER"


def parse_date(value):
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b", value or "")
    try:
        if m:
            return date(int(m[3]), int(m[2]), int(m[1]))
        return date.fromisoformat((value or "")[:10])
    except ValueError:
        return None


def _has_result(text, test):
    """A test counts only when a numeric value follows its name (a mere mention does not)."""
    return re.search(rf"(?:{test})[^\n]{{0,15}}\s*\n?\s*:?\s*\d", text, re.I) is not None



EVIDENCE = {
    "discharge_summary": (("DISCHARGE_SUMMARY",), None),
    "clinical_notes": (("DISCHARGE_SUMMARY", "OPERATIVE_NOTE", "CLINICAL_NOTES"), None),
    "operative_note": (("OPERATIVE_NOTE",), None),
    "biometry": (("BIOMETRY",), None),
    "ecg": (("ECG",), None),
    "iol_sticker": (("IOL_STICKER",), None),
    "patient_photo": (("PATIENT_PHOTO",), None),
    "treatment_photos": (("TREATMENT_PHOTO",), None),
    "usg_abdomen": (("RADIOLOGY",), lambda t: re.search(r"ultrasound|\busg\b", t, re.I)),
    "xray": (("RADIOLOGY",), lambda t: re.search(r"x[ -]?ray|radiograph", t, re.I)),
    "implant_sticker": (("IOL_STICKER",), None),
    "consent": (("CONSENT",), None),
    "histopathology": (("HISTOPATHOLOGY",), None),
    "mri": (("RADIOLOGY",), lambda t: re.search(r"\bmri\b", t, re.I)),
    "chest_xray": (("RADIOLOGY",), lambda t: re.search(r"chest", t, re.I)),
    "haemoglobin": (("LAB_REPORT",), lambda t: _has_result(t, r"ha?emoglobin|\bHb\b")),
    "renal_function": (("LAB_REPORT",), lambda t: _has_result(t, "creatinine")),
}


def check_rule(rule, documents, reference_date):
    types, test = EVIDENCE[rule["evidence"]]
    visual = rule["evidence"] in {"patient_photo", "treatment_photos", "iol_sticker", "implant_sticker"}
    found = [d for d in documents if d["type"] in types and (visual or d["text"].strip())
             and (test is None or test(d["text"]))]
    if rule["evidence"] == "treatment_photos" and found:
        stages = set()
        for photo in found:
            tokens = set(re.findall("[a-z]+", photo["file_name"].lower()))
            matches = [i for i, group in enumerate(({"pre", "before"}, {"intra", "during"}, {"post", "after"}))
                       if tokens & group]
            if len(matches) == 1:
                stages.add(matches[0])
        if len(stages) != 3:
            return "NEEDS_REVIEW", found, "photos present but before/during/after not identifiable"
    if not found:
        return "MISSING", [], "no matching document in the case"
    if rule.get("max_age_days"):
        dates = []
        for d in found:
            m = re.search(r"(?:sample collected|collected on|reported on)\s*:?\s*([0-9/\-]+)", d["text"], re.I)
            dates.append(parse_date(m[1]) if m else None)
        known = [x for x in dates if x]
        if not known or not reference_date:
            return "NEEDS_REVIEW", found, "report or treatment date not readable"
        age = (reference_date - max(known)).days
        if age > rule["max_age_days"] or age < 0:
            return "EXPIRED", found, f"report is {age} days before treatment (allowed 0-{rule['max_age_days']})"
    return "PRESENT", found, ""


def verify(package, documents, reference_date, team1_requirements=()):
    rules = [r for r in CONFIG["rules"]
             if "*" in r["applies_to"] or package["package_code"] in r["applies_to"]
             or any(w in package["package_name"].lower() for w in r.get("applies_to_name_contains", []))]
    checklist = []
    for r in rules:
        status, found, note = check_rule(r, documents, reference_date)
        checklist.append({"id": r["id"], "label": r["label"], "stage": r["stage"], "status": status, "note": note,
                          "verification": r["verification"], "source": CONFIG["sources"][r["source"]],
                          "reference": r["ref"], "evidence_documents": [d["file_name"] for d in found]})
    for r in team1_requirements:
        checklist.append({"id": "team1:" + r["name"], "label": r["name"], "stage": "PREAUTH",
                          "status": "NEEDS_REVIEW", "note": r["requirement_text"], "verification": "TEAM1_DB",
                          "source": r["source_document"], "reference": f"page {r['source_page']}",
                          "evidence_documents": []})
    return checklist


def preauth_status(specialties):
    for s in specialties:
        if s in CONFIG["preauth_by_specialty"]:
            return CONFIG["preauth_by_specialty"][s]
    return {"status": "unknown"}
