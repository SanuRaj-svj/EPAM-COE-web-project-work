CREATE TABLE IF NOT EXISTS public.package_matching_records (
    record_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    case_id UUID NOT NULL UNIQUE,
    case_number TEXT NOT NULL UNIQUE,
    matching_output JSONB NOT NULL DEFAULT '{}'::jsonb,
    source_file TEXT,
    medication_number TEXT,
    diagnosis TEXT,
    procedure_performed TEXT,
    hospital_name TEXT,
    patient_age TEXT,
    patient_sex TEXT,
    treatment_date TEXT,
    match_status TEXT,
    package_code TEXT,
    procedure_code TEXT,
    package_name TEXT,
    confidence_score NUMERIC(8, 6),
    preauth_status TEXT,
    completeness_status TEXT,
    missing_count INTEGER NOT NULL DEFAULT 0,
    rfi_message TEXT,
    engine_version TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_package_matching_records_case_number
    ON public.package_matching_records (case_number);

ALTER TABLE public.package_matching_records ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.package_matching_records FROM PUBLIC;
REVOKE ALL ON TABLE public.package_matching_records FROM anon, authenticated;
GRANT USAGE ON SCHEMA public TO service_role;
GRANT SELECT, INSERT, UPDATE ON TABLE public.package_matching_records TO service_role;
