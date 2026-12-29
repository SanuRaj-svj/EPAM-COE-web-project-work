# Database Schema (Single-DB Consolidated State — Sprint 4)

All active application tables live in **one** Supabase project: **`AI_Prior_Authorization`** (`vshjpyqzdccdncdrclvf`, `ap-south-1`, Postgres 17). The legacy `sprint-2` project (`rjbllgqudwznitugytdt`) has been consolidated into it and is kept only as a rollback backup until decommissioned.

## 1. Consolidated Core & Team 2/3/4 Tables (`public` & `pii_shield_internal`)

```mermaid
erDiagram
    claims_cases ||--o{ claim_documents : "has"
    claims_cases ||--o| package_matching_records : "matched"
    package_matching_records ||--o{ case_requirements : "requires"
    claims_cases ||--o| rfi_records : "evaluates"
    rfi_records ||--o{ rfi_missing_doc_responses : "tracks"
    claims_cases ||--o{ document_review_tasks : "reviews"
    claim_documents ||--o{ document_review_tasks : "flags"
    claims_cases ||--o{ uploader_processing_jobs : "queues"
    claim_documents ||--o{ uploader_processing_jobs : "processes"
    claims_cases ||--o{ ocr_reprocessing_tracker : "legacy_reocr"
    reviewers ||--o{ reviewer_refresh_tokens : "authenticates"
    reviewers ||--o{ reviewer_invitations : "invites"
    claims_cases ||--o{ uploader_audit_logs : "audits"

    claims_cases {
        uuid case_id PK
        text case_number UK
        text package_code
        text pipeline_stage
        boolean is_master_pii_purged
        jsonb case_audit_summary
    }
    claim_documents {
        uuid doc_id PK
        uuid case_id FK
        enum processing_status
        boolean is_raw_pii_purged
        jsonb redacted_ocr_json
    }
    package_matching_records {
        text case_number PK
        uuid case_id FK, UK
        text package_code
        text match_status
        text completeness_status
        int missing_count
    }
    case_requirements {
        text case_number PK, FK
        text requirement_id PK
        text status
        boolean mandatory
    }
    investigation_review_queue {
        uuid id PK
        text package_code
        text investigation_name
        int source_page
        text review_status
    }
    rfi_records {
        uuid rfi_id PK
        uuid case_id FK, UK
        text matched_package_code
        text rfi_status
        text match_status
    }
```

### Key Views, Triggers & Security
- **`public.v_package_matching_summary`** (`security_invoker = true`): Exposes `stored_missing_count`, `mandatory_missing_count`, `optional_missing_count`, and `total_req_rows` per case to prevent missing-count drift confusion.
- **RLS & grants:** Enabled on all in-scope `public` and `pii_shield_internal` tables; `PUBLIC`, `anon`, and `authenticated` revoked on backend tables (granted to `service_role`). `investigation_review_queue` allows `SELECT` to `authenticated`.
- **Hardened triggers:** `public.set_updated_at()`, `public.purge_raw_pii_on_redaction()`, and `public.purge_master_case_pii()` all run with `SET search_path = ''`.
- **Migration tracking:** `supabase_migrations.schema_migrations` includes Sprint 3 (`20261212135033`–`20261213152347`) and Sprint 4 (`20261226000001`–`20261229000002`).
- **Constraints & retention:** `rfi_records` enforces valid status enums via `chk_rfi_records_rfi_status` and `chk_rfi_records_match_status`; `pg_cron` (`pg_catalog`) runs `sprint4_daily_retention_cleanup` daily at `03:00 UTC` to purge expired/revoked refresh tokens (>7d) and completed/cancelled processing jobs (>30d).
- **Removed / retired:**
  - Dropped: `claim_documents.fhir_bundle_json`, `claim_documents.document_status`, and 9 redundant/unused/`_like` indexes.
  - Legacy `sprint-2` project (`rjbllgqudwznitugytdt`): consolidated and paused as a rollback backup.
  - Still used by Squad 2 (`pii-shield-supabase`): `public.ocr_reprocessing_tracker` (79 pending) and `public.pg_net` (`net.http_post` PII Shield dispatch trigger).

---

## 2. Policy Database Schema (Off-Limits to Sprint 4 DB Optimization)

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
- `policy_clause_embeddings`
- `policy_match_results`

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
