# ClaimReview — Complete Windows Setup & Project Guide

This guide explains how a new developer on Windows can clone, configure, install, and run the complete **ClaimReview** healthcare prior-authorization platform locally (React + Vite frontend, Django REST backend, background OCR/PII/extraction workers, and Supabase storage/database).

---

## 1. Project Introduction

**ClaimReview** is an end-to-end healthcare insurance prior-authorization and medical claim admissibility review system designed around two connected web workflows:

1. **Medical Coordinator (Hospital Uploader) Workflow**
   - Authenticated coordinators upload patient medical documents (and optional patient photographs) into a case.
   - A durable job queue runs document-by-document **OCR**, flags low-confidence text blocks for coordinator correction, and requests targeted **page rescans** for blurry/unusable scans.
   - Once cleared, the pipeline runs **PII redaction**, **AI clinical fact extraction**, **package matching**, and **Missing Document RFI generation/fulfilment**.
2. **Reviewer Workflow (Insurance Review & Decision Support)**
   - Every case saved by a Coordinator automatically appears in the **Reviewer Dashboard** (`PROCESSING` while jobs are running, `READY FOR REVIEW` once Team 1/2/4 results are ready, or `PROCESSING FAILED` if a stage fails).
   - Reviewers open **Case Review Details** to inspect Case Information, Policy Information, Hospital & Admission details, **Team 2** Evidence & Clinical Findings, **Team 4** Admissibility Confidence scores, record a reasoned recommendation (**Recommend Approval**, **Recommend Rejection**, or **Request Additional Information**), and navigate to the **Citation Window** integration point (under development by Team 3).

---

## 2. Technology Stack

Confirmed directly from `frontend/package.json`, `requirements.txt`, and `backend/`:

### Frontend
- **React** `^19.3.1` (`react`, `react-dom`)
- **Vite** `^8.4.0` (`@vitejs/plugin-react` `^6.3.0`)
- **Tailwind CSS** `^4.3.5` (`@tailwindcss/vite` `^4.3.5`)
- **React Router** `^7.18.7` (`react-router-dom`)
- **Lucide React** `^1.92.0` (UI icons)
- **Axios** `^1.22.0` & Fetch-based `apiClient.js` with HTTP-only cookie JWT refresh & CSRF handling
- **ESLint** `^10.15.0` (`eslint-plugin-react-hooks`, `eslint-plugin-react-refresh`)

### Backend
- **Python** `3.12+` (verified locally on Python `3.12.10`; `Dockerfile` uses `python:3.12-slim`)
- **Django** `>=5.2,<6.0` & **Django REST Framework** `>=3.16,<4.0`
- **django-cors-headers** `>=4.6,<5.0`
- **Gunicorn** `>=23.0,<24.0` (production container WSGI server)
- **Pytest** `>=8.0,<10.0` & **pytest-django** `>=4.9,<5.0`

### Database & Storage
- **Supabase** (`supabase>=2.0,<3.0`): PostgreSQL tables (`claims_cases`, `claim_documents`, `rfi_records`, `rfi_missing_doc_responses`, `document_review_tasks`, `uploader_audit_logs`, `reviewers`, `reviewer_invitations`, `reviewer_refresh_tokens`, `package_matching_records`) and private Storage buckets (`raw-medical-docs`, `processed-previews`, `policy-documents`).
- **Django Local/Runtime DB**: SQLite (`backend_runtime.sqlite3`) by default when `DATABASE_URL` is unset, or PostgreSQL (`psycopg[binary]>=3.2,<4.0`) when `DATABASE_URL` is configured. Used for `ProcessingJob` queue state and Team 1 `policy_intelligence` models.

### Document Processing & AI/ML Engines
- **OCR**: `paddlepaddle==3.2.0`, `paddleocr==3.2.0`, `opencv-contrib-python==4.10.0.84`, `pdf2image>=1.17`, `PyMuPDF>=1.24`, `pdfplumber>=0.11`, `Pillow>=10.0`, `numpy>=1.26,<2.0`
- **PII Protection (`squad2_pii`)**: Rule-based + optional spaCy NER masking (`en_core_web_sm`) and optional PaddleOCR/Tesseract image re-verification
- **Clinical Fact Extraction (`squad3_extractor`)**: `google-genai>=3.7,<4.0` (Gemini API) + `pydantic>=2.10,<3.0` structured schemas
- **Policy Intelligence (`backend/policy_intelligence`)**: Policy PDF parsing, clause extraction, and approval workflow
- **Matching & Scoring Engines**: Rule/semantic policy matching (`sprint-3-team-2`), Sprint 2 package matching (`sprint-2-team2`), and deterministic Admissibility Confidence scoring (`sprint-3-team-4`)

