# AI-Assisted Prior Authorization Intelligence & Fraud Risk Detection System

An EPAM Center of Excellence (COE) team project focused on improving the medical-document and health-insurance prior-authorization workflow. The system combines document processing, privacy protection, clinical-data extraction, NHA Health Benefit Package matching, document-completeness checks, and automated Request for Information (RFI) generation.

The repository contains the Sprint 1 document-processing pipeline and the Sprint 2 package-matching and backend-integration modules. The components are organized by team and connected through shared Supabase data contracts and an orchestration layer.

> **Project status:** Academic/prototype implementation. AI-generated or rule-based results are intended to support human review. They must not be treated as a substitute for clinical judgement, insurer policy, or an authorized claim decision.

---

## Table of contents

- [Problem statement](#problem-statement)
- [What the system does](#what-the-system-does)
- [End-to-end workflow](#end-to-end-workflow)
- [Repository structure](#repository-structure)
- [Technology stack](#technology-stack)
- [Shared data layer](#shared-data-layer)
- [Sprint 1: medical-document processing](#sprint-1-medical-document-processing)
- [Sprint 2: package matching and RFI workflow](#sprint-2-package-matching-and-rfi-workflow)
- [Backend API](#backend-api)
- [Local development setup](#local-development-setup)
- [Configuration and secrets](#configuration-and-secrets)
- [Privacy and responsible use](#privacy-and-responsible-use)
- [Development notes](#development-notes)

---

## Problem statement

Hospital insurance desks and claim reviewers often need to read multiple medical documents, identify the relevant diagnosis and procedure, select an applicable health-benefit package, and verify that all required investigations and supporting documents are present. Manual processing can be slow and can lead to incorrect package selection, incomplete submissions, and repeated clarification requests.

This project is designed to assist that workflow by turning incoming medical documents into structured, privacy-conscious information and using that information to support package matching, completeness review, and RFI preparation.

## What the system does

### Sprint 1 — document intelligence

- Accepts medical documents such as discharge summaries, prescriptions, and laboratory reports.
- Uses OCR to read scanned documents and extract text from digital documents.
- Routes uncertain OCR output for human review instead of silently treating it as reliable.
- Detects and masks patient-identifying information before downstream clinical extraction.
- Extracts supported clinical facts, such as diagnoses, procedures, and documented admission/discharge dates, into structured JSON.
- Stores case and document processing information in Supabase.

### Sprint 2 — prior-authorization intelligence

- Uses diagnosis and clinical information to identify a relevant NHA Health Benefit Package.
- Checks package-related mandatory investigations and supporting-document requirements.
- Identifies missing or unverified documents and investigations.
- Places cases requiring review into the shared review workflow.
- Generates an RFI payload for the hospital/insurance desk when required information is missing.
- Persists RFI records in Supabase through the Team 3 backend integration.

The system is split across team-owned modules. The root-level orchestrator coordinates the Sprint 1 processing stages, while the Sprint 2 backend provides the API and integration boundary for package-review and RFI operations.

## End-to-end workflow

```mermaid
flowchart TD
    A[Medical documents received] --> B[Case and document intake]
    B --> C[OCR Reader - PaddleOCR]
    C --> D{OCR confidence / review required?}
    D -->|Yes| E[Human review or rescan]
    E --> C
    D -->|No| F[PII Shield - redact identifiers]
    F --> G[Clinical information extraction]
    G --> H[Structured clinical facts]
    H --> I[Sprint 2 package matching]
    I --> J[Verify mandatory investigations and documents]
    J --> K{Information complete?}
    K -->|Yes| L[Ready for next authorization review]
    K -->|No| M[Create RFI payload]
    M --> N[Persist RFI in Supabase]
    N --> O[Hospital / reviewer follow-up]

    DB[(Supabase Storage + PostgreSQL)]
    B -. case and document records .-> DB
    C -. OCR output and stage .-> DB
    F -. masked output .-> DB
    G -. extracted facts .-> DB
    I -. package and review data .-> DB
    N -. RFI record .-> DB
```

At a high level, the Sprint 1 processing stages are tracked using the case pipeline state. The documented states include:

`PENDING_OCR` → `PENDING_PII` → `PENDING_FHIR`

A poor-quality scan can be routed to `RFI_RESCAN_REQUIRED`. Human-review states may also pause processing until a reviewer confirms or corrects uncertain OCR output. Sprint 2 adds its own package-review and RFI records to the shared data workflow.

## Repository structure

The following reflects the top-level folders and files currently visible in the repository. Some team folders may contain additional module-specific files and setup instructions.

```text
EPAM-COE-web-project-work/
│
├── OCR_reader/             # Sprint 1: OCR and document image preprocessing
│
├── squad2_pii/             # Sprint 1: PII masking / privacy protection module
│
├── squad3_extractor/       # Sprint 1: clinical information extraction module
│
├── orchestrator/           # Sprint 1: intake, review gate, and pipeline coordination
│
├── sprint-2-team1/         # Sprint 2: NHA package research and reference data
│
├── sprint-2-team2/         # Sprint 2: package matching and document/investigation checks
│
├── Sprint-2_Team-3/        # Sprint 2: Django REST backend and integration layer
│
├── supabase/               # Supabase configuration and database migrations
│
├── package.json            # Root development dependency: Supabase CLI
├── package-lock.json
├── .gitignore
└── README.md
```

### Team responsibilities represented in the repository

| Area | Main responsibility |
|---|---|
| OCR Reader | Read scanned documents, preprocess pages, calculate OCR confidence, and produce OCR output. |
| PII Shield | Mask patient-identifying information in extracted text and page images. |
| Clinical Extractor | Convert redacted medical text into validated structured clinical facts. |
| Sprint 2 Team 1 | Research and maintain NHA Health Benefit Package reference data. |
| Sprint 2 Team 2 | Match clinical information to packages and verify required investigations/documents. |
| Sprint 2 Team 3 | Provide the Django REST API, integrate the Sprint 2 modules, and generate/persist RFI records. |
| Orchestrator | Coordinate the Sprint 1 stages and their hand-offs. |

## Technology stack

| Layer | Technologies / tools | Purpose |
|---|---|---|
| Main backend | Python, Django, Django REST Framework | API endpoints and integration services for Sprint 2. |
| OCR | PaddleOCR / PaddleX | Text recognition from scanned medical documents. |
| Document processing | PyMuPDF and image preprocessing utilities | Read digital PDFs and prepare scanned pages. |
| Clinical extraction | Google Gemini (configured in the extractor module) | Extract explicitly documented clinical facts into structured output. |
| Validation | Pydantic (extractor schemas) | Validate extracted clinical data. |
| Database and storage | Supabase PostgreSQL and Supabase Storage | Shared case, document, review, package, and RFI data. |
| Local infrastructure | Node.js, Supabase CLI, Docker | Manage and run the local Supabase development stack. |

Exact package versions and required environment variables should be taken from each module's dependency/configuration files. Do not assume that the root `package.json` installs the Python dependencies; it currently declares the Supabase CLI as a development dependency.

## Shared data layer

Supabase is used as the shared data layer between the independently developed modules.

### Sprint 1 records

The existing pipeline documentation describes these core tables:

- **`claims_cases`** — one record per case, including the pipeline stage and case-level OCR/sanitized bundle information.
- **`claim_documents`** — one record per uploaded document, including OCR output, redacted output, extracted clinical facts, processing status, and timestamps.

### Sprint 2 records

The Sprint 2 workflow also uses package-review and RFI persistence. The repository/project integration has referenced:

- **`investigation_review_queue`** — review queue records for investigation/document verification.
- **`rfi_records`** — generated RFI records associated with a case.

The exact columns and constraints are defined by the SQL migrations and the respective team modules. Review those migrations before changing table names, column names, or API payloads.

### Database migrations

The `supabase/` directory contains the Supabase project configuration and migrations. The Sprint 1 database design also documents privacy triggers that clear raw OCR values after a sanitized/redacted version is available:

- `purge_raw_pii_on_redaction`
- `purge_master_case_pii`

Use the checked-in migrations as the source of truth for the schema and trigger definitions.

## Sprint 1: medical-document processing

### 1. OCR Reader

The OCR Reader handles scanned documents and image-based pages. The existing project documentation identifies `OCR_reader/OCR.ipynb` as the Colab notebook entry point and describes the following processing steps:

1. Pick up cases waiting at `PENDING_OCR`.
2. Preprocess page images (for example, deskewing, contrast improvement, and noise/shadow cleanup).
3. Run PaddleOCR to recognize text and associate text with page regions.
4. Evaluate OCR confidence and route uncertain content for human review or rescan.
5. Store OCR output and advance the case to the next processing stage when it is ready.

The OCR notebook is designed for a Colab GPU workflow. Local execution requirements depend on the PaddlePaddle/PaddleOCR versions and the available hardware.

### 2. PII Shield

The PII Shield receives OCR output and masks patient-identifying fields before clinical extraction. The existing pipeline documentation lists examples such as names, addresses, phone numbers, Aadhaar, ABHA ID, medical-record numbers, date of birth, email, and PAN.

Redaction is applied to text and, where OCR bounding boxes are available, to page images. Clinical details needed for downstream processing—such as diagnoses, procedures, documented dates, and laboratory values—are retained according to the module's rules.

### 3. Clinical Extractor

The extractor processes redacted text and returns structured clinical information. The existing Sprint 1 implementation documentation describes:

- PyMuPDF for reading selectable text from digital PDFs.
- Gemini for extracting explicitly documented clinical facts.
- Pydantic schemas for validating the response.
- Conservative handling of absent or ambiguous information (for example, leaving an undocumented date as `null`).

Scanned PDFs should pass through the OCR Reader before text extraction; a PDF without a text layer cannot be treated as a normal text-based PDF.

### 4. Orchestrator

The `orchestrator/` module coordinates the Sprint 1 workflow, including intake, processing hand-offs, and human-review gates. The existing documentation identifies modules for intake, human review, review UI, pipeline coordination, and shared stage helpers.

The orchestrator is intended to call the team modules without modifying their source folders. Keep the orchestrator at the repository root unless its import paths and runtime loading logic are deliberately updated.

## Sprint 2: package matching and RFI workflow

Sprint 2 builds on the structured clinical information produced by document processing.

1. **Package reference data:** Team 1 maintains the NHA Health Benefit Package information used during matching.
2. **Package matching:** Team 2 evaluates the available diagnosis/clinical information against the package reference data.
3. **Completeness verification:** The matching workflow checks package-specific investigations and supporting documents and identifies missing or unverified items.
4. **Backend integration:** Team 3 exposes API endpoints and coordinates the matching/verification services through Django REST Framework.
5. **RFI generation:** When required information is missing, the backend prepares an RFI payload and saves the generated record in Supabase for follow-up.

The backend integration is kept separate from the package catalogue and matching implementation so that the API layer can coordinate the team modules without duplicating their business logic.

## Backend API

The Sprint 2 Team 3 backend has been exercised with the following endpoints:

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health/` | Basic backend health check. |
| `POST` | `/api/rfi/generate/` | Generate or retrieve an RFI for a submitted case using the integrated review workflow. |

Start the Django development server using the instructions in [Local development setup](#local-development-setup), then test the health endpoint:

```bash
curl http://127.0.0.1:8000/api/health/
```

The exact request fields, validation rules, and response shape for the RFI endpoint are defined by the current serializer/view implementation in `Sprint-2_Team-3`. Check those files before constructing a request; this README intentionally does not assume a request schema that may change during integration.

## Local development setup

The repository includes more than one runtime. The root folder manages Supabase development tooling, while the Sprint 2 backend is a Python/Django application. Run each component from its own directory and follow its dependency files.

### 1. Clone the repository

```bash
git clone https://github.com/SanuRaj-svj/EPAM-COE-web-project-work.git
cd EPAM-COE-web-project-work
```

### 2. Start the local Supabase stack (optional for hosted Supabase)

Prerequisites:

- Node.js and npm
- Docker Desktop running

Install the root development dependency and start Supabase:

```bash
npm install
npx supabase start
```

To recreate the local database from the checked-in migrations:

```bash
npx supabase db reset
```

Use the local credentials printed by the Supabase CLI when configuring the applications. When using a hosted Supabase project instead, configure its project URL and keys in the relevant module environment.

### 3. Set up the Sprint 2 Team 3 backend

Open a terminal in the backend folder:

```bash
cd Sprint-2_Team-3
```

Create and activate a virtual environment on Windows PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

On macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install the Python dependencies using the dependency file provided in that folder (commonly `requirements.txt`):

```bash
pip install -r requirements.txt
```

Create/configure the environment file expected by the backend settings. Add the Supabase project URL and server-side key required by the integration, along with any other values referenced in the module's settings. Do not commit this file.

Run Django checks and start the development server:

```bash
python manage.py check
python manage.py runserver
```

The API should then be available at `http://127.0.0.1:8000/`. Verify it using `GET /api/health/`.

> If your local Python version cannot install one of the OCR or ML dependencies, use a Python version supported by that dependency's pinned release. The Django backend and the OCR notebook may have different runtime requirements.

### 4. Run the document-processing modules

The OCR Reader is documented as a Google Colab notebook workflow at `OCR_reader/OCR.ipynb`, with GPU execution recommended for OCR. The PII Shield, extractor, and orchestrator should be run using the entry points and dependency instructions in their own folders. Configure their Supabase and model credentials before running them.

### 5. Run Sprint 2 team modules

The package reference-data and package-matching modules are maintained in `sprint-2-team1/` and `sprint-2-team2/`. Use each folder's current entry point and configuration. The Team 3 API expects the relevant Sprint 2 modules and Supabase schema to be available; starting Django alone does not automatically start every independent OCR or package-processing worker.

## Configuration and secrets

The modules may require credentials for Supabase and Google Gemini, depending on which stages are being run. Use the exact variable names read by each module's configuration code.

Typical configuration values include:

```dotenv
SUPABASE_URL=your_supabase_project_url
SUPABASE_SERVICE_ROLE_KEY=your_server_side_supabase_key
GEMINI_API_KEY=your_google_ai_api_key
```

These names are examples of the values commonly needed by this project; confirm the exact names in the relevant settings/configuration files before running a module. Never expose a Supabase service-role key or an AI-provider API key in frontend code, screenshots, public logs, or Git commits. Keep real `.env` files out of version control and use synthetic/sample patient documents for development.

## Privacy and responsible use

Medical documents can contain highly sensitive personal information. Follow these rules when developing, testing, or demonstrating the system:

- Use synthetic or explicitly approved test data whenever possible.
- Do not upload real patient records to public repositories, issue trackers, or unapproved external services.
- Keep Supabase storage buckets private and restrict access to authorized services/users.
- Pass redacted data to downstream clinical extraction wherever the workflow requires it.
- Do not store original PII in logs, review notes, or redaction audit records.
- Protect server-side credentials, especially the Supabase service-role key.
- Require a qualified human reviewer for uncertain OCR output and for consequential clinical/insurance decisions.

## Development notes

- **Shared schema first:** If a team changes a table, column, status, or JSON contract, coordinate the change with the other teams and update the Supabase migration and consuming adapter together.
- **Keep team boundaries clear:** Avoid copying one team's business logic into another team's backend. Prefer the existing adapter/service layer.
- **Do not guess API contracts:** Confirm request and response schemas from the current serializers and views.
- **Test each stage independently:** Validate OCR output, redaction, clinical extraction, package matching, completeness checks, and RFI persistence separately before running the full workflow.
- **Check pipeline state:** When a case appears stuck, inspect its current stage and related document/review records in Supabase before rerunning a processor.
- **Protect sample data:** Do not commit generated patient-level JSON, OCR output, masked images, secrets, or other runtime artifacts unless they are intended and approved for version control.

---

## Repository

[EPAM-COE-web-project-work](https://github.com/SanuRaj-svj/EPAM-COE-web-project-work)
