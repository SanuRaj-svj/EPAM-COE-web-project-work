-- ============================================================================
-- Sprint 4 (In-Scope Only): Security, Constraints, Redundancy & Index Cleanup
-- Target Supabase Project: vshjpyqzdccdncdrclvf (AI_Prior_Authorization)
--
-- Scope guarantee: Touches ZERO of the 16 excluded policy_* tables
--   (policy_clause_attributes, policy_clause_embeddings, policy_clause_evidence,
--    policy_clause_relationships, policy_clause_review_audits,
--    policy_clause_reviews, policy_clauses, policy_document_pages,
--    policy_documents, policy_extraction_jobs, policy_insurance_products,
--    policy_insurers, policy_match_results, policy_review_history,
--    policy_sections, policy_versions),
-- nor v_policy_clauses_for_matching or match_policy_clauses_semantic.
--
-- Prerequisite: Run 20261226000001_sprint4_in_scope_data_cleanup.sql first.
-- Status: Drafted for review — NOT YET APPLIED to live database.
-- ============================================================================

BEGIN;

-- ----------------------------------------------------------------------------
-- 1. Security / RLS Lockdown (in-scope exposed tables only)
--    All frontend reads/writes to these tables go through Django (service_role),
--    which bypasses RLS. The only direct browser Supabase read is
--    public.policy_match_results (untouched here).
-- ----------------------------------------------------------------------------
ALTER TABLE public.claims_cases ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.claim_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.rfi_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.uploader_processing_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.django_migrations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.django_content_type ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE
  public.claims_cases,
  public.claim_documents,
  public.rfi_records,
  public.uploader_processing_jobs,
  public.django_migrations,
  public.django_content_type
FROM PUBLIC, anon, authenticated;

GRANT USAGE ON SCHEMA public TO service_role;
GRANT ALL ON TABLE
  public.claims_cases,
  public.claim_documents,
  public.rfi_records,
  public.uploader_processing_jobs
TO service_role;

-- ----------------------------------------------------------------------------
-- 2. Harden PII purge trigger functions (fixed search_path, schema-qualified,
--    avoid redundant child row writes, revoke public EXECUTE)
-- ----------------------------------------------------------------------------
REVOKE EXECUTE ON FUNCTION public.purge_raw_pii_on_redaction() FROM PUBLIC, anon, authenticated;
REVOKE EXECUTE ON FUNCTION public.purge_master_case_pii() FROM PUBLIC, anon, authenticated;

CREATE OR REPLACE FUNCTION public.purge_raw_pii_on_redaction()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
  IF NEW.processing_status = 'PENDING_FHIR' AND NEW.redacted_ocr_json IS NOT NULL THEN
    NEW.raw_ocr_json := NULL;
    NEW.is_raw_pii_purged := TRUE;
    NEW.pii_completed_at := pg_catalog.now();
  END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION public.purge_master_case_pii()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
  IF NEW.pipeline_stage = 'PENDING_FHIR' AND NEW.sanitized_master_bundle_json IS NOT NULL THEN
    NEW.master_ocr_bundle_json := NULL;
    NEW.is_master_pii_purged := TRUE;
    NEW.updated_at := pg_catalog.now();
    UPDATE public.claim_documents
       SET raw_ocr_json = NULL,
           is_raw_pii_purged = TRUE
     WHERE case_id = NEW.case_id
       AND (raw_ocr_json IS NOT NULL OR is_raw_pii_purged = FALSE);
  END IF;
  RETURN NEW;
END;
$$;

-- ----------------------------------------------------------------------------
-- 3. Shared updated_at trigger for in-scope mutable tables
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
  NEW.updated_at := pg_catalog.now();
  RETURN NEW;
END;
$$;

DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'claims_cases',
    'rfi_records',
    'rfi_missing_doc_responses',
    'reviewers',
    'reviewer_invitations',
    'uploader_processing_jobs'
  ] LOOP
    EXECUTE format('DROP TRIGGER IF EXISTS trg_%I_updated_at ON public.%I', t, t);
    EXECUTE format(
      'CREATE TRIGGER trg_%I_updated_at BEFORE UPDATE ON public.%I FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()',
      t, t
    );
  END LOOP;
