
GRANT USAGE ON SCHEMA public TO service_role;
GRANT SELECT, INSERT, UPDATE
ON TABLE public.package_matching_records
TO service_role;
