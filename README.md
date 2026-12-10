# EPAM COE Claims Pipeline Backend

This is the consolidated runtime project for Sprint 1 and Sprint 2. Run the complete claims-document workflow through one Django REST API. The backend, team modules, package catalogue and local runtime data are contained in this folder.

## Project layout

```text
Sprint-2_Team-3/
  backend/                  Django REST API and end-to-end pipeline
  OCR_reader/               PaddleOCR processing and Supabase runner
  orchestrator/             case intake and human-review helpers
  squad2_pii/                PII masking engine and database runner
  squad3_extractor/          Gemini clinical extraction and FHIR mapping
  sprint-2-team1/            NHA package catalogue, SQLite database and source scripts
  sprint-2-team2/            package matching and document verification engine
  Team-3_M2,M3,M4/           RFI adapter, validation, persistence and HTML generation
  supabase/                  ordered database migrations
  database/                  SQL for a separately hosted Team 2 database
  .env.example               single environment-variable template
  requirements.txt           consolidated Python dependencies
```

The team directory names are retained. Runtime modules are imported directly by the API; the old notebook-driven and subprocess orchestration path is removed. There is one root `.env` file and one root `requirements.txt` for the complete backend.

## End-to-end workflow

`POST /api/rfi/generate/` runs the following stages:

1. Resolve an existing case by `case_id` or `case_number`, or accept files and create an intake record.
2. Upload source PDFs or images to the private `raw-medical-docs` bucket and create/update `claim_documents` rows.
3. Run PaddleOCR, store OCR JSON and page previews, and update the case stage.
4. Pause when uncertain OCR blocks need human verification or a document needs rescanning.
5. Run PII masking and store redacted text and masked images.
6. Run Gemini clinical extraction and create the case-level FHIR bundle.
7. Run Team 2 package matching using Team 1's local SQLite NHA catalogue.
8. Validate Team 2's output, generate the RFI JSON and optional HTML draft, and save it in `rfi_records`.
9. Return the final RFI JSON. Existing RFI records are returned without repeating the pipeline.

A unique `rfi_records.case_id` constraint protects the case from duplicate concurrent RFI processing. Human review and rescan are explicit pause points; the API does not create an RFI while the case is held at those stages.

## Environment setup

Create the single environment file at this folder's root:

```powershell
Copy-Item .env.example .env
```

Set these variables in `.env`:

- `SUPABASE_URL` and `SUPABASE_SERVICE_KEY`: primary Supabase project and server-side service-role/secret key.
- `GEMINI_API_KEY`: Gemini API key for clinical extraction.
- `GEMINI_MODEL`: model name for extraction; defaults to `gemini-3.8-flash` and can be changed without editing the code.
- `DJANGO_SECRET_KEY`: a long random Django secret.
- `RFI_API_KEY`: a separate random token sent in the `X-API-Key` request header.
- `TEAM2_SUPABASE_URL` and `TEAM2_SUPABASE_SERVICE_KEY`: set both only when Team 2's `package_matching_records` table is in a separate Supabase project; leave both blank when it shares the primary project.
- `OCR_DEVICE`: defaults to `cpu`. Set to `gpu:0` only after installing a PaddlePaddle GPU build that matches the NVIDIA driver and CUDA runtime.
- `POPPLER_PATH`: optional Windows path to Poppler's `Library\bin` folder when it is not already on `PATH`.
- `INVESTIGATION_REVIEW_CSV`: optional CSV path used only by Team 1's investigation-review import utility.

The service key and Gemini key must remain on the backend. Never put them in a frontend environment variable or commit `.env` to Git.

## Install on Windows PowerShell

Use Python 3.12 for the shared environment:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

The consolidated requirements install PaddlePaddle 3.2.0's CPU runtime and PaddleOCR 3.2.0, plus the current Google Gen AI Python SDK 3.x for Gemini 3.8 Flash. This is the default and does not require an NVIDIA GPU. To use an NVIDIA GPU, replace the CPU PaddlePaddle build with the matching GPU wheel from the official PaddlePaddle CUDA package index, and set `OCR_DEVICE=gpu:0` in `.env`. Do not install the CPU and GPU PaddlePaddle packages together.

Install Poppler for Windows when scanned PDF conversion is needed. Add its `Library\bin` folder to `PATH` or set `POPPLER_PATH` in `.env`.

## Supabase database setup

For a brand-new Supabase project, apply every migration in `supabase/migrations/` in ascending filename order. For a Supabase project that already has the original Sprint 1 schema and tables, do not rerun `20261030104628_remote_schema.sql`; apply only the four `20261203...` migrations in ascending filename order. The original schema migration creates tables and enum types that are not intended to be recreated on an already initialized project. The later migrations create or extend the RFI and Team 2 output tables and restrict access to medical data and document buckets to the server-side service role.

The source and preview buckets are named `raw-medical-docs` and `processed-previews`. The privacy migration sets both to private, removes the broad storage policy from the original schema, enables row-level security on medical tables, and revokes direct `anon` and `authenticated` access. The Django backend connects with the service key and remains able to process the tables.