### Authentication & Integration
- **PyJWT** `>=2.8,<3.0` (`HS256`) stored in HTTP-only cookies (`claimreview_access`, `claimreview_refresh`) with rotating refresh tokens, Django password hashing, CSRF protection, and role-based access control (`ADMIN`, `REVIEWER`, `UPLOADER`).

---

## 3. Complete Project Structure

Actual top-level folders in the repository:

| Folder / File | Responsibility |
| :--- | :--- |
| `frontend/` | React + Vite + Tailwind CSS web application (Login, Registration, Admin Console, Medical Coordinator Uploader Dashboard & Case Workspace, Reviewer Dashboard & Case Review Details). |
| `backend/` | Django REST API project (`config/` settings/URLs, `auth_api/` cookie-JWT auth & invitations, `uploader/` job queue & coordinator APIs, `rfi_api/` RFI & reviewer endpoints, `integration/` pipeline & reviewer aggregation service, `policy_intelligence/` Team 1 clause extraction & approval). |
| `OCR_reader/` | PaddleOCR pipeline (`ocr_pipeline.py`) and Supabase page/block processor (`supabase_runner.py`), including single-page replacement and quality gating. |
| `squad2_pii/` | PII detection and redaction (`pii_shield.py`, `db_runner.py`) for text JSON and preview PNG masking before clinical extraction. |
| `squad3_extractor/` | Gemini-based structured extraction (`extractor.py`, `db_runner.py`, `schemas.py`) producing clinical diagnoses, procedures, and dates from masked text. |
| `orchestrator/` | Intake, human review helpers, and shared file validation utilities (`common.py`, `intake.py`, `human_review.py`). |
| `sprint-2-team1/` | Sprint 2 Team 1 SQLite/catalog data & package reference scripts. |
| `sprint-2-team2/` | Package matching engine (`pkg_engine/`) and Supabase runner verifying mandatory/conditional document completeness. |
| `Team-3_M2,M3,M4/` | Missing-document RFI generation (`services/rfi_generator.py`), HTML rendering, and `rfi_records` repository. |
| `sprint-3-team-2/` | Evidence-to-Policy matching engine (`policy_matching/`) comparing Team 1 approved policy clauses against clinical findings. |
| `sprint-3-team-4/` | Admissibility Confidence Engine (`admissibility_engine/`) computing scores (`0–100`), breakdowns, justifications, and flags. |
| `supabase/` | SQL migrations (`supabase/migrations/`) for schema tables, RLS lockdown policies, reviewer auth, and uploader workflow tables. |
| `database/` | Additional SQL schema & permissions scripts (e.g., `package_matching_records`). |
| `docs/` | Architecture, API contracts, database schema, security checklists, and development setup docs. |
| `sample_data/` & `tests/` | Sample datasets and root integration API tests (`tests/test_policy_integration_api.py`). |

---

## 4. Windows Prerequisites

Install and verify these tools before setting up the project:

1. **Windows 10 or Windows 11 (64-bit)**
2. **Git for Windows** — clone the repository and manage branches:
   ```powershell
   git --version
   ```
3. **Node.js (LTS v20+ / v22+ / v24+) and npm** — required for Vite + React frontend (`node v24.19.0` and `npm 11.17.0` verified locally):
   ```powershell
   node --version
   npm --version
   ```
4. **Python 3.12 (64-bit)** — matches `Dockerfile` (`python:3.12-slim`) and `paddlepaddle==3.2.0` (`Python 3.12.10` verified locally):
   ```powershell
   python --version
   ```
   *(If `py` launcher is installed, `py -3.12 --version` can select Python 3.12 explicitly.)*
