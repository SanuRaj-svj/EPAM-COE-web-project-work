-- ============================================================================
-- Sprint 4 Final Cleanup: Drop legacy claim_documents.document_status
-- Target Supabase Project: vshjpyqzdccdncdrclvf (AI_Prior_Authorization)
--
-- Prerequisite: PR #8 (s4-stage2) merged, deployed, and live UI smoke-tested.
-- Status is now computed in Python from claim_documents.processing_status,
-- document_review_tasks, and uploader_processing_jobs.
-- Zero views, functions, or runtime SQL queries reference this column.
-- ============================================================================

BEGIN;

ALTER TABLE public.claim_documents
  DROP COLUMN IF EXISTS document_status;

COMMIT;
