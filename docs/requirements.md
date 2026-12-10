# Policy & Clause Intelligence Engine — Requirements

**Status:** Draft for stakeholder review; not yet an agreed baseline  
**Phase:** 1 — Requirement Discovery and System Specification  
**Last updated:** 2026-12-10

## 1. Purpose

Define requirements for an insurer-independent engine that processes health insurance policy wording, identifies and classifies clauses, extracts structured facts with source evidence, validates results, and makes only reviewed information available to downstream consumers.

ICICI Lombard Elevate is the intended first reference product. It is a test input, not a source of insurer-specific rules in the generic engine. A user-supplied wording PDF is now recorded under `sample_data/source_documents/`; its product identity and printed UIN were extracted, but its official origin could not be independently verified because the cited official URL returned HTTP 403. See [system scope](./system_scope.md).

## 2. Existing application context

The repository is a Sprint 1–2 medical-claims workflow. Its current path accepts medical claim PDFs/images, runs OCR, routes uncertain OCR text for human review, masks PII, extracts clinical facts with Gemini, and runs Team 2 package matching before generating an RFI draft.

Relevant existing components:

- Django and Django REST Framework API in `backend/`.
- PyMuPDF page text extraction in `squad3_extractor/pdf_reader.py`.
- PaddleOCR processing and scan-quality/review routing in `OCR_reader/`.
- PyMuPDF, pdfplumber, Pydantic, Gemini, Supabase, and pytest dependencies in the root `requirements.txt`.
- Team 2 package matching and its adapter in `sprint-2-team2/` and `Team-3_M2,M3,M4/services/team2_adapter.py`.
- Supabase/PostgreSQL tables currently focus on claims cases, claim documents, package matching, and RFI output. Django settings currently use local SQLite for Django-managed data.
- Policy document registration and metadata retrieval are implemented in `backend/policy_intelligence/`. The upload API validates PDF MIME/signature/size, hashes and deduplicates files, and stores sources in a dedicated private Supabase bucket.
- `backend/policy_intelligence/pdf_extractor.py` performs native PyMuPDF page extraction. Phase 7 adds `ocr_service.py` and the configurable provider in `ocr_provider.py`; only empty/low-text pages are rendered and sent to OCR. Phase 8 adds coordinate analysis and pdfplumber table extraction; table data, source cells, and ambiguity are stored with the page JSON.
- Phase 9 adds normalization with raw/normalized page and block text, source-offset maps, confidence-gated repeated header/footer removal from normalized text only, and unclassified evidence-linked clause drafts. Phase 10 adds title/section/subsection, definition, annexure, schedule, and nested-clause candidates in an evidence-linked tree. The registered-document service persists these candidate results under `extraction_result.structure`; they are not exposed through a public API.

The existing clinical extraction schemas and Team 2 claim contracts must not be treated as policy clause schemas.

## 3. Goals and principles

1. Process text-based and scanned health-policy PDFs.
2. Keep policy wording and extracted evidence traceable to the original document and page.
3. Use the same generic processing concepts for different insurers and document layouts.
4. Represent missing, ambiguous, or unsupported values as unknown or requiring review; do not infer them.
5. Validate structured outputs before making them available downstream.
6. Preserve document and policy-version history.
7. Keep machine-extracted content unapproved until the required human review is complete.
8. Reuse existing project components when appropriate without coupling policy interpretation to the medical-claim pipeline.

## 4. Functional requirements

### Document intake and extraction

- **FR-01:** Accept policy wording PDFs and associated metadata. Preserve the uploaded source file unchanged.
- **FR-02:** Validate file type and processing limits before extraction; report unsupported, unreadable, encrypted, or empty documents as explicit failures.
- **FR-03:** Extract text per page and retain one-based source page numbers.
- **FR-04:** Route pages that have no usable text layer, or a text layer judged insufficient, to a configurable OCR provider.
- **FR-05:** Retain selectable PDF text and OCR text as distinct evidence sources. Do not silently replace one with the other.
- **FR-06:** Preserve page order and provide page-level evidence to downstream clause processing.
- **FR-07:** Detect and retain table candidates, headers, rows, cell relationships, and page locations. Do not flatten important table structure without recording the source evidence. Phase 8 implements pdfplumber-based candidates with ambiguity flags.
- **FR-08:** Record document-processing status, errors, and extractor/OCR implementation versions.

