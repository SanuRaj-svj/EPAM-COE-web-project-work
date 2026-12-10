# Policy Engine — Data Flow and State Transitions

**Status:** Target flow with Phases 5–10 document intake, extraction, normalization, clause drafts, and section-tree detection implemented. Classification, validation, review, publication, and consumer integration remain future work.

The implemented slice stores registered documents in private Supabase Storage,
records metadata in Django's configured database, persists ordered PyMuPDF
page records as JSON, OCRs only empty or low-text pages, analyzes page/block
geometry, and stores table candidates as structured cell grids. OCR text and
confidence are stored separately from native text. The Phase 9–10 structure
analyzer runs as part of the registered-document service; it preserves raw page
and block text, maps normalized text to source offsets, conservatively handles
repeated native-text headers/footers, and builds a page-evidenced section tree.
Its normalized pages, candidates, issues, and hierarchy are stored under the
document's `extraction_result.structure` JSON key. This is candidate data, not
classified or approved policy content.

## 1. End-to-end flow

```mermaid
sequenceDiagram
    actor U as Authorized uploader
    participant API as Django/DRF policy API
    participant APP as Ingestion/application service
    participant FS as Private source storage
    participant Q as Job coordinator
    participant PDF as PDF/layout pipeline
    participant AI as Configured AI provider
    participant VAL as Validation service
    participant REV as Reviewer
    participant DB as Policy repository
    participant C as Downstream consumer

    U->>API: Upload PDF + verified metadata
    API->>APP: Validated request + actor
    APP->>FS: Store immutable source + calculate hash
    APP->>DB: Create Document, PolicyVersion link, Job
    APP-->>U: 202 Accepted + job/document IDs
    Q->>PDF: Process document
    PDF->>PDF: Extract selectable text per page
    opt Sparse/image-only page
        PDF->>PDF: Render page and call configured OCR provider
    end
    PDF->>PDF: Detect layout/tables, map source spans
    PDF->>DB: Store page evidence and structural candidates
    PDF->>AI: Request typed clause/classification/attribute candidates
    AI-->>PDF: Structured candidate output
    PDF->>VAL: Validate schema, evidence, and consistency
    VAL->>DB: Persist candidates, issues, and status
    REV->>API: Review candidate with source evidence
    API->>DB: Append review decision
    DB-->>C: Serve approved versioned clauses only
```

## 2. Processing stages and handoffs

| Stage | Reads | Writes/returns | Gate to next stage |
|---|---|---|---|
| 1. Intake | PDF stream, insurer/product/version metadata, API key | Private source object, SHA-256, document record | File is a PDF within the configured 50 MiB limit; duplicate bytes are rejected. |
| 2. Version association | Verified insurer/product/policy/version metadata | Policy/version/document association with provenance | Unknown fields remain null; conflicting version identity is a conflict, not an overwrite. |
| 3. Page extraction (Phase 6) | Registered PDF in private storage | Ordered native page JSON with text, text blocks, coordinates, method, and per-page status | Every readable page is recorded; empty and low-text pages remain explicit; corrupt PDFs fail explicitly. |
| 4. OCR fallback (Phase 7) | Rendered empty/low-text pages | Separate OCR text, optional confidence, provider status, and safe error code | Reliable native text is not sent to OCR or replaced; failures preserve native evidence and produce an explicit partial status. |
| 5. Layout/tables (Phase 8) | Native page blocks/coordinates and registered PDF | Per-page layout analysis, table headers/rows/cells, fragment bounds, source pages, ambiguity reasons | Candidate cells preserve row/column and page relationships; uncertain headers/layouts remain flagged for review. |
| 6. Normalization (Phase 9) | Ordered page extraction results | Raw/normalized page and block text, source-offset maps, repeated-page-element candidates | Raw wording remains unchanged. Wrapped lines are joined without dropping list/paragraph boundaries; repeated native headers/footers are removed from normalized text only when present on at least 3 eligible pages and at least 80% of eligible native-text pages. Unresolved block offsets are flagged. |
| 7. Section detection (Phase 10) | Normalized text, page/block layout, and document order | Title, section/subsection, definition, annexure, schedule, and numbered clause candidates with a nested tree | Original numbering and source spans are preserved; ambiguous numbering and unresolved parents remain reviewable. Headings split across pages retain evidence from each page. |
| 8. Clause segmentation (Phase 9) | Normalized pages and section candidates | Unclassified clause drafts with exact source spans | Every draft remains review-required; cross-page continuations are flagged. Table rows remain separate evidence. |
| 9. Classification/extraction | Clause + limited neighboring context + schema | Taxonomy and typed attribute candidates | Unknown values stay null; no invented conditions/amounts. |
| 10. Relationship extraction | Clause candidates and document references | Proposed relations with resolution state | Unresolved references do not become confirmed links. |
| 11. Validation | Candidate, source page records, policy version | Validation status and issue records | Only valid candidates proceed to reviewer decision; invalid output is retained as failed evidence if policy requires. |
| 12. Human review | Candidate, original PDF/page evidence, issues | Append-only review event and candidate edits | Authorized human decision required for approval. |
| 13. Publication | Approved version, publication actor | Version published/retired record | No draft/invalid clause appears in default downstream view. |
| 14. Query/consumption | Version/product/date filters, caller identity | Approved clauses, relations, provenance | No silent version fallback; missing/ambiguous selection returns an explicit result. |

