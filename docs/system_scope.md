# Policy & Clause Intelligence Engine — System Scope

**Status:** Draft for stakeholder review; not yet an agreed baseline  
**Phase:** 1 — Requirement Discovery and System Specification  
**Last updated:** 2026-12-10

## 1. System purpose

The engine will convert insurer policy wording documents into versioned, structured, evidence-backed clauses for review and controlled downstream use. It is a policy-document intelligence component, not a medical-claim diagnosis engine and not an autonomous coverage adjudicator.

## 2. Current repository baseline

| Area | Existing implementation | Relevance / limitation |
|---|---|---|
| Backend | Django and Django REST Framework in `backend/` | Claims/RFI endpoints remain unchanged. A policy document upload/metadata API and `PolicyDocument` model now exist. Django policy data uses its configured database; claims data continues through Supabase service clients. |
| Medical-document ingestion | `OCR_reader/` and `orchestrator/` | Handles claims documents, OCR quality routing, review, and PII processing. Its claim-specific statuses and data contracts are not policy contracts. |
| PDF text | PyMuPDF in `squad3_extractor/pdf_reader.py` | Extracts clinical PDF text; the old helper raises if no selectable text is found. |
| Policy page processor | `backend/policy_intelligence/pdf_extractor.py`, `ocr_service.py`, and `ocr_provider.py` | Native PyMuPDF text is extracted first; only empty/low-text pages are rendered and passed to the configured OCR provider. |
| OCR | Configurable PaddleOCR adapter in `backend/policy_intelligence/ocr_provider.py`; page selection/rendering in `ocr_service.py` | PaddleOCR output, confidence, and failures are stored separately from native text. The existing claim OCR pipeline remains unchanged. |
| Table extraction | `backend/policy_intelligence/table_extractor.py` uses pdfplumber; `layout_analyzer.py` analyzes page/block geometry | Phase 8 stores structured table candidates with headers, rows, cell bounds, page references, and ambiguity flags. Detection is not semantic validation. |
| Text structure | `text_normalizer.py`, `structure_reconstructor.py`, `section_detector.py`, `hierarchy_builder.py`, `section_schema.py`, and `clause_segmenter.py` | Phases 9–10 preserve raw text, create source-mapped normalized pages/blocks, conservatively handle repeated page-edge text, and build evidence-linked section/clause trees. Candidate results are persisted in the document extraction JSON but are not classified or published. |
| AI and validation | Gemini clinical extractor; Pydantic schemas | Useful technology precedent, but current prompts/schemas are clinical-specific and must not be reused as policy semantics. |
| Persistence | Supabase/PostgreSQL migrations for claims, documents, RFI, and Team 2 outputs | Policy document metadata and extraction JSON use Django migrations; policy sources use a separate private Supabase Storage bucket. Phase 9–10 candidates are JSON in the document row; no relational clause/version schema exists yet. Do not expand an unrelated claims table to hold policy data. |
| Team 2 | NHA package matching and medical-document verification | Consumes completed claim data and masked medical text. It currently has no policy wording input or policy clause contract. |
| Tests | pytest and Django tests | Existing tests demonstrate testable adapters and offline unit testing; policy tests should not require live provider credentials. |
| Background work | Existing consolidated API is synchronous; Celery is not in the consolidated requirements | Need for a queue and operational targets is unresolved. |

### Available PDFs checked

The repository contains:

- `squad3_extractor/sample_docs/discharge_summary.pdf` — a clinical document, not a policy wording source.
- `sprint-2-team1/data/raw/packagemaster.pdf` and `sprint-2-team1/data/raw/HBP.pdf` — Team 1/NHA package reference sources, not the requested ICICI Lombard Elevate policy wording.
- `sample_data/source_documents/elevate-policy-wordings.pdf` — the user-supplied policy wording PDF analyzed in Phase 2. It prints product name `Elevate` and UIN `ICIHLIP25048V042425`. The supplied source-selection rationale points to an official URL, but access to that URL returned HTTP 403, so official provenance was not independently confirmed.
- `docs/source_research/ICICI_Elevate_Primary_Policy_Selection_Rationale.pdf` — a two-page source-selection rationale, not the policy wording itself. It references the official wording URL `https://www.icicilombard.com/docs/default-source/apps/elevateapp/assets/pdf/elevate-policy-wordings.pdf`. The rationale reports printed UIN `ICIHLIP25048V042425` for the reviewed wording and a different UIN `ICIHLIP27057V062627` on the current product page; these claims have not been independently verified against the policy PDF. Access to the cited URL returned HTTP 403 during this Phase 2 attempt, so the wording file's official origin was not independently confirmed through that URL.