### Policy structure and clauses

- **FR-09:** Model insurers, products, policy wording lineages, source documents, policy versions, sections, clauses, and clause evidence as distinct concepts.
- **FR-10:** Detect document titles, sections, subsections, definitions, annexures, schedules, numbered/nested clauses, and headings spanning pages; preserve original numbering, parent-child relationships, and source-page evidence.
- **FR-11:** Classify clauses using the taxonomy in [clause_taxonomy.md](./clause_taxonomy.md).
- **FR-12:** Preserve the original clause wording separately from normalized wording, summary, or extracted attributes; every normalized span must map back to its source text or be explicitly flagged as unresolved.
- **FR-13:** Extract only attributes supported by the source, such as a waiting-period duration, amount, percentage, limit basis, condition, or cross-reference. Unknown values remain unknown.
- **FR-14:** Support explicit cross-references between clauses while retaining the source and target evidence.
- **FR-15:** Do not encode insurer/product-specific parsing assumptions in shared extraction logic. Insurer-specific adapters may provide metadata or layout hints through documented interfaces.

### Validation, review, and publication

- **FR-16:** Validate extracted data against typed schemas before persistence or downstream use.
- **FR-17:** Verify every clause has source-document and source-page evidence. Evidence may include page number, text offsets, bounding box, and an exact source excerpt where available.
- **FR-18:** Mark uncertain, conflicting, unsupported, or schema-invalid values for review; do not silently discard them or return success-shaped defaults.
- **FR-19:** Track extraction, validation, review, and approval states separately.
- **FR-20:** Only authorized reviewers may approve or reject extracted clauses. AI output alone must never set an approved state.
- **FR-21:** Preserve reviewer identity, timestamp, decision, and changes made during review.
- **FR-22:** Keep prior policy versions and their extraction/review history. A new source or wording revision must not silently overwrite an approved version.
- **FR-23:** Expose only approved clauses to consumers that require authoritative policy information, unless a consumer is explicitly granted access to draft data for review.

### Downstream use

- **FR-24:** Provide a stable, documented, version-aware read interface for downstream consumers.
- **FR-25:** Require consumers to identify the relevant insurer/product/policy version and applicable date when requesting policy information, once those business inputs are agreed.
- **FR-26:** Make clause provenance and approval state available to downstream consumers.
- **FR-27:** Keep current Team 2 claim matching behavior unchanged until its policy-consumption use case and contract are approved.

## 5. Non-functional requirements

- **NFR-01 — Insurer independence:** Core parsing, validation, and storage must not depend on ICICI-specific field names, numbering, or layout.
- **NFR-02 — Traceability:** Persist source document identity/version, page evidence, extraction component/version, validation outcomes, and review audit events.
- **NFR-03 — Data integrity:** Source files and approved versions are immutable records; corrections create auditable revisions.
- **NFR-04 — Reliability:** Processing failures are explicit, diagnosable, and retryable where safe. Retries must not create duplicate versions or clauses.
- **NFR-05 — Security:** Restrict policy files and extracted data to authenticated, authorized backend access. Keep API keys and storage credentials server-side.
- **NFR-06 — Privacy:** Do not send policy or claim content to external AI/OCR providers unless the provider, data handling, and business authorization are configured and approved.
- **NFR-07 — Validation:** Reject malformed structured outputs and record why they failed. Do not auto-approve or invent missing values.
- **NFR-08 — Maintainability:** Separate ingestion, PDF/OCR, layout/table handling, segmentation, AI orchestration, validation, persistence, review, and APIs.
- **NFR-09 — Testability:** Unit tests must not require live AI credentials, cloud services, or production policy documents. Integration tests must use controlled, clearly identified test inputs.
- **NFR-10 — Observability:** Log processing state, errors, and durations using document/version identifiers; avoid logging secrets or unnecessary policy contents.
- **NFR-11 — Performance and capacity:** Must support configurable limits and scalable/background processing. Specific throughput, latency, file-size, and page-count targets remain unresolved.
- **NFR-12 — Compatibility:** Add policy functionality without changing existing claims/RFI API contracts or Team 2 outputs unless separately agreed.

