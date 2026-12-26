-- ============================================================================
-- Sprint 3 Team 2: Evidence-to-Policy Matching Integration
-- Target Supabase Project: vshjpyqzdccdncdrclvf (AI_Prior_Authorization)
-- ============================================================================

-- 1. Optional policy context columns on claims_cases (additive, nullable)
ALTER TABLE public.claims_cases
  ADD COLUMN IF NOT EXISTS policy_document_id uuid REFERENCES public.policy_documents(id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS policy_start_date date,
  ADD COLUMN IF NOT EXISTS preauthorization_number text,
  ADD COLUMN IF NOT EXISTS pre_existing_conditions jsonb;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_constraint
    WHERE conname = 'claims_cases_pre_existing_conditions_is_array'
      AND conrelid = 'public.claims_cases'::regclass
  ) THEN
    ALTER TABLE public.claims_cases
      ADD CONSTRAINT claims_cases_pre_existing_conditions_is_array
      CHECK (
        pre_existing_conditions IS NULL
        OR jsonb_typeof(pre_existing_conditions) = 'array'
      );
  END IF;
END;
$$;

CREATE INDEX IF NOT EXISTS idx_claims_cases_policy_document_id
  ON public.claims_cases (policy_document_id);

-- 2. Decision-support results table (one current row per claim case)
CREATE TABLE IF NOT EXISTS public.policy_match_results (
  match_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  case_id uuid NOT NULL UNIQUE REFERENCES public.claims_cases(case_id) ON DELETE CASCADE,
  case_number varchar NOT NULL,
  policy_document_id uuid REFERENCES public.policy_documents(id) ON DELETE SET NULL,
  insurer_name text,
  product_name text,
  policy_version text,
  overall_status text NOT NULL CHECK (
    overall_status IN (
      'NO_APPROVED_POLICY_CLAUSES',
      'INSUFFICIENT_PATIENT_EVIDENCE',
      'CONFLICT_FOUND',
      'NEEDS_REVIEW',
      'EVIDENCE_INCOMPLETE',
      'SUPPORTS_COVERAGE'
    )
  ),
  package_summary jsonb,
  findings jsonb NOT NULL DEFAULT '[]'::jsonb,
  mismatches jsonb NOT NULL DEFAULT '[]'::jsonb,
  missing_evidence jsonb NOT NULL DEFAULT '[]'::jsonb,
  approved_clauses_used integer NOT NULL DEFAULT 0 CHECK (approved_clauses_used >= 0),
  unapproved_clauses_ignored integer NOT NULL DEFAULT 0 CHECK (unapproved_clauses_ignored >= 0),
  match_payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  report_text text,
  note text NOT NULL DEFAULT 'Decision support only. A person must review every result against the policy wording before any claim decision.',
  matched_by text NOT NULL DEFAULT 'edge_function',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_policy_match_results_case_number
  ON public.policy_match_results (case_number);

CREATE INDEX IF NOT EXISTS idx_policy_match_results_overall_status
  ON public.policy_match_results (overall_status);

CREATE INDEX IF NOT EXISTS idx_policy_match_results_policy_document_id
  ON public.policy_match_results (policy_document_id);

-- 3. Keep updated_at current (fixed search_path for security)
CREATE OR REPLACE FUNCTION public.set_policy_match_results_updated_at()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_policy_match_results_updated_at ON public.policy_match_results;
CREATE TRIGGER trg_policy_match_results_updated_at
  BEFORE UPDATE ON public.policy_match_results
  FOR EACH ROW
  EXECUTE FUNCTION public.set_policy_match_results_updated_at();

-- 4. Row Level Security (authenticated users can read; service_role writes)
ALTER TABLE public.policy_match_results ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Authenticated users can read policy match results" ON public.policy_match_results;
CREATE POLICY "Authenticated users can read policy match results"
  ON public.policy_match_results
  FOR SELECT
  TO authenticated
  USING (true);

-- 5. Security-invoker view joining clauses + attributes + document metadata
CREATE OR REPLACE VIEW public.v_policy_clauses_for_matching
WITH (security_invoker = true) AS
SELECT
  pc.id AS db_clause_id,
  pc.candidate_id AS clause_id,
  pc.clause_number,
  pc.primary_category,
  pc.classification_confidence,
  pc.review_status,
  pc.exact_text,
  pc.normalized_text,
  pc.page_start,
  pc.page_end,
  pc.document_id,
  pd.insurer_name,
  pd.product_name,
  pd.policy_version,
  COALESCE(pv.effective_from, pd.effective_from) AS effective_from,
  COALESCE(pv.effective_to, pd.effective_to) AS effective_to,
  COALESCE(pca.attributes, '{}'::jsonb) AS attributes
FROM public.policy_clauses pc
JOIN public.policy_documents pd ON pd.id = pc.document_id
LEFT JOIN public.policy_versions pv ON pv.source_document_id = pd.id
LEFT JOIN public.policy_clause_attributes pca ON pca.clause_id = pc.id;
