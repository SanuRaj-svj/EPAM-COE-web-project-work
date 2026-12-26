-- Gate 2 / Stage 2A: Create backend-only OCR reprocessing tracker and seed 79 legacy documents.
-- Non-destructive: preserves all existing claim_documents.processing_status and claims_cases.pipeline_stage values.

CREATE TABLE IF NOT EXISTS public.ocr_reprocessing_tracker (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL
        REFERENCES public.claim_documents(doc_id)
        ON DELETE RESTRICT,
    case_id UUID
        REFERENCES public.claims_cases(case_id)
        ON DELETE RESTRICT,
    status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (status IN ('PENDING', 'IN_PROGRESS', 'COMPLETED', 'FAILED', 'BLOCKED')),
    reason TEXT NOT NULL DEFAULT 'missing_ocr_blocks_image_verification_or_dimensions',
    requested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    error_message TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_ocr_reproc_one_active_per_doc
    ON public.ocr_reprocessing_tracker(document_id)
    WHERE status IN ('PENDING', 'IN_PROGRESS');

CREATE INDEX IF NOT EXISTS idx_ocr_reproc_status_requested
    ON public.ocr_reprocessing_tracker(status, requested_at);

ALTER TABLE public.ocr_reprocessing_tracker
    ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS ocr_reprocessing_tracker_service_role
    ON public.ocr_reprocessing_tracker;

CREATE POLICY ocr_reprocessing_tracker_service_role
    ON public.ocr_reprocessing_tracker
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

REVOKE ALL ON public.ocr_reprocessing_tracker
    FROM PUBLIC, anon, authenticated;

GRANT SELECT, INSERT, UPDATE
    ON public.ocr_reprocessing_tracker
    TO service_role;

DO $$
DECLARE
    candidate_count INTEGER;
BEGIN
    SELECT COUNT(*)
    INTO candidate_count
    FROM public.claim_documents d
    WHERE d.processing_status::text = 'COMPLETED'
      AND (
        jsonb_typeof(d.redacted_ocr_json->'pages') IS DISTINCT FROM 'array'
        OR jsonb_array_length(
            CASE
                WHEN jsonb_typeof(d.redacted_ocr_json->'pages') = 'array'
                THEN d.redacted_ocr_json->'pages'
                ELSE '[]'::jsonb
            END
        ) = 0
        OR EXISTS (
            SELECT 1
            FROM jsonb_array_elements(
                CASE
                    WHEN jsonb_typeof(d.redacted_ocr_json->'pages') = 'array'
                    THEN d.redacted_ocr_json->'pages'
                    ELSE '[]'::jsonb
                END
            ) AS p
            WHERE
                jsonb_typeof(p->'text_blocks') IS DISTINCT FROM 'array'
                OR jsonb_array_length(
                    CASE
                        WHEN jsonb_typeof(p->'text_blocks') = 'array'
                        THEN p->'text_blocks'
                        ELSE '[]'::jsonb
                    END
                ) = 0
                OR NULLIF(p->>'image_status', '') IS NULL
                OR NULLIF(p->>'image_width_px', '') IS NULL
                OR NULLIF(p->>'image_height_px', '') IS NULL
        )
      );

    IF candidate_count <> 79 THEN
        RAISE EXCEPTION 'Expected 79 legacy documents; found %. Aborting seed.', candidate_count;
    END IF;
END $$;

INSERT INTO public.ocr_reprocessing_tracker (
    document_id,
    case_id,
    status
)
SELECT
    d.doc_id,
    d.case_id,
    'PENDING'
FROM public.claim_documents d
WHERE d.processing_status::text = 'COMPLETED'
  AND (
    jsonb_typeof(d.redacted_ocr_json->'pages') IS DISTINCT FROM 'array'
    OR jsonb_array_length(
        CASE
            WHEN jsonb_typeof(d.redacted_ocr_json->'pages') = 'array'
            THEN d.redacted_ocr_json->'pages'
            ELSE '[]'::jsonb
        END
    ) = 0
    OR EXISTS (
        SELECT 1
        FROM jsonb_array_elements(
            CASE
                WHEN jsonb_typeof(d.redacted_ocr_json->'pages') = 'array'
                THEN d.redacted_ocr_json->'pages'
                ELSE '[]'::jsonb
            END
        ) AS p
        WHERE
            jsonb_typeof(p->'text_blocks') IS DISTINCT FROM 'array'
            OR jsonb_array_length(
                CASE
                    WHEN jsonb_typeof(p->'text_blocks') = 'array'
                    THEN p->'text_blocks'
                    ELSE '[]'::jsonb
                END
            ) = 0
            OR NULLIF(p->>'image_status', '') IS NULL
            OR NULLIF(p->>'image_width_px', '') IS NULL
            OR NULLIF(p->>'image_height_px', '') IS NULL
    )
  )
  AND NOT EXISTS (
    SELECT 1
    FROM public.ocr_reprocessing_tracker t
    WHERE t.document_id = d.doc_id
  );
