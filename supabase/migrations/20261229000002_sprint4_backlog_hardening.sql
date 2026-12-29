-- ============================================================================
-- Sprint 4 Backlog Hardening:
--   1. CHECK constraints on rfi_records.rfi_status & match_status
--   2. Enable pg_cron and schedule daily stale token/job retention cleanup
--
-- Scope guarantee: Touches ZERO policy_* tables, ocr_reprocessing_tracker,
-- or pg_net. All allowed status values verified against backend & Team 3 code.
-- ============================================================================

BEGIN;

-- 1. Enforce valid status enums on rfi_records
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
     WHERE conname = 'chk_rfi_records_rfi_status'
       AND conrelid = 'public.rfi_records'::regclass
  ) THEN
    ALTER TABLE public.rfi_records
      ADD CONSTRAINT chk_rfi_records_rfi_status
      CHECK (rfi_status IN ('processing', 'complete', 'missing_documents', 'uncertain', 'failed'));
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
     WHERE conname = 'chk_rfi_records_match_status'
       AND conrelid = 'public.rfi_records'::regclass
  ) THEN
    ALTER TABLE public.rfi_records
      ADD CONSTRAINT chk_rfi_records_match_status
      CHECK (
        match_status IS NULL
        OR match_status IN ('matched', 'no_match', 'ambiguous', 'needs_review', 'uncertain', 'unknown')
      );
  END IF;
END;
$$;

-- 2. Enable pg_cron for automated retention cleanup
CREATE EXTENSION IF NOT EXISTS pg_cron;

COMMIT;

-- 3. Schedule daily 03:00 UTC cleanup job (idempotent unschedule/reschedule)
SELECT cron.unschedule('sprint4_daily_retention_cleanup')
 WHERE EXISTS (
   SELECT 1 FROM cron.job WHERE jobname = 'sprint4_daily_retention_cleanup'
 );

SELECT cron.schedule(
  'sprint4_daily_retention_cleanup',
  '0 3 * * *',
  $$
    DELETE FROM public.reviewer_refresh_tokens
     WHERE (revoked_at IS NOT NULL AND revoked_at < now() - interval '7 days')
        OR expires_at < now() - interval '1 day';

    DELETE FROM public.uploader_processing_jobs
     WHERE status IN ('COMPLETED', 'CANCELLED')
       AND updated_at < now() - interval '30 days';
  $$
);
