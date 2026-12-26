CREATE TABLE IF NOT EXISTS public.package_matching_records (
    case_number TEXT PRIMARY KEY,
    case_id UUID NOT NULL UNIQUE,
    matching_output JSONB NOT NULL CHECK (jsonb_typeof(matching_output) = 'object'::text),
    source_file TEXT NOT NULL,
    medication_number TEXT,
    diagnosis TEXT,
    procedure_performed TEXT,
    hospital_name TEXT,
    patient_age INTEGER,
    patient_sex TEXT,
    treatment_date DATE,
    match_status TEXT,
    package_code TEXT,
    procedure_code TEXT,
    package_name TEXT,
    confidence_score NUMERIC,
    preauth_status TEXT,
    completeness_status TEXT,
    missing_count INTEGER,
    rfi_message TEXT,
    engine_version TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);

-- Note: PRIMARY KEY (case_number) already creates a unique B-tree index;
-- duplicate idx_package_matching_records_case_number removed.

ALTER TABLE public.package_matching_records ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.package_matching_records FROM PUBLIC;
REVOKE ALL ON TABLE public.package_matching_records FROM anon, authenticated;
GRANT USAGE ON SCHEMA public TO service_role;
GRANT SELECT, INSERT, UPDATE ON TABLE public.package_matching_records TO service_role;
