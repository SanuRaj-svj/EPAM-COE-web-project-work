-- Minimal, storage-efficient Medical Coordinator (UPLOADER) workflow migration.
-- Note: Confirmed unapplied on remote project prior to simplification.
-- Reuses reviewers, claims_cases, claim_documents, and rfi_records without duplicate columns.

-- 1. Extend existing role constraints to support Medical Coordinator (UPLOADER)
ALTER TABLE public.reviewers
    DROP CONSTRAINT IF EXISTS reviewers_role_check;
ALTER TABLE public.reviewers
    ADD CONSTRAINT reviewers_role_check CHECK (role IN ('REVIEWER', 'UPLOADER', 'ADMIN'));

ALTER TABLE public.reviewer_invitations
    DROP CONSTRAINT IF EXISTS reviewer_invitations_role_check;
ALTER TABLE public.reviewer_invitations
    ADD CONSTRAINT reviewer_invitations_role_check CHECK (role IN ('REVIEWER', 'UPLOADER', 'ADMIN'));

-- 2. Single minimal column on claim_documents for latest active processed document reference
--    (original uploaded file remains in raw_storage_path).
ALTER TABLE public.claim_documents
    ADD COLUMN IF NOT EXISTS active_processed_storage_path TEXT;

-- 3. Unified unresolved uploader tasks (TEXT_CORRECTION and PAGE_RESCAN only)
CREATE TABLE IF NOT EXISTS public.document_review_tasks (
    task_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    case_id UUID NOT NULL REFERENCES public.claims_cases(case_id) ON DELETE CASCADE,
    doc_id UUID NOT NULL REFERENCES public.claim_documents(doc_id) ON DELETE CASCADE,
    page_number INTEGER NOT NULL CHECK (page_number >= 1),
    task_type VARCHAR(30) NOT NULL CHECK (task_type IN ('TEXT_CORRECTION', 'PAGE_RESCAN')),
    task_status VARCHAR(30) NOT NULL DEFAULT 'OPEN'
        CHECK (task_status IN ('OPEN', 'UPLOADED', 'RESOLVED', 'UNREADABLE', 'SUPERSEDED')),
    block_id INTEGER,
    original_text TEXT,
    corrected_text TEXT,
    confidence NUMERIC(5, 4),
    is_critical BOOLEAN NOT NULL DEFAULT false,
    bounding_box JSONB,
    rescan_reason TEXT,
    file_reference TEXT,
    created_by UUID REFERENCES public.reviewers(reviewer_id) ON DELETE SET NULL,
    resolved_by UUID REFERENCES public.reviewers(reviewer_id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_document_review_tasks_case_status
    ON public.document_review_tasks (case_id, task_status, task_type);
CREATE INDEX IF NOT EXISTS idx_document_review_tasks_doc_page
    ON public.document_review_tasks (doc_id, page_number, task_type);

-- 4. Minimal Missing-Document RFI requirement fulfilment tracking
CREATE TABLE IF NOT EXISTS public.rfi_missing_doc_responses (
    item_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfi_id UUID NOT NULL REFERENCES public.rfi_records(rfi_id) ON DELETE CASCADE,
    case_id UUID NOT NULL REFERENCES public.claims_cases(case_id) ON DELETE CASCADE,
    requirement_id TEXT NOT NULL,
    document_name TEXT NOT NULL,
    requirement_type VARCHAR(20) NOT NULL DEFAULT 'MANDATORY'
        CHECK (requirement_type IN ('MANDATORY', 'CONDITIONAL')),
    reason TEXT,
    fulfilment_status VARCHAR(30) NOT NULL DEFAULT 'PENDING'
        CHECK (fulfilment_status IN ('PENDING', 'UPLOADED', 'PROCESSING', 'VERIFIED', 'STILL_MISSING')),
    uploaded_doc_id UUID REFERENCES public.claim_documents(doc_id) ON DELETE SET NULL,
    uploaded_by UUID REFERENCES public.reviewers(reviewer_id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_rfi_missing_doc_responses_case
    ON public.rfi_missing_doc_responses (case_id, rfi_id, fulfilment_status);

-- 5. Minimal audit trail (no full OCR JSON, no documents, no unnecessary PII)
CREATE TABLE IF NOT EXISTS public.uploader_audit_logs (
    audit_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_id UUID REFERENCES public.reviewers(reviewer_id) ON DELETE SET NULL,
    case_id UUID NOT NULL REFERENCES public.claims_cases(case_id) ON DELETE CASCADE,
    doc_id UUID REFERENCES public.claim_documents(doc_id) ON DELETE CASCADE,
    action VARCHAR(60) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_uploader_audit_logs_case
    ON public.uploader_audit_logs (case_id, created_at DESC);

-- 6. Lock down all new tables to server-side service_role only (consistent with backend access model)
ALTER TABLE public.document_review_tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.rfi_missing_doc_responses ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.uploader_audit_logs ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.document_review_tasks FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.rfi_missing_doc_responses FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.uploader_audit_logs FROM PUBLIC, anon, authenticated;

GRANT ALL ON TABLE public.document_review_tasks TO service_role;
GRANT ALL ON TABLE public.rfi_missing_doc_responses TO service_role;
GRANT ALL ON TABLE public.uploader_audit_logs TO service_role;
