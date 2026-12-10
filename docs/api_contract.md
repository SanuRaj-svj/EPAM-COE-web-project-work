# Policy Engine — API Contract Proposal

**Status:** Phase 3 proposal with Phase 5 registration and Phase 6–10 internal document processing implemented.  
**Base path proposal:** `/api/policy/v1/`  
Existing claims/RFI endpoints and contracts remain unchanged.

The implemented Phase 5 endpoint registers a source PDF synchronously. The
internal extraction service performs Phase 6 native page extraction, Phase 7
OCR only for empty or low-text pages, Phase 8 layout/table analysis, and Phase
9–10 normalization and structure detection. OCR text and confidence remain
separate from native text. Structured tables and the normalized,
evidence-linked section/clause candidates are persisted with the extraction
JSON. There is no public extraction endpoint or background worker. Clause
classification, insurer/product IDs, and role-based authorization remain
future work.

## 1. API conventions

- JSON request/response bodies; PDF upload uses `multipart/form-data`.
- All dates use ISO 8601 (`YYYY-MM-DD`); timestamps use RFC 3339 with timezone.
- IDs are opaque UUIDs. Page numbers are one-based PDF page numbers.
- Every result identifies the document and policy version it came from.
- List endpoints paginate; default sort is stable by source page then clause ID.
- Approved clauses are the default read view. Draft/review data requires an authorized reviewer/admin role and is audit logged.
- Version selection is explicit. No API silently falls back to a newer, older, or “latest” policy version.
- The Phase 5 registration endpoint deduplicates by SHA-256; a separate
  idempotency key is reserved for future job creation.
- Phase 5 upload and metadata retrieval use the existing shared `X-API-Key`.
  This does not provide reviewer-level identity or role-based authorization.

## 2. Proposed endpoints

### Upload and register a source PDF (Phase 5)

`POST /api/policy/v1/documents/`

`multipart/form-data` fields:

- `file`: one policy PDF.
- `insurer_name`: required insurer name.
- `product_name`: required product name.
- `policy_version`: optional version label.
- `effective_from`, `effective_to`: optional ISO dates.

The endpoint requires the existing `X-API-Key` header. It accepts PDF MIME
types (or `application/octet-stream` when the PDF signature is valid), checks
the `%PDF-` signature, and enforces the configured maximum upload size (50 MiB
by default). Original bytes are stored in the dedicated private
`policy-documents` Supabase bucket. SHA-256 deduplication is global: identical
bytes return `409 DUPLICATE_DOCUMENT` with the existing document ID.

Response: `201 Created`. The returned `document` contains a UUID, supplied
metadata, SHA-256, file size, timestamps, and `REGISTERED` status. It never
contains the storage key or a public download URL.

```json
{
  "success": true,
  "document": {
    "document_id": "<uuid>",
    "insurer_name": "Example insurer",
    "product_name": "Example health product",
    "policy_version": "",
    "effective_from": null,
    "effective_to": null,
    "original_filename": "policy.pdf",
    "content_type": "application/pdf",
    "file_size_bytes": 12345,
    "sha256": "<hex digest>",
    "status": "REGISTERED",
    "created_at": "<timestamp>",
    "updated_at": "<timestamp>"
  },
  "metadata_url": "/api/policy/v1/documents/<uuid>/"
}
```

### Retrieve registered document metadata (Phase 5)

`GET /api/policy/v1/documents/{document_id}/`

Requires `X-API-Key`. Returns the same metadata fields as the upload response.
It does not download the source PDF or expose storage details.

### Page extraction, OCR, layout, tables, and structure (Phases 6–10 service)

The internal `extract_registered_document(document_id)` service loads the
registered PDF from private storage, extracts native text per page, and sends
only empty/low-text pages through the configured OCR provider. Ordered native
and OCR evidence are stored separately in the document's `extraction_result`
JSON field. Page records retain their `PDF_TEXT` method and native
`SUCCESS`, `LOW_TEXT`, `EMPTY`, or `FAILED` status, with optional OCR text,
confidence, and OCR status. Layout analysis records page dimensions, text
block counts/coordinates, and ambiguity observations. Detected tables are
stored as structured header/row data with per-cell coordinates, source page
references, and ambiguity reasons; repeated-header tables are joined across
adjacent pages only when boundary and header checks pass. The service also
normalizes the extracted pages and builds evidence-linked section/clause
candidates. Raw/normalized page data, offset maps, section candidates, clause
drafts, issues, and the hierarchy are persisted under
`extraction_result.structure`. Clause candidates remain unclassified and
review-required. Document status becomes `COMPLETED`, `PARTIAL`, or `FAILED`.
There is no public extraction trigger or result-retrieval endpoint.

