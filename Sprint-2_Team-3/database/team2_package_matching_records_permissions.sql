-- Run this in the sprint-2 Supabase project (the project containing public.package_matching_records).
-- The backend reads the row to validate case identity, then upserts the freshly computed Team 2 result.
GRANT USAGE ON SCHEMA public TO service_role;
GRANT SELECT, INSERT, UPDATE
ON TABLE public.package_matching_records
TO service_role;
