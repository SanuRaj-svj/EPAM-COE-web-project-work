# Development setup

The repository already uses Django and Django REST Framework for its API. The
development configuration keeps SQLite as the default so a local checkout can
start without external credentials. Set `DATABASE_URL` to use PostgreSQL,
including a Supabase PostgreSQL connection string.

## Requirements

- Python 3.12 or newer
- The project dependencies in the root `requirements.txt`
- PostgreSQL/Supabase credentials only when using a remote database

## Windows PowerShell setup

From the repository root:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

The management, WSGI, and ASGI entry points default to
`config.settings.development`; no database URL is needed for the default local
SQLite database. Keep real credentials in `.env` or the deployment
environment, never in source control.

For PostgreSQL or Supabase, set `DATABASE_URL` in `.env` to a PostgreSQL DSN,
for example:

```text
DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require
```

URL-encode special characters in the username or password. The settings retain
the `sslmode`, `application_name`, and `connect_timeout` query options.
Existing Supabase API clients continue to use `SUPABASE_URL` and
`SUPABASE_SERVICE_KEY`; those credentials are separate from Django's database
connection.

Policy PDF originals use a dedicated private Supabase Storage bucket. Create a
bucket named `policy-documents` in **Storage** and leave public access disabled.
The API uses the server-side service key to upload and never returns a public
object URL. Do not reuse the claims bucket for policy wording.
The upload limit defaults to 50 MiB and can be changed with
`POLICY_DOCUMENT_MAX_UPLOAD_BYTES`; `POLICY_DOCUMENTS_BUCKET` selects the
private bucket name.

## Check and run locally

```powershell
python backend\manage.py check
python backend\manage.py migrate
python -m pytest
python backend\manage.py runserver 127.0.0.1:8000
```

The liveness endpoint is available at
`http://127.0.0.1:8000/api/health/`. The starter database test runs `SELECT 1`
against the configured Django database. With `DATABASE_URL` unset, this
verifies the SQLite development connection; configure valid PostgreSQL
credentials to verify a remote PostgreSQL/Supabase connection.

After registering a document, the internal document-processing service can be
invoked with its document UUID:

```powershell
python backend\manage.py shell -c "from policy_intelligence.extraction_service import extract_registered_document; result = extract_registered_document('DOCUMENT_UUID'); print(result.status, len(result.pages))"
```

This runs native extraction, optional OCR, layout/table analysis, and structure
analysis synchronously. Page, layout, table, normalized-text, source-offset,
section-tree, and clause-candidate JSON are stored under the document's
`extraction_result`; the command does not print policy text. Structure results
remain unclassified and review-required. There is not yet a public extraction
endpoint or background worker. Repeated headers/footers are removed only from
normalized text when they meet the documented page-coverage threshold. This
does not classify or approve clauses.

## Production settings

Set `DJANGO_SETTINGS_MODULE=config.settings.production` in the deployment
environment and provide:

- A strong `DJANGO_SECRET_KEY`
- `DJANGO_ALLOWED_HOSTS` with the deployed hostnames
- `DATABASE_URL` pointing to PostgreSQL/Supabase
- `DJANGO_DEBUG=false`

Production settings reject the development secret, missing allowed hosts, and
non-PostgreSQL databases. Deploy behind HTTPS and configure the platform's
trusted proxy and HSTS policy as appropriate; those values depend on the
deployment environment and are intentionally not guessed here.

## Logging and dependency updates

Application logs go to the console. Set `DJANGO_LOG_LEVEL` to a Python logging
level such as `INFO`, `WARNING`, or `ERROR`. The API, PostgreSQL driver, and
test-tool requirements have bounded version ranges in `requirements.txt`; some
pre-existing extraction dependencies retain their original open-ended minimum
versions. Review and test intentional dependency upgrades rather than
upgrading packages implicitly.