END;
$$;

-- ----------------------------------------------------------------------------
-- 4. Data consistency: Foreign Keys & CHECK constraints
-- ----------------------------------------------------------------------------
-- Missing FK on rfi_records.case_id (0 orphans verified live)
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
     WHERE conname = 'rfi_records_case_id_fkey'
       AND conrelid = 'public.rfi_records'::regclass
  ) THEN
    ALTER TABLE public.rfi_records
      ADD CONSTRAINT rfi_records_case_id_fkey
      FOREIGN KEY (case_id) REFERENCES public.claims_cases(case_id) ON DELETE CASCADE;
  END IF;
END;
$$;

-- Missing FKs & CHECKs on uploader_processing_jobs (0 rows verified live)
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uploader_processing_jobs_case_id_fkey') THEN
    ALTER TABLE public.uploader_processing_jobs
      ADD CONSTRAINT uploader_processing_jobs_case_id_fkey
      FOREIGN KEY (case_id) REFERENCES public.claims_cases(case_id) ON DELETE CASCADE;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uploader_processing_jobs_doc_id_fkey') THEN
    ALTER TABLE public.uploader_processing_jobs
      ADD CONSTRAINT uploader_processing_jobs_doc_id_fkey
      FOREIGN KEY (doc_id) REFERENCES public.claim_documents(doc_id) ON DELETE CASCADE;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uploader_processing_jobs_actor_id_fkey') THEN
    ALTER TABLE public.uploader_processing_jobs
      ADD CONSTRAINT uploader_processing_jobs_actor_id_fkey
      FOREIGN KEY (actor_id) REFERENCES public.reviewers(reviewer_id) ON DELETE SET NULL;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uploader_processing_jobs_rfi_item_id_fkey') THEN
    ALTER TABLE public.uploader_processing_jobs
      ADD CONSTRAINT uploader_processing_jobs_rfi_item_id_fkey
      FOREIGN KEY (rfi_item_id) REFERENCES public.rfi_missing_doc_responses(item_id) ON DELETE SET NULL;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_upj_status') THEN
    ALTER TABLE public.uploader_processing_jobs
      ADD CONSTRAINT chk_upj_status
      CHECK (status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_upj_job_type') THEN
    ALTER TABLE public.uploader_processing_jobs
      ADD CONSTRAINT chk_upj_job_type
      CHECK (job_type IN (
        'DOCUMENT_OCR',
        'PAGE_REPROCESS',
        'DOCUMENT_REPLACEMENT',
        'CASE_PII',
        'CASE_EXTRACTION',
        'CASE_PACKAGE_MATCHING',
        'CASE_RFI_EVALUATION'
      ));
  END IF;
END;
$$;

-- PII purge consistency & date sanity checks
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_doc_pii_purge_consistent') THEN
    ALTER TABLE public.claim_documents
      ADD CONSTRAINT chk_doc_pii_purge_consistent
      CHECK (NOT (COALESCE(is_raw_pii_purged, false) AND raw_ocr_json IS NOT NULL));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_case_pii_purge_consistent') THEN
    ALTER TABLE public.claims_cases
      ADD CONSTRAINT chk_case_pii_purge_consistent
      CHECK (NOT (COALESCE(is_master_pii_purged, false) AND master_ocr_bundle_json IS NOT NULL));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_claims_cases_date_order') THEN
    ALTER TABLE public.claims_cases
      ADD CONSTRAINT chk_claims_cases_date_order
      CHECK (discharge_date IS NULL OR admission_date IS NULL OR discharge_date >= admission_date);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_claims_cases_pipeline_stage') THEN
    ALTER TABLE public.claims_cases
      ADD CONSTRAINT chk_claims_cases_pipeline_stage
      CHECK (pipeline_stage IN (
        'INTAKE_IN_PROGRESS',
        'PENDING_OCR',
        'RFI_RESCAN_REQUIRED',
        'PENDING_HUMAN_REVIEW',
        'PENDING_PII',
        'PENDING_FHIR',
        'COMPLETED',
        'OCR_FAILED'
      ));
  END IF;
END;
$$;

-- ----------------------------------------------------------------------------
-- 5. Remove verified-unused redundant column (0 non-null rows across 117 docs)
--    NOTE: Keep claim_documents.document_status and claims_cases.case_audit_summary
--    until their backend readers are migrated in a separate PR.
-- ----------------------------------------------------------------------------
ALTER TABLE public.claim_documents
  DROP COLUMN IF EXISTS fhir_bundle_json;

-- ----------------------------------------------------------------------------
-- 6. Index cleanup (exact duplicates, redundant left-prefix, unused, _like bloat)
-- ----------------------------------------------------------------------------
-- Exact duplicates (already covered by UNIQUE constraints)
DROP INDEX IF EXISTS public.idx_reviewers_official_email;
DROP INDEX IF EXISTS public.idx_rfi_records_case_id;

-- Redundant left-prefix (covered by idx_claim_documents_case_status (case_id, processing_status))
DROP INDEX IF EXISTS public.idx_claim_docs_case_id;

-- Unused 0-scan indexes flagged by Supabase Performance Advisor
-- (Keep idx_reviewer_refresh_tokens_reviewer to cover reviewer_refresh_tokens_reviewer_id_fkey)
DROP INDEX IF EXISTS public.idx_cases_doctor_dates;
DROP INDEX IF EXISTS public.idx_cases_package_amount;
DROP INDEX IF EXISTS public.idx_ocr_reproc_status_requested;

-- Unnecessary Django varchar_pattern_ops (_like) indexes on uploader_processing_jobs
DROP INDEX IF EXISTS public.uploader_processing_jobs_job_type_8cadd9d1_like;
DROP INDEX IF EXISTS public.uploader_processing_jobs_status_2eb42eec_like;
DROP INDEX IF EXISTS public.uploader_processing_jobs_idempotency_key_1ca44417_like;

-- ----------------------------------------------------------------------------
-- 7. Add all 11 missing FK indexes + uploader_processing_jobs FK/queue indexes
-- ----------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_doc_review_tasks_created_by
  ON public.document_review_tasks (created_by);
CREATE INDEX IF NOT EXISTS idx_doc_review_tasks_resolved_by
  ON public.document_review_tasks (resolved_by);
CREATE INDEX IF NOT EXISTS idx_ocr_reproc_case_id
  ON public.ocr_reprocessing_tracker (case_id);
CREATE INDEX IF NOT EXISTS idx_reviewer_inv_accepted_by
  ON public.reviewer_invitations (accepted_reviewer_id);
CREATE INDEX IF NOT EXISTS idx_reviewer_inv_invited_by
  ON public.reviewer_invitations (invited_by);
CREATE INDEX IF NOT EXISTS idx_reviewers_invited_by
  ON public.reviewers (invited_by);
CREATE INDEX IF NOT EXISTS idx_rfi_resp_rfi_id
  ON public.rfi_missing_doc_responses (rfi_id);
CREATE INDEX IF NOT EXISTS idx_rfi_resp_uploaded_by
  ON public.rfi_missing_doc_responses (uploaded_by);
CREATE INDEX IF NOT EXISTS idx_rfi_resp_uploaded_doc_id
  ON public.rfi_missing_doc_responses (uploaded_doc_id);
CREATE INDEX IF NOT EXISTS idx_uploader_audit_actor_id
  ON public.uploader_audit_logs (actor_id);
CREATE INDEX IF NOT EXISTS idx_uploader_audit_doc_id
  ON public.uploader_audit_logs (doc_id);

CREATE INDEX IF NOT EXISTS idx_upj_actor_id
  ON public.uploader_processing_jobs (actor_id);
CREATE INDEX IF NOT EXISTS idx_upj_rfi_item_id
  ON public.uploader_processing_jobs (rfi_item_id);
CREATE INDEX IF NOT EXISTS idx_upj_queue_claim
  ON public.uploader_processing_jobs (status, created_at)
  WHERE status IN ('QUEUED', 'RUNNING', 'FAILED');

COMMIT;
