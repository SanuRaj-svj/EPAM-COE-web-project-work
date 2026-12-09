INSERT INTO storage.buckets (id, name, public)
VALUES
    ('raw-medical-docs', 'raw-medical-docs', false),
    ('processed-previews', 'processed-previews', false)
ON CONFLICT (id) DO UPDATE SET public = false;

DROP POLICY IF EXISTS "Allow MVP Sprint Access to Raw Docs" ON storage.objects;

ALTER TABLE public.claims_cases ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.claim_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.rfi_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.package_matching_records ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.claims_cases FROM PUBLIC;
REVOKE ALL ON TABLE public.claim_documents FROM PUBLIC;
REVOKE ALL ON TABLE public.rfi_records FROM PUBLIC;
REVOKE ALL ON TABLE public.package_matching_records FROM PUBLIC;

REVOKE ALL ON TABLE public.claims_cases FROM anon, authenticated;
REVOKE ALL ON TABLE public.claim_documents FROM anon, authenticated;
REVOKE ALL ON TABLE public.rfi_records FROM anon, authenticated;
REVOKE ALL ON TABLE public.package_matching_records FROM anon, authenticated;

GRANT USAGE ON SCHEMA public TO service_role;
GRANT ALL ON TABLE public.claims_cases TO service_role;
GRANT ALL ON TABLE public.claim_documents TO service_role;
GRANT ALL ON TABLE public.rfi_records TO service_role;
GRANT SELECT, INSERT, UPDATE ON TABLE public.package_matching_records TO service_role;

REVOKE EXECUTE ON FUNCTION public.purge_master_case_pii() FROM PUBLIC, anon, authenticated;
REVOKE EXECUTE ON FUNCTION public.purge_raw_pii_on_redaction() FROM PUBLIC, anon, authenticated;