5. **Poppler for Windows** *(required when uploading PDFs for OCR)* — `pdf2image` requires Poppler's `bin` folder either on `PATH` or referenced via `POPPLER_PATH` in `.env`.
6. **Optional for live PII NER/image verification (`squad2_pii`)**:
   - spaCy model `en_core_web_sm` (if running live PII without `PII_ALLOW_NO_NER=1`)
   - Tesseract OCR binary on `PATH` (optional extra image verifier; PaddleOCR also verifies images when `OCR_reader` is installed)
7. **VS Code** (recommended IDE) and **Authorized Supabase Project + Gemini API Key** (for live OCR/PII/LLM processing).

---

## 5. Download the Project

Open Windows **PowerShell** and run:

```powershell
git clone https://github.com/SanuRaj-svj/EPAM-COE-web-project-work.git
cd EPAM-COE-web-project-work
```

Check out the working branch if needed:

```powershell
git checkout feature/sprint1-sprint2-integration
```

To open the repository in Visual Studio Code:

```powershell
code .
```

---

## 6. Configure Environment Variables

Environment files contain credentials and **must never be committed**.

### Backend `.env` (Repository Root)

Copy `.env.example` into a new root `.env` file from the repository root (`EPAM-COE-web-project-work\.env`):

```powershell
Copy-Item .env.example .env
```

