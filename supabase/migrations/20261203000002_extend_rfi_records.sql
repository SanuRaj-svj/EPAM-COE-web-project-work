
ALTER TABLE public.rfi_records
    ADD COLUMN IF NOT EXISTS team2_input_payload JSONB NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE public.rfi_records
    ADD COLUMN IF NOT EXISTS rfi_html TEXT;

ALTER TABLE public.rfi_records
    ADD COLUMN IF NOT EXISTS case_number TEXT;