### Get processing status (future)

`GET /api/policy/v1/jobs/{job_id}`

Will return job/document IDs, independent document/job/validation/review
statuses, progress stage, timestamps, and a sanitized error object when failed.
Background processing is not implemented in Phase 5.

### Get version structure

`GET /api/policy/v1/policy-versions/{version_id}/structure`

Returns verified version metadata, document IDs, section tree, page spans, table candidates, and unresolved structure issues. Access to an unpublished version is role-restricted.

### List/query clauses

`GET /api/policy/v1/clauses`

Supported query parameters:

- `policy_version_id` (required unless exact product/date resolution is later approved);
- `category` (optional taxonomy value);
- `review_status` (defaults to `approved`; other values require reviewer authorization);
- `section_id`, `page`, `q`, `page_size`, `cursor`.

A result contains original clause text only for authorized callers; all responses include clause ID, category, version ID, source page evidence, validation/review/publication state, and pagination cursor. The exact full-text search behavior remains open.

### Get a clause with provenance

`GET /api/policy/v1/clauses/{clause_id}`

Returns the clause, typed attributes, related clauses, source page pointers, extractor/provider provenance, and permitted source evidence. Draft access is permission-gated.

### Submit a review decision

`POST /api/policy/v1/clauses/{clause_id}/review`

```json
{
  "decision": "approve",
  "reason": "<optional reviewer rationale>",
  "replacement_text": null
}
```

`reviewer_id` is derived from the authenticated principal, not trusted from the body. `edit` requires replacement content and an audit reason. The service appends a review event and checks validation and authorization before allowing approval.

### Search approved clauses

`GET /api/policy/v1/search?policy_version_id={uuid}&q={query}`

Search is restricted to the selected approved version by default. Search ranking, index technology, and whether semantic search is needed remain open.

## 3. Response and error envelopes

Success responses use endpoint-specific JSON objects. Errors use:

```json
{
  "error": {
    "code": "PDF_INVALID",
    "message": "The uploaded file could not be processed as a valid PDF.",
    "request_id": "<uuid>",
    "retryable": false,
    "details": {
      "document_id": "<uuid>"
    }
  }
}
```

`details` must be sanitized; stack traces, secrets, provider credentials, and full source documents are never returned.

## 4. HTTP status mapping

| Status | Meaning |
|---:|---|
| `200` | Read/query/review status succeeded. |
| `201` | A review event was recorded, if synchronous review writes are adopted. |
| `201` | Source document stored and registered. |
| `202` | Reserved for future asynchronous processing. |
| `400` | Malformed request or invalid metadata shape. |
| `401` / `403` | Missing authentication / authenticated actor lacks permission. |
| `404` | Document, job, version, or clause not found or not visible to caller. |
| `409` | Idempotency conflict, version identity conflict, invalid state transition, or conflicting concurrent review. |
| `413` | File exceeds configured upload limit. |
| `415` | Unsupported content type or non-PDF upload. |
| `422` | PDF/schema/evidence validation failure that cannot be accepted as a candidate. |
| `429` | Caller or provider rate limit. |
| `503` | Storage, database, OCR, or configured AI provider unavailable. |
| `500` | Unexpected server failure with a request ID; no internal details leaked. |

Per-provider retry policies and upload limits must be set from operational requirements before implementation.

## 5. API safety and authorization

- Uploader can create documents and view their permitted job status.
- Reviewer can view candidate evidence and submit review decisions.
- Approver/publisher permissions are explicitly assigned; the service checks separation-of-duty rules if required.
- Downstream consumer can query published/approved clauses only.
- Administrator can manage provider configuration and source metadata, but all state changes are audited.
- The final authentication method, role source, reviewer identity rules, and audit retention are open design decisions.

## 6. Team 2 compatibility

The existing Team 2 and RFI API payloads remain unchanged. A future Team 2 integration should query a specific policy version and relevant date and receive approved clauses with provenance. No contract is established until Team 2 confirms the claim-side identifiers and intended use case.

## 7. API versioning and compatibility

`/v1/` is a proposed route namespace. Changes to required fields, status semantics, category identifiers, evidence shape, or review transitions require a compatible versioning decision. Schema examples in this document are design placeholders, not approved implementation payloads.