## 3. State transition model

Document, job, validation, review, and publication statuses are independent.
The implemented document lifecycle is `REGISTERED -> PROCESSING ->
COMPLETED|PARTIAL|FAILED`; native page statuses are `SUCCESS`, `LOW_TEXT`,
`EMPTY`, and `FAILED`. OCR page statuses are `SUCCESS`, `EMPTY`,
`LOW_CONFIDENCE`, `FAILED`, or `NOT_CONFIGURED`. Provider failures preserve
the native page result and make the document `PARTIAL`.

```text
Document: received -> validating -> stored
                     \-> rejected

Job:      queued -> running -> succeeded
                    |          \-> candidate outputs exist
                    \-> failed (retry only if failure is transient/idempotent)
                    \-> cancelled

Candidate validation: pending -> valid | invalid | needs_review
Human review:          not_reviewed -> in_review -> approved | rejected
Publication:           unpublished -> published -> retired
```

Constraints:

- An extraction job cannot mark a candidate approved or published.
- `approved` requires a successful validation status and a recorded authorized reviewer event.
- Editing an approved clause creates a new candidate/review revision or a new policy version according to the agreed versioning rule; it must not erase the old approved state.
- A new document with conflicting UIN/version metadata enters a conflict/review state.
- Retries use stable job/document IDs and idempotency keys; they must not duplicate sections, clauses, or review events.

## 4. Evidence and provenance propagation

Each source page receives a stable `(document_id, page_number)` identity. Extracted blocks, table cells, section headings, clause spans, and attribute values retain one or more pointers to that identity. When normalization changes whitespace or tokenization, maintain an offset/map back to the original selectable or OCR text.

Every stored derived result should record:

- source document ID and SHA-256;
- policy version ID, if verified;
- page number and text/layout span;
- extraction method (`text`, `ocr`, table/layout);
- extractor/OCR/adapter version;
- AI provider/model and prompt/schema version, where AI was used;
- validation issues and review-event IDs.

Do not treat an OCR excerpt as exact PDF wording. Preserve the rendered page as review evidence when OCR uncertainty or table layout affects meaning.

## 5. Failure and recovery flow

| Failure | Result | Retry/recovery |
|---|---|---|
| Invalid MIME/type, size, encrypted/corrupt PDF | Reject intake with typed error; do not create a completed job | Correct source and submit a new request. |
| Storage/persistence temporarily unavailable | No success response; preserve idempotency key and report retryable failure | Retry same request/job after backoff; verify no duplicate source/version. |
| OCR/provider unavailable | Preserve native text; mark affected pages `FAILED` or `NOT_CONFIGURED` and document `PARTIAL` | Retry transient errors; configuration errors require operator action. |
| Table detection/extraction error | Preserve page extraction and any recovered tables; record a safe table issue and mark processing `PARTIAL` | Retry the table stage or manually inspect the referenced source page. |
| Layout/table uncertainty | Candidate results with review issues; no silent flattening | Reviewer corrects table/structure mapping. |
| LLM timeout/rate limit | Retry bounded transient failures; record provider/model and attempt | Do not retry permanent schema/auth failures automatically. |
| Pydantic/evidence validation failure | Candidate not publishable; retain error and evidence pointer | Correct prompt/schema/adapter or reviewer edits; new extraction attempt is auditable. |
| Reviewer rejection | Keep candidate and decision history; do not publish | New extraction/edit requires a new review event. |
| Version ambiguity | Return conflict/needs-review; no default to “latest” | Resolve using verified source metadata and an authorized actor. |

## 6. Team 2 consumption flow

Team 2 has no current policy-version field or clause contract. If integration is approved, a consumer must supply verified insurer/product/version plus the relevant date or policy identifier. The query service returns only approved clauses and evidence by default. A missing version match returns `VERSION_NOT_FOUND`/`VERSION_AMBIGUOUS`; it must not imply coverage or reuse an unrelated policy version.

Integration mechanism, claim-field mapping, and whether clause results influence package matching or RFI generation remain open decisions.

