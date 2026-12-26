-- ============================================================================
-- Sprint 4 (In-Scope Only): One-Time Data Cleanup
-- Target Supabase Project: vshjpyqzdccdncdrclvf (AI_Prior_Authorization)
--
-- Scope guarantee: Touches ZERO policy_* tables, views, or RPCs.
-- Run BEFORE 20261226000002_sprint4_in_scope_optimization.sql so the PII purge
-- CHECK constraints pass cleanly.
--
-- Status: Drafted for review — NOT YET APPLIED to live database.
-- ============================================================================

BEGIN;

-- 1. Fix stale PII-purge flags left true after re-OCR wrote fresh raw_ocr_json
--    (Also fix OCR_reader/supabase_runner.py to set is_raw_pii_purged = False on re-OCR.)
UPDATE public.claim_documents
   SET is_raw_pii_purged = false
 WHERE is_raw_pii_purged = true
   AND raw_ocr_json IS NOT NULL;

UPDATE public.claims_cases
   SET is_master_pii_purged = false
 WHERE is_master_pii_purged = true
   AND master_ocr_bundle_json IS NOT NULL;

-- 2. Purge expired / revoked refresh tokens (keeps all active tokens intact)
--    Live count on 2026-12-26: 225 of 228 rows are stale (98.7%).
DELETE FROM public.reviewer_refresh_tokens
 WHERE revoked_at IS NOT NULL
    OR expires_at < now();

-- 3. Mark stuck expired QUEUED PII Shield dispatches as EXPIRED
--    Live count on 2026-12-26: 2 rows.
UPDATE pii_shield_internal.dispatch_logs
   SET dispatch_status = 'EXPIRED'
 WHERE dispatch_status = 'QUEUED'
   AND expires_at IS NOT NULL
   AND expires_at < now();

COMMIT;

-- ============================================================================
-- Optional manual triage (review before uncommenting):
--
-- Reconcile the 4 package_code mismatches vs rfi_records / sprint-2:
--   Patient_01_Sunita_Sharma, Patient_02_Rajesh_Patel, Patient_03_Meena_Gupta:
--     claims_cases='BM001A' vs rfi_records/sprint-2='SE020'
--   Patient_05_Anita_Yadav:
--     claims_cases='BM001A' vs rfi_records/sprint-2=NULL
--
-- Inspect synthetic/test cases (SYN-*, rt, ss-1) before archiving or deleting:
--   SELECT case_id, case_number, pipeline_stage, created_at
--     FROM public.claims_cases
--    WHERE case_number LIKE 'SYN-%' OR case_number IN ('rt', 'ss-1');
-- ============================================================================