The user-supplied wording PDF is available for analysis, but the official origin and effective date remain unverified. Phase 2 findings cite the file hash and printed UIN to distinguish this snapshot from other editions.

## 3. Scope boundaries

### In scope for the complete target engine

- Ingest official health-policy PDFs and verified metadata.
- Preserve source files, page text, tables/layout evidence, and version history.
- Support selectable text and scanned pages through pluggable extraction/OCR.
- Identify sections, clause boundaries, cross-references, and tables.
- Classify clauses with the approved insurer-independent taxonomy.
- Extract source-supported structured attributes.
- Validate structured data and evidence.
- Route uncertain extraction for human review.
- Publish approved, versioned data through an agreed internal/API boundary.
- Provide Team 2 or other consumers with controlled access only after their contract is agreed.
- Maintain audit history and private access controls.

### Out of scope unless separately approved

- Replacing or changing the Sprint 1–2 medical-claims/OCR/PII/FHIR pipeline.
- Replacing Team 2's NHA package matcher or its existing RFI adapter.
- Automatically deciding a real member's coverage, eligibility, claim admissibility, or payable amount.
- Automatically approving AI-generated clauses.
- Inventing or supplying policy wording, insurer metadata, UINs, waiting periods, limits, or exclusions.
- Scraping insurer websites or using unofficial policy copies as authoritative sources.
- A policyholder-specific insurance contract/benefit adjudication system.
- Production deployment, service-level commitments, or compliance certification before those requirements are defined.

## 4. Logical boundaries

1. **Ingestion:** accepts a source document and metadata, validates the file, records the source.
2. **Document processing:** extracts page text, OCR, layout, and table evidence through provider interfaces.
3. **Policy structure:** identifies sections, candidate clauses, and references without insurer-specific assumptions in core logic.
4. **Extraction and validation:** produces typed, evidence-linked clause records; invalid or unsupported values remain unapproved.
5. **Persistence/versioning:** stores immutable source/version history, structured clauses, and review events.
6. **Review and publication:** lets authorized users verify content and publishes only approved versions.
7. **Consumption:** exposes approved clauses through an agreed API/library/database contract; consumers retain evidence and version identity.

These are target responsibilities. Phases 5–8 implement document registration, native page extraction, OCR fallback, and layout/table extraction. Phases 9–10 normalize text with source offsets, conservatively handle repeated headers/footers, detect sections, and build an evidence-linked hierarchy. Their candidates are persisted as JSON in the document row. Classification, validation, relational clause/version history, review, and publication remain future work.

## 5. Data ownership and safety boundary

- The source policy PDF is the primary evidence. Extracted or normalized text does not replace it.
- Metadata should retain its provenance (source document, official source, user-entered, or verified reviewer).
- A policy version is distinct from a policy document: one version may refer to multiple documents/annexures, subject to the final relationship model.
- Clause extraction and approval are distinct states.
- A downstream consumer must not interpret absence of an extracted clause as proof that no policy term exists.
- Draft clauses must not be presented as authoritative policy information.
- Claims PII and policy wording have different data classifications and must not be merged into existing claim records without explicit authorization.

## 6. Team 2 boundary

Team 2 currently matches a claim diagnosis/procedure to NHA package data and verifies medical claim documents. It is not an insurer policy coverage engine. It does not currently have an insurer/product/policy-version selector on its claims input.