## 6. Proposed entities

The entity definitions below describe policy-wording records, not an individual customer's insurance contract.

| Entity | Purpose and key relationships |
|---|---|
| **Insurer** | Legal insurer identity and stable internal identifier. Has one or more products. |
| **Product** | Insurer's marketed health-insurance product, identified by insurer plus a stable product identifier. May have multiple policy wording lineages or variants. |
| **Policy** | Catalog entry for a policy wording lineage or contract form associated with a product. It is not a policyholder's personal policy instance. |
| **PolicyVersion** | A particular wording revision for a policy, with source/effective dates and identifiers such as UIN when verified. Has one or more source documents. |
| **Document** | Immutable uploaded source file and metadata: filename, content type, size, checksum, storage reference, source status, and ingestion status. |
| **Section** | A numbered or titled unit in a version's document structure. Supports parent/child hierarchy and page spans. |
| **Clause** | A logical policy statement linked to a version and section. Holds original wording, category, structured attributes, status, and extraction provenance. |
| **ClauseEvidence** | Page-level source evidence for a clause, including page number and, where available, exact excerpt, offsets, bounding box, and extraction method. A clause may have multiple evidence records. |
| **ReviewEvent** | Append-only record of reviewer, decision, timestamp, and edits or reasons, linked to the affected version/clause. |

Identifiers, cardinalities, nullable fields, and effective-date rules must be confirmed before database design.

## 7. Document ingestion workflow

1. Receive an original policy PDF and available metadata; record the source and a content hash.
2. Validate file type, size, readability, and page count. Store the source privately.
3. Create a document-processing record and retain all user-supplied metadata with its source.
4. Extract selectable text page-by-page. Render and OCR pages with absent or insufficient text using the configured provider.
5. Store selectable and OCR text separately with page numbers and extraction-method metadata.
6. Detect layout, tables, headings, and section boundaries without altering the source evidence.
7. Segment policy wording into candidate clauses and assign taxonomy labels.
8. Extract structured attributes and cross-references into schema-validated data.
9. Run evidence and consistency validation; route uncertain or unsupported results to human review.
10. Record reviewer decisions. Publish only approved results for downstream access.
11. Preserve the source, processing metadata, review history, and prior versions for audit and comparison.

Phases 5–10 implement source registration, native page extraction, configurable OCR fallback, layout/table extraction, and persisted JSON candidate section/clause structure. Clause classification, attribute extraction, relationship extraction, validation, relational clause/version history, human review, publication, and downstream APIs remain future work.

## 8. Proposed input and output contracts

### Current policy extraction inputs

The registration API accepts one multipart PDF plus insurer/product names and optional policy version/effective dates. The extraction service accepts a registered document ID and reads the PDF from private Supabase Storage. `extract_pdf_pages` accepts PDF bytes and a document UUID and performs native extraction; the service then invokes OCR for empty or low-text pages, analyzes layout/tables, and calls `analyze_policy_structure`. The service persists normalized pages, source-offset maps, section candidates, a typed section tree, clause drafts, and review issues under `extraction_result.structure`. It does not call an AI provider or classify/approve clauses.

### Future intake metadata

The following is a field inventory, not an approved API contract:

```json
{
  "insurer_id": "<verified insurer identifier or null>",
  "product_id": "<verified product identifier or null>",
  "policy_id": "<policy wording lineage identifier or null>",
  "version_label": "<source-provided label or null>",
  "effective_from": "<verified date or null>",
  "effective_to": "<verified date or null>",
  "source_document": "<PDF upload>"
}
```

Unknown metadata must remain unknown; it must not be guessed from filename or AI output without evidence and review.

### Existing OCR-capable processor output

The separate OCR-capable processor returns a source filename and page records containing page number, extraction method, selectable text, and optional OCR text. Its `page_count`, `page.text`, and `combined_text` are convenience properties.

### Phase 6–7 page-extraction output