If Team 2 uses a different Supabase project, run `database/team2_package_matching_records_schema.sql` in that project's SQL Editor. Set both Team 2 environment variables in `.env`. If Team 2 shares the primary project, the ordered primary migrations create its table and no separate Team 2 SQL step is needed.

The Team 1 catalogue is bundled at `sprint-2-team1/data/final/nha_packages.sqlite3`. Team 2 loads it locally in read-only mode. The supplied catalogue currently contains no mandatory rows in `package_documents` or `package_investigations`; package-specific completeness must therefore remain conservative until Team 1 imports validated requirements from authoritative sources.

## Start the API

Run these from the `Sprint-2_Team-3` folder:

```powershell
python backend\manage.py check
python backend\manage.py migrate
python backend\manage.py runserver
```

The API is available at `http://127.0.0.1:8000/`.

Health check:

```text
GET http://127.0.0.1:8000/api/health/
```

## Run a case already present in Supabase

The case must exist in `claims_cases`, and its source files must be linked in `claim_documents` with their file paths in the private storage bucket.

```http
POST /api/rfi/generate/
Content-Type: application/json
X-API-Key: YOUR_RFI_API_KEY
```

```json
{
  "case_number": "YOUR-CASE-NUMBER"
}
```

You can send `case_id` instead, or send both identifiers. The endpoint checks for an existing RFI first and returns that record without reprocessing. Otherwise it resumes the case from its current supported stage.

## Upload documents and run the entire pipeline in one request

Send `multipart/form-data` to `POST /api/rfi/generate/` with:

- `case_number`: a new or eligible existing case number.
- `files`: one or more PDF, PNG or JPG files. Add multiple fields with the same name `files`.
- `replace`: optional `true` when replacing an existing same-named file for a case eligible for reprocessing.

In Postman, use `Body` -> `form-data`, add `case_number` as text and each document as a `files` file field. Each document is limited to 50 MB. Use the same filename when replacing a blurred or unreadable scan so the existing document record is updated rather than adding a second copy.

Example PowerShell for an existing case is easier with Postman because it supports repeated multipart file fields. A request with a new case can instead upload documents directly and create the Supabase case record automatically.

## Human review

When the OCR stage returns `PENDING_HUMAN_REVIEW`, the response includes the case number and pending review count. Retrieve the review items first with `GET /api/pipeline/review/?case_number=YOUR-CASE-NUMBER` using `X-API-Key`. The response lists each document, page, block ID, extracted text and confidence. Submit the reviewer decisions to `POST /api/pipeline/review/` with the same header:

```json
{
  "case_number": "YOUR-CASE-NUMBER",
  "reviewer": "Reviewer ID",
  "decisions": [
    {
      "doc_id": "DOCUMENT-UUID",
      "page": 1,
      "block_id": "PAGE1_BLOCK1",
      "action": "CONFIRM"
    }
  ]
}
```

Supported actions are `CONFIRM`, `EDIT` and `UNREADABLE`. An `EDIT` decision must include the corrected `text`. When all reviewable blocks have decisions, the API resumes PII masking, extraction, package matching and RFI generation.

When the pipeline returns `RFI_RESCAN_REQUIRED`, the response includes `rescan_documents` with the affected filenames and reasons. Upload each clearer replacement document using the same filename and `replace=true`. The case resumes from OCR.

## Tests

Run from this folder:

```powershell
python check_project_layout.py
python backend\manage.py check
python backend\manage.py test rfi_api
pytest -q
```

The unit test suite does not contact live Supabase, Gemini or a PaddleOCR model. A live end-to-end test requires configured Supabase tables and private buckets, working service-role permissions, a Gemini API key, an installed PaddlePaddle runtime and real or de-identified test documents.

The API currently executes the pipeline synchronously. Long-running production workloads should be moved to a background job worker with a job identifier and status endpoint. RFI content is generated as a draft and must be reviewed by an authorized person; package and investigation mappings still require clinical and policy validation before production use.

## Sprint 3 policy document processing (Phase 1)

The reusable policy PDF processor lives in `backend/policy_intelligence/document_processing.py`. It extracts selectable text per page with PyMuPDF and preserves each page number as evidence. Pages with fewer than 40 selectable characters are rendered and sent to an OCR provider; the default adapter lazily reuses the existing PaddleOCR engine. Applications can pass their own provider implementing `extract_text(image: bytes, *, page_number: int) -> str`.

Selectable text and OCR text are stored separately on each page so OCR does not overwrite the PDF's original text layer. `PolicyDocumentText.combined_text` includes page markers and uses OCR output when available. This phase only processes document text; it does not extract or classify clauses, persist policy versions, or expose a policy API.

Example:

```python
from backend.policy_intelligence.document_processing import extract_policy_pdf

document = extract_policy_pdf(r"C:\policies\policy.pdf")
for page in document.pages:
    print(page.page_number, page.extraction_method, page.text)
```

Run the focused tests from the project root:

```powershell
python -m pytest -q tests\test_policy_document_processing.py
```