The recommended future relationship is read-only consumption of approved clause data, selected by verified insurer/product/version and relevant date. A missing or ambiguous match should return an explicit unresolved state. Team 2's package-match status must remain separate from any policy-clause interpretation.

No endpoint, shared table, or field mapping is committed by this document. The appropriate contract depends on the Team 2 use case and its owner’s approval.

## 7. Dependencies and implementation constraints

- Reuse installed PyMuPDF and Pydantic, and the existing OCR provider/runner where appropriate.
- Use pdfplumber for policy table candidates; preserve cell/page evidence and keep uncertain detection results reviewable.
- Keep Gemini or another AI provider behind a configurable service boundary. Provider selection, data handling, and credentials are configuration/security decisions.
- Use Supabase/PostgreSQL for policy persistence only after confirming project ownership, schema access, and migration process; current Django SQLite configuration is separate.
- Add Celery/background processing only after volume, latency, retry, and operational needs are established.
- Do not add a second implementation of a working shared service without a documented reason.

## 8. Unresolved decision register

The following decisions need stakeholder/Team 2 input before this draft can become an agreed baseline:

| ID | Unresolved decision | Why it matters |
|---|---|---|
| **D-01** | Confirm the official provenance, effective date, and intended status of the user-supplied snapshot. It prints UIN `ICIHLIP25048V042425`; the rationale separately reports UIN `ICIHLIP27057V062627` on the current product page. | Needed before treating the extracted data as an authoritative current policy version. |
| **D-02** | Define whether the engine models only generic product wording or also a specific member's issued policy schedule/endorsements. | Changes entity relationships, privacy controls, and source precedence. |
| **D-03** | Confirm how many insurers/products/regions/languages are initial acceptance targets and whether translations are authoritative or supporting. | Determines test scope and version/product metadata. |
| **D-04** | Confirm single-label versus multi-label classification. Proposed approach: one primary category plus secondary tags. | Affects taxonomy schema, review UI, and downstream queries. |
| **D-05** | Approve exact attribute schemas and units for amounts, currencies, percentages, durations, dates, triggers, and limit bases. | Needed to avoid ambiguous or lossy structured outputs. |
| **D-06** | Define section/clause ID rules, numbering normalization, cross-reference handling, and table/annexure segmentation. | Needed for stable identity and evidence. |
| **D-07** | Confirm production OCR provider/languages, calibrate the current 40-character sparse-page threshold and PaddleOCR confidence/retry defaults, and approve external OCR processing for policy documents. | Affects data handling, extraction quality, and costs. |
| **D-08** | Define human reviewer roles, approval authority, review states, correction rules, and publication/retirement process. | Required to enforce “AI output is never approved by itself.” |
| **D-09** | Select persistence ownership: existing Supabase project/schema, separate project, or another database; define migration ownership and backups. | No policy persistence exists today, and Django's configured SQLite is not the claims database. |
| **D-10** | Agree Team 2's policy use case, owner, required claim identifiers, insurer/product/version/date inputs, and expected outputs. | Current Team 2 has no policy clause contract or policy selector. |
| **D-11** | Choose Team 2 integration method: internal Python interface, versioned REST API, read-only database view, or other. | Determines service boundaries, auth, availability, and deployment. |
| **D-12** | Define upload interface, accepted file types, maximum size/page count, user identity, and whether direct PDF ingestion is available to backend services. | Needed for API and storage requirements. |
| **D-13** | Define retention, deletion, archival, encryption, access/audit requirements, and applicable compliance obligations. | Required before storing policy documents and audit records in production. |
| **D-14** | Define throughput, latency, availability, retry/recovery, and cost/token budgets. | Needed to decide sync vs Celery and operational readiness. |
| **D-15** | Define evaluation dataset size, annotation/review process, minimum accuracy/recall thresholds, and acceptable error rates per category. | Needed to measure extraction quality rather than merely validate JSON shape. |

## 9. Phase 1 completion state

This document set records repository facts, a proposed target scope, and explicit open decisions. It is a **specification draft**, not an agreed project baseline until the product owner and relevant Team 2 stakeholders confirm or revise the decision register. No application features are implemented by this Phase 1 document set.