Inspect `.env.example` and replace placeholders with your **authorized** project credentials (obtain API keys and Supabase keys from your project administrator — never reuse or commit someone else's secrets):

#### Required Variables (Core Backend & Live Integration)

| Variable | Description | Where to Obtain / Example |
| :--- | :--- | :--- |
| `DJANGO_SECRET_KEY` | Django cryptographic secret key | Generate a long random string |
| `DJANGO_DEBUG` | `true` for local dev, `false` for production | `true` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames | `127.0.0.1,localhost,testserver` |
| `RFI_API_KEY` | API key protecting `/api/rfi/generate/` service endpoints | Set a random secret token |
| `JWT_SECRET_KEY` | Signing secret for cookie-based JWT tokens | Set a separate long random string |
| `AUTH_COOKIE_SECURE` | Set `false` for local HTTP `localhost`, `true` for HTTPS | `false` (local dev) / `true` (prod) |
| `CORS_ALLOWED_ORIGINS` | Allowed frontend origins | `http://127.0.0.1:5173,http://localhost:5173` |
| `CSRF_TRUSTED_ORIGINS` | Trusted CSRF origins | `http://127.0.0.1:5173,http://localhost:5173` |
| `SUPABASE_URL` | Primary Supabase project URL (backend-only) | Supabase Project Settings -> API |
| `SUPABASE_SERVICE_KEY` | Primary Supabase `service_role` key (**backend-only, never expose to frontend**) | Supabase Project Settings -> API |
| `GEMINI_API_KEY` | Gemini API key for Squad 3 clinical extraction & Team 1 LLM extraction | Google AI Studio / project admin |

#### Optional / Pipeline-Specific Variables

| Variable | Default / Purpose |
| :--- | :--- |
| `DATABASE_URL` | Optional PostgreSQL DSN. Leave blank in local dev to use local SQLite (`backend_runtime.sqlite3`). |
| `DATABASE_CONN_MAX_AGE` | Default `0`. |
| `TEAM2_SUPABASE_URL` & `TEAM2_SUPABASE_SERVICE_KEY` | Optional if Team 2 uses a separate Supabase project; leave blank to share the primary Supabase client. |
| `GEMINI_MODEL` | Default `gemini-3.5-flash-lite` (`.env.example`). |
| `OCR_DEVICE` / `OCR_LANG` / `OCR_TMP_DIR` | Defaults: `cpu`, `en`, system temp dir. |
| `POPPLER_PATH` | Full Windows path to Poppler `bin` folder (e.g., `C:\poppler\Library\bin`) if not on `PATH`. |
| `UPLOADER_SPAWN_LOCAL_WORKER` | `true` in debug to auto-spawn a background worker per upload (we still recommend running the `--watch` worker terminal in Section 10). |
| `POLICY_OCR_PROVIDER`, `POLICY_OCR_DEVICE`, `POLICY_OCR_LANG`, `POLICY_OCR_MIN_TEXT_CHARACTERS`, `POLICY_OCR_RENDER_SCALE`, `POLICY_OCR_RETRY_SCALE`, `POLICY_OCR_MIN_CONFIDENCE`, `POLICY_LLM_MAX_ATTEMPTS` | Team 1 Policy Intelligence OCR/LLM parameters (pre-configured in `.env.example`). |
| `PII_ALLOW_NO_NER` / `PII_VERIFY_IMAGES` | Optional dev flags for `squad2_pii` (`1` disables hard fail if spaCy NER isn't installed; `0` skips masked image OCR verification). Keep enabled (`unset`) in real healthcare testing. |

### Frontend Environment Variables (`frontend/.env.local`, Optional)

By default, **no `.env` file is required inside `frontend/`** for local development because `frontend/vite.config.js` proxies all `/api/*` calls to `http://127.0.0.1:8000`, keeping auth cookies same-origin on `http://localhost:5173`.

If needed, you may optionally create `frontend/.env.local` (ignored by `frontend/.gitignore`):

```env
# Leave blank when using Vite's /api proxy on http://localhost:5173
VITE_API_BASE_URL=

# Developer-only offline demo mode for Reviewer UI (ignored in production builds)
VITE_REVIEWER_SAMPLE_MODE=false
```

> **Security Reminder:** Never put `SUPABASE_SERVICE_KEY`, `GEMINI_API_KEY`, or `JWT_SECRET_KEY` inside any `VITE_*` frontend variable. All secret keys live strictly in the backend `.env`.

---

## 7. Backend Installation – Windows

Run all backend commands from the repository root (`EPAM-COE-web-project-work`):

1. **Create and activate the Python virtual environment:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   If PowerShell blocks `Activate.ps1` due to execution policy, enable scripts for the **current terminal session only**:
   ```powershell
   Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope Process
   .\.venv\Scripts\Activate.ps1
   ```

2. **Upgrade pip and install Python dependencies:**
   ```powershell
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```
   *(Optional, for full local PII NER masking in `squad2_pii`:)*
   ```powershell
   python -m pip install spacy
   python -m spacy download en_core_web_sm
   ```

3. **Verify Django configuration and apply Django database migrations:**
   ```powershell
   python backend\manage.py check
   python backend\manage.py migrate
   ```
   - With `DATABASE_URL` empty in `.env`, `migrate` creates local `backend_runtime.sqlite3` with `ProcessingJob` (`uploader`) and Team 1 `policy_intelligence` tables.

4. **Bootstrap your first Admin account (requires live Supabase `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, and applied Supabase auth migration):**
   ```powershell
   python backend\manage.py create_admin_reviewer `
     --email admin@hospital.org `
     --full-name "Admin User" `
     --contact-number "9999999999" `
     --organization "City Hospital" `
     --department "Administration"
   ```
   After logging in as `ADMIN` on the web UI (`/admin`), you can invite/create **Medical Coordinator (`UPLOADER`)** and **Reviewer (`REVIEWER`)** accounts from the Admin Console.

---

## 8. Frontend Installation – Windows

1. **Navigate to the `frontend/` directory:**
   ```powershell
   cd frontend
   ```

2. **Install exact dependencies using the committed `package-lock.json`:**
   ```powershell
   npm ci
   ```

3. **Run lint and verify production build (optional check before starting):**
   ```powershell
   npm run lint
   npm run build
   ```

4. **Start the Vite development server:**
   ```powershell
   npm run dev
   ```
   The frontend runs at `http://localhost:5173` (or `http://127.0.0.1:5173`).

---

## 9. Database and Supabase Setup

ClaimReview uses two persistence layers:

1. **Supabase PostgreSQL + Private Storage** (canonical storage for cases, medical documents, OCR/PII/extraction outputs, review tasks, RFIs, package matching, and reviewer/coordinator accounts).
   - **Backend connection**: Uses `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` from the root `.env` (`backend/integration/service.py`).
   - **Migrations** in `supabase/migrations/` (to be reviewed/applied by the project database administrator via Supabase CLI or SQL Editor; **do not run destructive resets against shared databases**):
     - `20261030104628_remote_schema.sql` — Base `claims_cases`, `claim_documents` tables and enums
     - `20261203000001_create_rfi_records.sql` & `20261203000002_extend_rfi_records.sql` — `rfi_records`
     - `20261203000003_create_package_matching_records.sql` — `package_matching_records`
     - `20261203000004_lock_down_medical_data.sql` — Row-Level Security & `service_role` lockdown
     - `20261210000001_create_reviewer_auth.sql` — `reviewers`, `reviewer_invitations`, `reviewer_refresh_tokens`
     - `20261216000001_uploader_workflow.sql` — `UPLOADER` role constraint, `active_processed_storage_path`, `document_review_tasks`, `rfi_missing_doc_responses`, `uploader_audit_logs`
   - **Required Private Supabase Storage Buckets** (keep public access **disabled** on all three):
     - `raw-medical-docs` — Original Coordinator uploads & active replacement PDFs/images
     - `processed-previews` — Temporary preprocessed page previews, snippet crops, and masked preview PNGs
     - `policy-documents` — Original Team 1 policy PDF documents

2. **Django Database (`backend_runtime.sqlite3` locally, or `DATABASE_URL` PostgreSQL):**
   - Managed via `python backend\manage.py migrate`. Stores `uploader.ProcessingJob` queue state and `policy_intelligence` clause/document tables.

---

## 10. Run the Complete Project

Open separate PowerShell terminals so the API, UI, and background worker run concurrently:

### Terminal 1 — Backend Django Server
From repo root (`EPAM-COE-web-project-work`):
```powershell
.\.venv\Scripts\Activate.ps1
python backend\manage.py runserver 127.0.0.1:8000
```
- API & Health Check URL: `http://127.0.0.1:8000/api/health/`

### Terminal 2 — Frontend Vite Dev Server
From `EPAM-COE-web-project-work\frontend`:
```powershell
npm run dev
```
- Web App URL: `http://localhost:5173` (Vite proxies `/api` requests automatically to `http://127.0.0.1:8000`).

### Terminal 3 — Document Processing Worker (Required for Live Case Pipeline)
From repo root (`EPAM-COE-web-project-work`):
```powershell
.\.venv\Scripts\Activate.ps1
python backend\manage.py process_uploader_jobs --watch --interval 5 --limit 20 --retry-failed
```
- Continuously processes `ProcessingJob` tasks: Document OCR (`OCR_reader`), Single-page rescan reprocessing, PII masking (`squad2_pii`), Clinical extraction (`squad3_extractor`), Package Matching (`sprint-2-team2`), RFI evaluation (`Team-3_M2,M3,M4`), and Team 1/2/4 reviewer persistence (`backend/integration/reviewer_service.py`).

### Terminal 4 — Team 1 Policy Extraction Jobs *(Only needed when queuing new Policy PDFs)*
From repo root (`EPAM-COE-web-project-work`):
```powershell
.\.venv\Scripts\Activate.ps1
python backend\manage.py process_policy_jobs --limit 10 --retry-failed
```

*(Note: `docker-compose.yml` is also provided at the repo root if running containerized PostgreSQL + `web` + `worker` + `uploader_worker` in Linux/Docker environments.)*

---

## 11. Complete Application Workflow

1. **Coordinator Login (`UPLOADER`)**: A Medical Coordinator logs in at `/login` and lands on `/dashboard`.
2. **Document & Patient Photo Upload**: In `/upload`, the coordinator enters the case number, optionally attaches a Patient Photograph (`PATIENT_PHOTO`), attaches medical documents (PDF/PNG/JPG), and submits (`POST /api/uploader/cases/upload/`).
3. **Immediate Case Persistence & Dual Visibility**:
   - Backend saves one canonical `claims_cases` record (`case_id`), creates `claim_documents` rows, queues `DOCUMENT_OCR` jobs (`ProcessingJob`), and returns `202 Accepted`.
   - The case immediately appears in the **Reviewer Dashboard** (`/reviewer`) with status **`PROCESSING`**.
4. **OCR Worker & Coordinator Corrections**:
   - Worker runs `OCR_reader` (`PaddleOCR`). If low-confidence OCR blocks or blurry pages occur, tasks appear in **Text Corrections** (`/text-corrections`) or **Rescan Requests** (`/rescan-requests`) so the Coordinator can fix blocks or replace a single page without re-uploading the whole PDF.
5. **PII Protection (`squad2_pii`)**: Once OCR tasks resolve, `squad2_pii` masks sensitive personal information across text and preview images.
6. **Clinical Extraction (`squad3_extractor`)**: Extracts diagnoses, procedures, and admission/discharge dates into `master_fhir_bundle_json` via Gemini.
7. **Policy & Evidence Evaluation (Teams 1, 2, 4)**:
   - Team 1 provides approved policy clauses (`policy_intelligence`).
   - Sprint 2 Team 2 & Team 3 evaluate package completeness and generate Missing Document RFIs if needed (resolved under `/missing-documents` on the same `case_id`).
   - Sprint 3 Team 2 (`sprint-3-team-2`) matches clinical findings against Team 1 policy clauses.
   - Sprint 3 Team 4 (`sprint-3-team-4`) calculates the explainable Admissibility Confidence score (`0–100`).
8. **Reviewer Dashboard (`/reviewer`)**: Live polling detects completion and updates the case status to **`READY FOR REVIEW`** (or **`PROCESSING FAILED`** if processing fails).
9. **Case Review Details (`/reviewer/cases/:caseId`)**:
   - Clicking **Inspect Case** opens the single-case workspace with 7 sections inside the far-left dark-blue sidebar (`CASE REVIEW`):
     1. **Case Information** (default)
     2. **Policy Information**
     3. **Hospital & Admission**
     4. **Evidence & Clinical Findings**
     5. **Admissibility Confidence**
     6. **Reviewer Decision** (persists recommendation + reason + remarks via `POST /api/reviewer/cases/<case_id>/decision/`)
     7. **Citation Window** (currently an in-workspace integration placeholder — actual PDF/evidence passage highlighting is being built by **Team 3** and will plug into `CitationWindowSection.jsx`).

---

## 12. Common Windows Errors & Troubleshooting

| Issue | Cause / Fix on Windows |
| :--- | :--- |
| **`python` is not recognized** | Install Python 3.12 (64-bit) with **"Add python.exe to PATH"** checked, or invoke via `py -3.12`. Restart PowerShell after installation. |
| **`Activate.ps1 cannot be loaded because running scripts is disabled`** | Run `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope Process` in the current PowerShell window, then run `.\.venv\Scripts\Activate.ps1`. |
| **Port `8000` or `5173` already in use** | Identify and stop the conflicting process (`netstat -ano \| findstr :8000`) or pass an alternate port cleanly (update Vite proxy if changing Django port). |
| **`Missing server-side Supabase settings` / Django ImproperlyConfigured** | Confirm `.env` exists in the **repository root** (not inside `backend/` or `frontend/`), `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` are set, and `python backend\manage.py check` runs from the repo root. |
| **`MissingBucket` / Storage permission errors (403/404)** | Ensure private buckets `raw-medical-docs`, `processed-previews`, and `policy-documents` exist in Supabase Storage and you are using the `service_role` key (backend only). |
| **`PDFPageCountError` / Poppler error on PDF upload** | Install Poppler for Windows and set `POPPLER_PATH=C:\path\to\poppler\bin` in `.env`. |
| **PaddleOCR slow first run or model download error** | `paddleocr==3.2.0` downloads OCR model weights on first run. Ensure internet access on initial execution; if interrupted, clear the partial Paddle cache (`%USERPROFILE%\.paddleocr` / `%USERPROFILE%\.paddlex`) and retry. |
| **`NERUnavailableError` during PII stage** | Install `spacy` and `en_core_web_sm` (`python -m spacy download en_core_web_sm`). Only set `PII_ALLOW_NO_NER=1` for rules-only local testing with synthetic data. |
| **Uploaded cases stay stuck at `PROCESSING`** | Start Terminal 3 (`python backend\manage.py process_uploader_jobs --watch --interval 5 --limit 20 --retry-failed`). Also verify `python backend\manage.py migrate` was run. |
| **401 / CSRF errors between Frontend (`5173`) and Backend (`8000`)** | Access the frontend via `http://localhost:5173` matching `CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS` in `.env`, set `AUTH_COOKIE_SECURE=false` for local HTTP development, and leave `VITE_API_BASE_URL` blank so Vite proxies `/api`. |
| **`npm ci` fails due to locked files or cache** | Close any running Vite dev server/IDE file locks inside `frontend\node_modules`, verify `node -v`, and re-run `npm ci` inside `frontend\`. |

---

## 13. Developer Commands Reference

Run Python commands from repository root (`EPAM-COE-web-project-work` with `.venv` active); run npm commands inside `frontend\`.

| Task | Command |
| :--- | :--- |
| Install backend dependencies | `python -m pip install -r requirements.txt` |
| Run Django system check | `python backend\manage.py check` |
| Apply Django migrations | `python backend\manage.py migrate` |
| Bootstrap first Admin user | `python backend\manage.py create_admin_reviewer --email admin@hospital.org --full-name "Admin" --contact-number "9999999999" --organization "Hospital" --department "Admin"` |
| Start Django API server | `python backend\manage.py runserver 127.0.0.1:8000` |
| Start Document Worker (watch mode) | `python backend\manage.py process_uploader_jobs --watch --interval 5 --limit 20 --retry-failed` |
| Run Policy Extraction jobs | `python backend\manage.py process_policy_jobs --limit 10 --retry-failed` |
| Install frontend dependencies | `npm ci` *(in `frontend\`)* |
| Start Vite dev server | `npm run dev` *(in `frontend\`)* |
| Run frontend lint | `npm run lint` *(in `frontend\`)* |
| Build frontend production bundle | `npm run build` *(in `frontend\`)* |
| Run Backend / Auth / Uploader / Team 1 tests | `python -m pytest backend\rfi_api\tests.py backend\auth_api\tests.py backend\uploader\tests.py tests\test_policy_integration_api.py -v` |
| Run Team 2 Matching tests | `cd sprint-3-team-2; ..\.venv\Scripts\python.exe -m pytest tests` |
| Run Team 4 Confidence tests | `cd sprint-3-team-4; ..\.venv\Scripts\python.exe -m pytest tests` |

---

## 14. Important Security Notes

- **Never commit `.env`, `.env.local`, private keys, or API tokens.** Only `.env.example` (with placeholder values) belongs in Git.
- **Never expose `SUPABASE_SERVICE_KEY` or `GEMINI_API_KEY` in `frontend/` code or `VITE_*` variables.** All Supabase Storage/DB calls are mediated by the Django backend.
- **Never commit `.venv/`, `venv/`, `node_modules/`, `backend_runtime.sqlite3`, or `__pycache__/`.**
- **Do not commit real patient medical PDFs/images.** Use synthetic non-PHI test documents during local development.
- Access to Coordinator (`/api/uploader/*`), Reviewer (`/api/reviewer/*`), and Admin (`/api/auth/invitations/*`) endpoints is strictly enforced on the backend via HTTP-only JWT cookies, CSRF verification, and role checks (`UPLOADER`, `REVIEWER`, `ADMIN`).

---

## 15. Project Status and Team Responsibilities

| Team | Responsibility | Integration Status |
| :--- | :--- | :--- |
| **Team 1** | Policy & Clause Extraction (`backend/policy_intelligence/`) | Completed; feeds approved clauses and policy metadata to Reviewer Details & Team 2. |
| **Team 2** | Evidence-to-Policy Matching (`sprint-3-team-2/`) & Sprint 2 Package Matching (`sprint-2-team2/`) | Completed; provides finding match statuses, evidence strength, missing evidence, and compliance checks. |
| **Team 3** | Evidence Viewer & Citations | **In progress / Pending integration.** Reserved inside `CaseReviewDetailPage.jsx` -> `?section=citations` (`CitationWindowSection.jsx`). |
| **Team 4** | Admissibility Confidence Engine (`sprint-3-team-4/`) | Completed; provides explainable `0–100` score, component breakdowns, justification points, and flags. |
| **Team 5** | Reviewer Dashboard & End-to-End Integration | Completed for Reviewer Dashboard (`/reviewer`), Coordinator-to-Reviewer live status workflow, Case Review Details (`/reviewer/cases/:caseId` with left-sidebar section navigation), and Reviewer Decision persistence (`/api/reviewer/cases/<case_id>/decision/`). |
