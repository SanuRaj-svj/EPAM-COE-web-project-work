# Policy Database Schema

Phase 17 persists policy extraction into normalized relational entities.

## Core entities

- `policy_insurers`
- `policy_insurance_products`
- `policy_versions`
- `policy_documents`
- `policy_document_pages`
- `policy_sections`
- `policy_clauses`
- `policy_clause_evidence`
- `policy_clause_attributes`
- `policy_clause_relationships`
- `policy_extraction_jobs`
- `policy_review_history`
- `policy_clause_reviews`
- `policy_clause_review_audits`

## Integrity behavior

- Insurers and products are deduplicated by normalized database keys.
- A policy version is linked to one source document and is protected from
  destructive updates.
- Page and clause candidates are unique per document.
- Clauses retain exact text, normalized text and source-page evidence.
- Relationships retain source and optional resolved target clause IDs.
- Extraction jobs are unique per document and attempt.
- Completed persistence is idempotent.
- Persisted clauses are protected from a second overwrite operation.
