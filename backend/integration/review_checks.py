"""Validation at the clinical bundle -> integrated reviewer boundary."""
from datetime import date


def input_problem(row, docs, document_key):
    bundle = row.get("master_fhir_bundle_json")
    if not isinstance(bundle, dict):
        return "Clinical extraction is unavailable."
    for key in ("case_id", "case_number"):
        if bundle.get(key) is not None and str(bundle[key]) != str(row.get(key)):
            return f"Clinical bundle {key} does not match the selected claim."
    dates = []
    for key in ("admission_date", "discharge_date"):
        if row.get(key) and bundle.get(key) and str(row[key]) != str(bundle[key]):
            return f"Conflicting {key} in claim and clinical bundle."
        value = row.get(key) or bundle.get(key)
        try:
            dates.append(date.fromisoformat(str(value)) if value is not None else None)
        except ValueError:
            return f"Invalid {key}."
    if all(dates) and dates[0] > dates[1]:
        return "Discharge precedes admission."
    names = {}
    ids = set()
    for doc in docs:
        if doc.get("case_id") and str(doc["case_id"]) != str(row.get("case_id")):
            return "Document belongs to another case."
        if not isinstance(doc.get("file_name"), str):
            return "Missing document name."
        name = document_key(doc["file_name"])
        did = str(doc.get("doc_id") or "")
        if not name or not did or name in names or did in ids:
            return "Missing or ambiguous document identity."
        names[name] = did
        ids.add(did)
    items = bundle.get("documents", [])
    if not isinstance(items, list):
        return "Invalid bundle documents."
    for doc in items:
        if not isinstance(doc, dict) or not isinstance(doc.get("file_name"), str) or (
                names.get(document_key(doc["file_name"])) != str(doc.get("doc_id") or "")):
            return "Clinical source documents have changed. Repeat extraction."
    for key in ("diagnoses", "procedures"):
        facts = bundle.get(key, [])
        if not isinstance(facts, list):
            return f"Invalid {key}: expected a list."
        for f in facts:
            if not isinstance(f, dict) or not isinstance(f.get("name"), str) or not f["name"].strip():
                return f"Invalid entry in {key}."
            sources = f.get("source_documents", [])
            if not isinstance(sources, list) or not all(isinstance(n, str) for n in sources):
                return f"Invalid source documents in {key}."
            refs = f.get("sources") or []
            if refs and (not isinstance(refs, list) or any(
                not isinstance(r, dict) or r.get("file_name") not in sources or
                names.get(document_key(r["file_name"])) != r.get("document_id") for r in refs
            ) or f.get("source_text") not in [r.get("quote") for r in refs]):
                return f"Inconsistent source quotation or document ID in {key}."
            if f.get("event_date") is not None:
                try:
                    date.fromisoformat(str(f["event_date"]))
                except ValueError:
                    return f"Invalid event date in {key}."
    return None


def score_blockers(output):
    pv = output["policy_verification"]
    flags = set()
    if not pv.get("approved_clauses_used"):
        flags.add("NO_APPROVED_POLICY_CLAUSES")
    if not output.get("clinical_facts") or pv.get("overall_status") == "INSUFFICIENT_PATIENT_EVIDENCE":
        flags.add("INSUFFICIENT_PATIENT_EVIDENCE")
    for fact in output.get("clinical_facts", []):
        cites = fact.get("citations") or []
        if not cites or any(c.get("verified") is not True or c.get("quote_match") != "exact"
                            or c.get("issues") for c in cites):
            flags.add("CITATION_REQUIRES_VERIFICATION")
    return sorted(flags)


def blocked_result(output, flags):
    # Do not leave a positive policy verdict beside an unavailable score.
    pv = output["policy_verification"]
    if pv.get("overall_status") == "SUPPORTS_COVERAGE":
        pv["overall_status"] = "NEEDS_REVIEW"
    return output, {"admissibility_confidence_score": None, "flags": flags,
                    "calculation_method": "BLOCKED"}, "Review blocked: " + ", ".join(flags)


def review_revision(row, docs, clauses, identity):
    """Hash only evaluation inputs, not job timestamps or reviewer decisions."""
    import hashlib
    import json

    audit = row.get("case_audit_summary") or {}
    package = audit.get("sprint2_team2") or {}
    fields = ("case_id", "case_number", "admission_date", "discharge_date", "master_fhir_bundle_json")
    doc_fields = ("doc_id", "case_id", "file_name", "document_type", "processing_status",
                  "document_status", "redacted_ocr_json")
    data = [1, [row.get(k) for k in fields], audit.get("case_context"), package.get("output"),
            [[d.get(k) for k in doc_fields] for d in sorted(docs, key=lambda d: str(d.get("doc_id")))],
            identity, clauses]
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def supersede_decision(audit):
    previous = audit.pop("reviewer_decision", None)
    if previous:
        audit["reviewer_decision_history"] = [*(audit.get("reviewer_decision_history") or []), previous]


def consistent_payload(row, snapshot, revision):
    audit = row.get("case_audit_summary") or {}
    payload = snapshot.get("match_payload")
    if not isinstance(payload, dict) or not revision:
        return False
    if not all(row.get(k) and str(row[k]) == str(snapshot.get(k)) == str(payload.get(k))
               for k in ("case_id", "case_number")):
        return False
    return (revision == audit.get("sprint3_revision") == payload.get("evaluation_id")
            and payload.get("team4_confidence") == audit.get("sprint3_team4")
            and payload.get("policy_verification") == (audit.get("sprint3_team2") or {}).get("policy_verification"))
