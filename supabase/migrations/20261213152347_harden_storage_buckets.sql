-- Gate 2 / Stage 2C: Remove broad public Storage policy and set processed-previews private.

DROP POLICY IF EXISTS "Allow MVP Sprint Access to Raw Docs"
    ON storage.objects;

DROP POLICY IF EXISTS deny_client_access_to_medical_buckets
    ON storage.objects;

CREATE POLICY deny_client_access_to_medical_buckets
    ON storage.objects
    AS RESTRICTIVE
    FOR ALL
    TO anon, authenticated
    USING (bucket_id NOT IN ('raw-medical-docs', 'processed-previews'))
    WITH CHECK (bucket_id NOT IN ('raw-medical-docs', 'processed-previews'));

UPDATE storage.buckets
SET public = false
WHERE id IN ('raw-medical-docs', 'processed-previews');
