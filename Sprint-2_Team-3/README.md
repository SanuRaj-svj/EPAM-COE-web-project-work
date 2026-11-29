# Sprint 2 — Team 3 RFI + Django Backend Contribution

This ZIP contains **only the Team 3 RFI/adapter implementation and the Django REST Framework API**.
It intentionally does **not** contain Team 1 or Team 2 source folders.

## Where to extract

Extract the contents of this ZIP into the **root** of the shared repository:

`https://github.com/SanuRaj-svj/EPAM-COE-web-project-work`

Do not extract it inside `backend/` or inside another nested folder. Merge the included folders with the existing repository. Do not delete or replace the existing `sprint-2-team1/` or `sprint-2-team2/` folders.

## Required existing folders in the shared repository

The backend expects these existing Team 1 and Team 2 paths to remain at the repository root:

```text
sprint-2-team1/
  data/final/nha_packages.sqlite3

sprint-2-team2/
  db_runner.py
  pkg_engine/
```

The Team 2 catalogue code resolves Team 1's SQLite catalogue at that exact relative path. The backend invokes the existing Team 2 `db_runner` for a new RFI request; it does not copy or replace Team 1/Team 2 code.

## Contribution layout

```text
repository-root/
├── backend/                    # Django + DRF API and orchestration
├── Team-3_M2,M3,M4/             # Team 3 adapter, RFI logic, HTML template, tests
├── database/
│   └── team2_package_matching_records_permissions.sql
├── tests/
│   └── test_integration_helpers.py
├── .env.example
├── .gitignore
├── requirements.txt
├── check_project_layout.py
└── README.md
```

## What happens for an API request

1. The API resolves the case in the primary Supabase `claims_cases` table using `case_id`, `case_number`, or both.
2. It checks `rfi_records` using the resolved canonical `case_id`.
3. If an RFI already exists, it returns the stored `rfi_payload` and does not run Team 2 or Team 3 again.
4. If there is no RFI, it claims a unique processing row to prevent concurrent duplicate runs.
5. It executes the existing Team 2 engine against the current case, using Team 1's existing SQLite package catalogue.
6. It stores the fresh Team 2 `matching_output` in the Team 2 Supabase project's `package_matching_records`.
7. It passes the fresh Team 2 output through Team 3's existing adapter, RFI generator and HTML generator.
8. It saves the final RFI in the primary project's `rfi_records`.
9. For successful `CREATED` and `ALREADY_EXISTS` requests, the API response body contains **only the structured `rfi_payload`**. Errors and the `PROCESSING` response remain status/error responses.

The Team 3 business rules and adapter are retained; the Django backend is the orchestration/API layer.

## 1. Check the combined repository layout

From the repository root:

```powershell
python check_project_layout.py
```

Resolve any missing-path warnings before starting the API. In particular, verify that the Team 1 SQLite catalogue and Team 2 `db_runner.py` exist at the exact paths above.

## 2. Configure environment

Create a root `.env` by copying `.env.example`:

```powershell
Copy-Item .env.example .env
```

Fill in the real values locally. Do not commit `.env`.

Required primary Supabase project (AI Prior Authorization):

```env
SUPABASE_URL=https://YOUR_PRIMARY_PROJECT.supabase.co
SUPABASE_SERVICE_KEY=YOUR_PRIMARY_SERVICE_ROLE_OR_SECRET_KEY
```

If Team 2's `package_matching_records` table is in the separate `sprint-2` Supabase project, configure:

```env
TEAM2_SUPABASE_URL=https://YOUR_TEAM2_PROJECT.supabase.co
TEAM2_SUPABASE_SERVICE_KEY=YOUR_TEAM2_SERVICE_ROLE_OR_SECRET_KEY
```

If `package_matching_records` is in the primary project, leave both `TEAM2_...` values blank.

Also set:

```env
DJANGO_SECRET_KEY=use-a-long-random-secret
DJANGO_DEBUG=false
DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost
RFI_API_KEY=use-a-separate-long-random-api-token
```

Use backend-only service-role/secret keys. Never expose them in frontend code or commit them to GitHub.

## 3. Install and run (Windows PowerShell)

Run from the shared repository root:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python backend\manage.py migrate
python backend\manage.py runserver
```

If PowerShell blocks activation, use:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

Health check:

`GET http://127.0.0.1:8000/api/health/`

## 4. Generate or retrieve an RFI

Endpoint:

`POST http://127.0.0.1:8000/api/rfi/generate/`

Headers:

```text
Content-Type: application/json
X-API-Key: the value configured as RFI_API_KEY
```

Request by UUID:

```json
{
  "case_id": "YOUR-REAL-CLAIMS-CASE-UUID"
}
```

Request by case number:

```json
{
  "case_number": "SP-02-001"
}
```

Both can be supplied together; if both are supplied, they must identify the same case.

Successful response: the JSON body is the stored/generated `rfi_payload` only. Send the same request again to verify duplicate prevention: the existing payload is returned without rerunning Team 2 or Team 3.

## 5. Supabase database requirements

Primary Supabase project must contain:
- `public.claims_cases`
- `public.claim_documents`
- `public.rfi_records`

Team 2 Supabase project (or primary project if shared) must contain:
- `public.package_matching_records`

Apply the Team 3 migrations in the primary project if their columns are not already present:

1. `Team-3_M2,M3,M4/database/migrations/002_create_rfi_records.sql`
2. `Team-3_M2,M3,M4/database/migrations/003_add_team2_input_and_rfi_html.sql`

`rfi_records.case_id` must have a UNIQUE constraint for duplicate prevention.

Run `database/team2_package_matching_records_permissions.sql` in the project that contains `package_matching_records`. It grants the `service_role` the SELECT, INSERT and UPDATE permissions used by the backend.

## 6. Tests

From repository root:

```powershell
python backend\manage.py test rfi_api
pytest -q tests
```

Team 3's own tests:

```powershell
cd "Team-3_M2,M3,M4"
pytest -q
cd ..
```

These tests do not replace a live end-to-end test with your own Supabase credentials and synthetic case data.

## Important integration conditions

- A case must have `pipeline_stage = COMPLETED`.
- Team 2 needs `master_fhir_bundle_json` and the masked claim document data in `claim_documents`.
- The Team 1 SQLite catalogue must exist at `sprint-2-team1/data/final/nha_packages.sqlite3`.
- Team 2's package-matching table must be accessible using the configured service key.
- RFI letters are drafts; they are not automatically sent to hospitals.
