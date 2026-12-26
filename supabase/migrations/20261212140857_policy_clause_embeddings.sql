-- ============================================================================
-- Sprint 3 Team 2: pgvector Semantic Similarity Support for Policy Clauses
-- Target Supabase Project: vshjpyqzdccdncdrclvf (AI_Prior_Authorization)
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

CREATE TABLE IF NOT EXISTS public.policy_clause_embeddings (
  clause_id bigint PRIMARY KEY REFERENCES public.policy_clauses(id) ON DELETE CASCADE,
  document_id uuid NOT NULL REFERENCES public.policy_documents(id) ON DELETE CASCADE,
  embedding extensions.vector(384) NOT NULL,
  model_name text NOT NULL DEFAULT 'Supabase/gte-small',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_policy_clause_embeddings_document_id
  ON public.policy_clause_embeddings (document_id);

CREATE INDEX IF NOT EXISTS idx_policy_clause_embeddings_hnsw
  ON public.policy_clause_embeddings USING hnsw (embedding extensions.vector_cosine_ops);

CREATE OR REPLACE FUNCTION public.set_policy_clause_embeddings_updated_at()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_policy_clause_embeddings_updated_at ON public.policy_clause_embeddings;
CREATE TRIGGER trg_policy_clause_embeddings_updated_at
  BEFORE UPDATE ON public.policy_clause_embeddings
  FOR EACH ROW
  EXECUTE FUNCTION public.set_policy_clause_embeddings_updated_at();

ALTER TABLE public.policy_clause_embeddings ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Authenticated users can read policy clause embeddings" ON public.policy_clause_embeddings;
CREATE POLICY "Authenticated users can read policy clause embeddings"
  ON public.policy_clause_embeddings
  FOR SELECT
  TO authenticated
  USING (true);

CREATE OR REPLACE FUNCTION public.match_policy_clauses_semantic(
  query_embedding extensions.vector(384),
  match_threshold float DEFAULT 0.72,
  match_count int DEFAULT 20,
  filter_document_id uuid DEFAULT NULL,
  only_approved boolean DEFAULT true
)
RETURNS TABLE (
  db_clause_id bigint,
  clause_id varchar,
  primary_category varchar,
  review_status varchar,
  similarity float
)
LANGUAGE sql
STABLE
SET search_path = ''
AS $$
  SELECT
    pc.id AS db_clause_id,
    pc.candidate_id AS clause_id,
    pc.primary_category,
    pc.review_status,
    (1 - (pce.embedding OPERATOR(extensions.<=>) query_embedding))::float AS similarity
  FROM public.policy_clause_embeddings pce
  JOIN public.policy_clauses pc ON pc.id = pce.clause_id
  WHERE (filter_document_id IS NULL OR pce.document_id = filter_document_id)
    AND (NOT only_approved OR pc.review_status = 'APPROVED')
    AND pc.primary_category IN ('COVERAGE', 'EXCLUSION', 'WAITING_PERIOD')
    AND (1 - (pce.embedding OPERATOR(extensions.<=>) query_embedding)) >= match_threshold
  ORDER BY pce.embedding OPERATOR(extensions.<=>) query_embedding ASC
  LIMIT LEAST(GREATEST(match_count, 1), 100);
$$;
