-- ============================================================================
-- Sprint 4 (Member 1): Consolidate sprint-2 tables into AI_Prior_Authorization
-- Target Supabase Project: vshjpyqzdccdncdrclvf (AI_Prior_Authorization)
--
-- Scope guarantee: Touches ZERO of the 16 excluded policy_* tables.
-- Reconciles live sprint-2 (rjbllgqudwznitugytdt) schema:
--   - package_matching_records: case_number TEXT PK, real FK case_id -> claims_cases(case_id)
--   - case_requirements: composite PK (case_number, requirement_id), FK -> package_matching_records
--   - investigation_review_queue: surrogate id uuid PK + UNIQUE on the 5 natural columns
--   - v_package_matching_summary: security_invoker view exposing mandatory vs optional missing counts
--   - Reconciles 4 stale package_code rows on claims_cases (Patient_01..03 -> SE020, Patient_05 -> NULL)
-- ============================================================================

BEGIN;

-- 1. Reconcile the 4 stale package_code rows on claims_cases to match Team 2 output
UPDATE public.claims_cases
   SET package_code = 'SE020'
 WHERE case_number IN ('Patient_01_Sunita_Sharma', 'Patient_02_Rajesh_Patel', 'Patient_03_Meena_Gupta')
   AND package_code = 'BM001A';

UPDATE public.claims_cases
   SET package_code = NULL
 WHERE case_number = 'Patient_05_Anita_Yadav'
   AND package_code = 'BM001A';

-- 2. public.package_matching_records (no duplicate index on case_number; PK covers it)
CREATE TABLE IF NOT EXISTS public.package_matching_records (
  case_number text PRIMARY KEY,
  case_id uuid NOT NULL UNIQUE REFERENCES public.claims_cases(case_id) ON DELETE CASCADE,
  matching_output jsonb NOT NULL CHECK (jsonb_typeof(matching_output) = 'object'::text),
  source_file text NOT NULL,
  medication_number text,
  diagnosis text,
  procedure_performed text,
  hospital_name text,
  patient_age integer,
  patient_sex text,
  treatment_date date,
  match_status text,
  package_code text,
  procedure_code text,
  package_name text,
  confidence_score numeric,
  preauth_status text,
  completeness_status text,
  missing_count integer,
  rfi_message text,
  engine_version text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz DEFAULT now()
);

DROP TRIGGER IF EXISTS trg_package_matching_records_updated_at ON public.package_matching_records;
CREATE TRIGGER trg_package_matching_records_updated_at
  BEFORE UPDATE ON public.package_matching_records
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

ALTER TABLE public.package_matching_records ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.package_matching_records FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.package_matching_records TO service_role;

-- 3. public.case_requirements
CREATE TABLE IF NOT EXISTS public.case_requirements (
  case_number text NOT NULL REFERENCES public.package_matching_records(case_number) ON DELETE CASCADE,
  requirement_id text NOT NULL,
  document_name text NOT NULL,
  stage text NOT NULL,
  status text NOT NULL CHECK (status IN ('PRESENT', 'MISSING', 'EXPIRED', 'NEEDS_REVIEW')),
  mandatory boolean NOT NULL,
  reason text,
  source_reference text,
  evidence_files text[] NOT NULL DEFAULT '{}'::text[],
  PRIMARY KEY (case_number, requirement_id)
);

ALTER TABLE public.case_requirements ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.case_requirements FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.case_requirements TO service_role;

-- 4. public.investigation_review_queue (surrogate UUID PK + UNIQUE on 5 natural columns)
CREATE TABLE IF NOT EXISTS public.investigation_review_queue (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  package_code text NOT NULL,
  package_name text NOT NULL,
  specialty_code text NOT NULL,
  specialty_name text NOT NULL,
  investigation_name text NOT NULL,
  mandatory text NOT NULL DEFAULT 'unknown'
    CHECK (mandatory IN ('unknown', 'mandatory', 'conditional', 'not_required')),
  source_document text NOT NULL,
  source_page integer NOT NULL CHECK (source_page > 0),
  source_field text NOT NULL,
  source_text text NOT NULL,
  source_context text NOT NULL,
  review_status text NOT NULL DEFAULT 'pending'
    CHECK (review_status IN ('pending', 'reviewed', 'approved', 'rejected')),
  review_notes text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uniq_investigation_review_item
    UNIQUE (package_code, package_name, specialty_code, investigation_name, source_page)
);

DROP TRIGGER IF EXISTS trg_investigation_review_queue_updated_at ON public.investigation_review_queue;
CREATE TRIGGER trg_investigation_review_queue_updated_at
  BEFORE UPDATE ON public.investigation_review_queue
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

ALTER TABLE public.investigation_review_queue ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.investigation_review_queue FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON TABLE public.investigation_review_queue TO service_role;
GRANT SELECT ON TABLE public.investigation_review_queue TO authenticated;

DROP POLICY IF EXISTS "Authenticated users can view investigation review queue"
  ON public.investigation_review_queue;
CREATE POLICY "Authenticated users can view investigation review queue"
  ON public.investigation_review_queue
  FOR SELECT TO authenticated
  USING (true);

-- 5. Summary view exposing live requirement counts alongside stored missing_count
CREATE OR REPLACE VIEW public.v_package_matching_summary
WITH (security_invoker = true) AS
SELECT
  p.case_number,
  p.case_id,
  p.package_code,
  p.match_status,
  p.completeness_status,
  p.missing_count AS stored_missing_count,
  COALESCE(req.mandatory_missing_count, 0) AS mandatory_missing_count,
  COALESCE(req.optional_missing_count, 0) AS optional_missing_count,
  COALESCE(req.total_req_rows, 0) AS total_req_rows,
  p.updated_at
FROM public.package_matching_records p
LEFT JOIN (
  SELECT
    case_number,
    COUNT(*) FILTER (WHERE status = 'MISSING' AND mandatory = true) AS mandatory_missing_count,
    COUNT(*) FILTER (WHERE status = 'MISSING' AND mandatory = false) AS optional_missing_count,
    COUNT(*) AS total_req_rows
  FROM public.case_requirements
  GROUP BY case_number
) req ON req.case_number = p.case_number;

COMMIT;
