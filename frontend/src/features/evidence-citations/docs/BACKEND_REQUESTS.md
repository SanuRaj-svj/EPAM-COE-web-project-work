# Team 3 — Backend & Team 2 Integration Requests

This document records the exact backend, Supabase, and Team 2 data requirements discovered during repository inspection. Per Team 3 scope rules, no backend files, database tables, migrations, or RLS policies were modified.

---

## 1. Confirmed Repository State (Verified)

- **Backend API (`backend/`):** No endpoint currently exists at `GET /api/cases/{case_number}/evidence/` (or equivalent) to return Team 2 evidence/citation payloads for a case.
- **Supabase Migrations (`supabase/migrations/`):** The `policy_match_results` table is **not** present in the repository's `supabase/migrations/` files. A `definition.sql` DDL for `public.policy_match_results` was supplied separately, but its deployment status and RLS policies on the live Supabase project are unconfirmed.

---

## 2. Requested Backend / Team 2 Deliverables

1. **Authenticated Read-Only Evidence Endpoint (Preferred):**
   - Expose `GET /api/cases/{case_number}/evidence/` (authenticated via Team 5's existing reviewer session cookies / `apiRequest`).
   - Return the normalized Team 3 v1.0 contract (`schema_version`, `case_number`, `hospital`, `coordinate_system`, `clinical_facts[]`, `documents[]`) or the Team 2 payload that `evidenceAdapter.js` normalizes.
   - Ensure the endpoint enforces `REVIEWER` / `ADMIN` role authorization and never returns `raw_storage_path`, unmasked originals, or `preview_url`s that point to unmasked images.

2. **If `public.policy_match_results` (Supabase) Is Used as Backing Store:**
   - Confirm table existence in the target Supabase project, exact column names (`case_number`, `match_payload`), and RLS policies.
   - Do **not** expose `SUPABASE_SERVICE_KEY` to the browser. Either read `policy_match_results` on the Django backend using the service role, or provide an explicit read-only RLS policy for the authenticated reviewer role selecting only `case_number, match_payload`.

3. **Unique, Non-Null `fact_id` Values:**
   - Team 2 must always emit a stable, unique, non-null `fact_id` for every clinical fact (even when two facts share the same `name`, as seen in `LT-01-002`).

4. **Required Fact & Citation Fields:**
   - `category` (or `type`), `event_date` (when available; `null` otherwise), `source_text` (when available; `null` otherwise).
   - Stable `citation_id`, `document_id` (matching `documents[].document_id`), `page_number`, `quote`, and actual OCR block geometry (`regions[]` with `evidence_id`, `block_id`, normalized `x/y/width/height`, and `polygon`). Character offsets (`char_start`/`char_end`) alone cannot be used for SVG highlights.

5. **Document & Masked Page Metadata:**
   - `file_type` as MIME type (`application/pdf`, `image/png`) and `document_type` strictly as `PDF` or `IMAGE` (semantic classifications such as `PRESCRIPTION` or `DISCHARGE_SUMMARY` belong in `doc_category`).
   - Verified masked page image URLs (`masked_image_url` / `image_url`) and actual per-page `width_px` and `height_px`.
   - Complete-document masked download metadata (`download.format`, `download.file_name`, `download.download_url`, `download.status`), noting whether multi-page PDFs download as PNG/ZIP/PDF.
   - Confirm signed URL lifetimes and that all URLs are authorized for the logged-in reviewer and strictly point to masked artifacts.
   - Note on `viewer.open_url`: The frontend generates its own new-tab route (`/masked-documents/{document_id}?case={case_number}&page={n}&citation={citation_id}`) and does not navigate directly to backend image URLs as if they were frontend routes.