The extraction service stores ordered page records on the registered
document. Every page includes its one-based page number, native `PDF_TEXT`,
selectable text, text blocks with bounding boxes, and a native `SUCCESS`,
`LOW_TEXT`, `EMPTY`, or `FAILED` status. Pages sent to OCR additionally carry
separate OCR text, optional confidence, OCR status, and an error code if needed.
See [ocr_pipeline.md](./ocr_pipeline.md) for the provider and status contract.

### Phase 8 layout and table output

The same stored extraction JSON includes a `layout` object with per-page
dimensions, text-block counts, coordinate-order observations, and ambiguity
flags. It also includes `tables`, a list of table records with a stable
document-local ID, first/source page numbers, headers, data rows, cell matrices
with page numbers and PDF-point bounding boxes (top-left origin), and ambiguity reasons. A separate
`table_extraction` object records processing status and sanitized issues.
Candidate detection is not semantic verification; uncertain layouts and
multi-row headers remain flagged for review.

```json
{
  "source_filename": "<original filename>",
  "pages": [
    {
      "page_number": 1,
      "extraction_method": "text",
      "selectable_text": "<source text layer>",
      "ocr_text": null
    }
  ]
}
```

### Future clause output

The following is a proposed shape only; it is not the final schema:

```json
{
  "policy_version_id": "<stable version identifier>",
  "clauses": [
    {
      "clause_id": "<stable identifier>",
      "section_path": ["<section identifier>"],
      "category": "<approved taxonomy value>",
      "original_text": "<verbatim source wording>",
      "attributes": {},
      "evidence": [
        {
          "document_id": "<source document identifier>",
          "page_number": 1,
          "source_excerpt": "<verbatim excerpt>"
        }
      ],
      "validation_status": "<status>",
      "review_status": "<status>"
    }
  ]
}
```

No sample policy conditions or amounts are included; these require an authoritative source document.

## 9. Team 2 consumption requirements

### Current state

Team 2 is a claims-side NHA package matching and medical-document verification engine. It consumes completed claim cases, a clinical/FHIR bundle, and masked OCR text for claim documents. It returns case/package matching and completeness data; its current adapter validates that output before RFI generation. It does **not** currently consume health-policy wording or extracted policy clauses.

### Proposed future boundary

If Team 2 is to use this engine, it should read only validated and approved clause records, selected for the correct insurer, product, policy version, and applicable date. The result should carry clause identifiers, source-page evidence, version identity, and approval state. Team 2 must not treat a draft clause, unverified AI extraction, or missing policy data as a confirmed coverage decision. The policy engine must not change current Team 2 claim matching or RFI behavior as a side effect.

Whether this boundary is a Python interface, read-only API, or shared database view is unresolved. The current Team 2 case schema does not establish a reliable insurer/product/policy-version reference.

## 10. Security, traceability, and validation

- Use private storage for original policy files and server-side credentials only.
- Enforce authentication and role-based authorization for upload, review, approval, and downstream access.
- Record file checksum, source metadata, policy version, extraction versions, and page-level evidence.
- Keep original wording immutable; store OCR/normalized text separately.
- Validate Pydantic/schema data before persistence and before sharing with downstream systems.
- Validate that evidence refers to an existing page in the recorded source document.
- Require human review for uncertain extraction, conflicting sources, and all publication/approval decisions.
- Audit review actions and never delete or overwrite prior approved history silently.
- Avoid logging full documents, secrets, or unnecessary personal data.

## 11. Unresolved requirements

See [system_scope.md](./system_scope.md) for the consolidated decision register. These items prevent this draft from being considered an agreed specification:

1. Official first-reference policy PDF, annexures, verified UIN/version, and effective dates.
2. Team 2 policy use case, required claim fields, and approved integration mechanism.
3. Database/schema ownership, primary Supabase project, and retention policy.
4. Whether clauses can have multiple categories and the precise per-category attribute schemas.
5. Supported languages, translation policy, OCR provider, confidence thresholds, and table extraction requirements.
6. Reviewer roles, approval permissions, and version activation/retirement rules.
7. File/page limits, latency/throughput objectives, recovery objectives, and retention periods.

