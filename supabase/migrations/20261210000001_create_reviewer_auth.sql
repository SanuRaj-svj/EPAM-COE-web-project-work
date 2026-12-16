-- Reviewer accounts, strict single-use admin invitations, refresh token rotation,
-- and reviewer attribution columns locked to server-side service_role access.

CREATE TABLE IF NOT EXISTS public.reviewers (
    reviewer_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    official_email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    contact_number TEXT NOT NULL,
    organization_name TEXT NOT NULL,
    department TEXT NOT NULL,
    employee_id TEXT,
    role TEXT NOT NULL DEFAULT 'REVIEWER'
        CHECK (role IN ('REVIEWER', 'ADMIN')),
    account_status TEXT NOT NULL DEFAULT 'ACTIVE'
        CHECK (account_status IN ('ACTIVE', 'SUSPENDED')),
    invited_by UUID REFERENCES public.reviewers(reviewer_id) ON DELETE SET NULL,
    last_login_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_reviewers_official_email
    ON public.reviewers (official_email);

CREATE INDEX IF NOT EXISTS idx_reviewers_role_status
    ON public.reviewers (role, account_status);

CREATE TABLE IF NOT EXISTS public.reviewer_invitations (
    invitation_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    official_email TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    organization_name TEXT,
    department TEXT,
    role TEXT NOT NULL DEFAULT 'REVIEWER'
        CHECK (role IN ('REVIEWER', 'ADMIN')),
    status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (status IN ('PENDING', 'ACCEPTED', 'REVOKED', 'EXPIRED')),
    invited_by UUID REFERENCES public.reviewers(reviewer_id) ON DELETE SET NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    accepted_at TIMESTAMPTZ,
    accepted_reviewer_id UUID REFERENCES public.reviewers(reviewer_id) ON DELETE SET NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_reviewer_invitations_email_status
    ON public.reviewer_invitations (official_email, status);

CREATE TABLE IF NOT EXISTS public.reviewer_refresh_tokens (
    token_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    reviewer_id UUID NOT NULL REFERENCES public.reviewers(reviewer_id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    family_id UUID NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    replaced_by_token_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_reviewer_refresh_tokens_reviewer
    ON public.reviewer_refresh_tokens (reviewer_id);

CREATE INDEX IF NOT EXISTS idx_reviewer_refresh_tokens_family
    ON public.reviewer_refresh_tokens (family_id);

-- Associate uploaded cases and documents with the authenticated reviewer.
ALTER TABLE public.claims_cases
    ADD COLUMN IF NOT EXISTS uploaded_by_reviewer_id UUID
        REFERENCES public.reviewers(reviewer_id) ON DELETE SET NULL;

ALTER TABLE public.claim_documents
    ADD COLUMN IF NOT EXISTS uploaded_by_reviewer_id UUID
        REFERENCES public.reviewers(reviewer_id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_claims_cases_uploaded_by_reviewer
    ON public.claims_cases (uploaded_by_reviewer_id);

CREATE INDEX IF NOT EXISTS idx_claim_documents_uploaded_by_reviewer
    ON public.claim_documents (uploaded_by_reviewer_id);

-- Lock down all reviewer auth tables so only the Django backend (service_role) can access them.
ALTER TABLE public.reviewers ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.reviewer_invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.reviewer_refresh_tokens ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.reviewers FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.reviewer_invitations FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.reviewer_refresh_tokens FROM PUBLIC, anon, authenticated;

GRANT USAGE ON SCHEMA public TO service_role;
GRANT ALL ON TABLE public.reviewers TO service_role;
GRANT ALL ON TABLE public.reviewer_invitations TO service_role;
GRANT ALL ON TABLE public.reviewer_refresh_tokens TO service_role;
