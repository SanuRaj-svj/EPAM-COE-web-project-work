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

-- PRIMARY KEY (case_number) already provides a covering unique index.
