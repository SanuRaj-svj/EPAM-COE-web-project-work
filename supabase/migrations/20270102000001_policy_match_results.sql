-- Fresh Supabase installations; no replacement of an existing deployment.
begin;
do $$
begin
  -- Never modify an existing team's grants, RLS or data implicitly.
  if to_regclass('public.policy_match_results') is null then
    create table public.policy_match_results (
      match_id uuid primary key default gen_random_uuid(),
      case_id uuid not null unique references public.claims_cases(case_id) on delete cascade,
      case_number varchar(50) not null unique,
      match_payload jsonb not null check (jsonb_typeof(match_payload) = 'object'),
      overall_status text,
      updated_at timestamptz not null default now()
    );
    alter table public.policy_match_results enable row level security;
    revoke all on public.policy_match_results from public, anon, authenticated;
    grant select, insert, update on public.policy_match_results to service_role;
  elsif not (select relrowsecurity from pg_class
             where oid = 'public.policy_match_results'::regclass) then
    raise exception 'Review row level security on policy_match_results before continuing';
  end if;
  perform match_id, case_number, case_id, overall_status, updated_at,
          jsonb_typeof(match_payload) from public.policy_match_results limit 0;
  if not exists (select 1 from pg_constraint where conrelid = 'public.policy_match_results'::regclass
      and contype in ('u','p') and conkey = array[(select attnum from pg_attribute
        where attrelid = 'public.policy_match_results'::regclass and attname = 'case_id')])
  then raise exception 'Reconcile policy_match_results case_id uniqueness first'; end if;
end $$;
commit;
