# Policy & Clause Intelligence Engine — Architecture

**Status:** Phase 3 target architecture; document registration, native extraction, OCR fallback, layout/table analysis, and structural analysis are implemented in Phases 5–10.  
**Scope:** Modular target architecture for policy document intake through human-approved clauses.

## 1. Context and existing constraints

The repository is a Django/DRF medical-claims application. Its current pipeline uses PaddleOCR, PII masking, a Gemini clinical extractor, Team 2 NHA package matching, and an RFI API. Policy wording is a separate domain and must not be added to clinical schemas or claim tables by default.

Existing reusable assets:

- `backend/policy_intelligence/document_processing.py`: existing PyMuPDF page processor and optional OCR adapter. The registered-document pipeline now uses `pdf_extractor.py`, `ocr_service.py`, and `ocr_provider.py` to preserve native text and add OCR evidence only for sparse pages.
- `backend/policy_intelligence/layout_analyzer.py` and `table_extractor.py`: page/block coordinate analysis and pdfplumber table candidates with cell/page provenance and ambiguity flags; structured results are stored in the document extraction JSON.
- `backend/policy_intelligence/text_normalizer.py`, `structure_reconstructor.py`, `section_detector.py`, `hierarchy_builder.py`, `section_schema.py`, and `clause_segmenter.py`: Phases 9–10 provide source-mapped normalization, conservative repeated header/footer handling, heading candidates, a typed section tree, and unclassified clause drafts. The registered-document service stores these results under `extraction_result.structure`; no public structure endpoint exists.
- `OCR_reader/ocr_pipeline.py`: existing OCR engine and OCR processing patterns, designed primarily for medical claim documents.
- `squad3_extractor/`: Gemini orchestration and Pydantic examples for clinical facts; its prompts and fact schemas are not policy schemas.
- Root dependencies include Django/DRF, Pydantic, PyMuPDF, pdfplumber, Gemini, Supabase, and pytest.
- Existing claims persistence uses Supabase/PostgreSQL through service clients. The policy `PolicyDocument` model uses Django's configured database; registered PDFs use a dedicated private Supabase Storage bucket. The policy API covers upload and metadata retrieval; page, layout, table, and structure results are persisted internally in the document extraction JSON.
- The existing RFI API uses a shared API key; that is not sufficient to establish individual reviewer identity and approval roles.

The Phase 2 Elevate snapshot is 45 pages and text-based, with printed UIN `ICIHLIP25048V042425`. Its official provenance/effective date remain unverified. This identifier is document data, not a constant or branching rule in the architecture.

## 2. Architectural principles

1. Keep the policy engine isolated from claims/RFI modules while reusing suitable low-level PDF/OCR components.
2. Keep domain models and schemas insurer-independent. Insurer adapters may provide metadata/layout hints but may not redefine shared clause meaning.
3. Use ports/interfaces at external boundaries: OCR, AI, storage, persistence, and identity.
4. Preserve the source PDF, page text, and evidence references. Normalized text is an additional representation, never a replacement.
5. Treat AI outputs as candidates. Validation, review, and publication are distinct steps.
6. Make each pipeline stage independently testable with deterministic fixtures.
7. Prefer relational records for versioning, relationships, and review audit; use JSON fields only for flexible attributes/evidence details with typed validation.
8. No API response or status may imply approval when processing, validation, or review is incomplete.

## 3. Logical architecture

```mermaid
flowchart LR
    Client[Authorized client/reviewer] --> API[Policy API]
    API --> App[Application services]
    App --> Store[Private source storage]
    App --> Jobs[Processing job coordinator]
    Jobs --> Extract[PDF text extraction]
    Extract --> OCR[OCR provider when needed]
    Extract --> Layout[Layout and table extraction]
    Layout --> Normalize[Text normalization with source mapping]
    Normalize --> Structure[Section detection]
    Structure --> Segment[Clause segmentation]
    Segment --> AI[Classification and attribute extraction]
    AI --> Relation[Cross-reference extraction]
    Relation --> Validate[Schema/evidence/consistency validation]
    Validate --> Review[Human review and approval]
    Review --> DB[(Policy repository)]
    DB --> Query[Version-aware query/search]
    Query --> API
    Insurer[Insurer document adapter registry] -. hints .-> Extract
    Insurer -. hints .-> Layout
    Insurer -. aliases .-> Structure
```

The diagram is a target design, not an implemented service graph. For a first release, application services can run in the Django process. A worker/queue is a separate deployment choice; the current repository runs its claims pipeline synchronously and does not include Celery.

## 4. Module responsibilities

| Module | Responsibility | Must not do |
|---|---|---|
| **Document ingestion** | Authenticate, validate upload metadata/file, hash source, store source privately, create document/version/job records. | Parse clauses or decide policy meaning. |
| **PDF extraction** | Extract selectable text page-by-page, render pages, retain page geometry and source identity. Reuse the current policy processor where appropriate. | Rewrite, normalize, or discard source text. |
| **OCR** | Recognize text from rendered pages through an `OCRProvider`; return raw OCR text, page coordinates, confidence, and provider/version metadata. | Claim OCR text is verified policy wording. |
| **Layout/table extraction** | Analyze text-block coordinates; extract candidate tables, headers, rows, cell bounds, and page fragments; conservatively stitch repeated-header continuations. | Treat an ambiguous detector candidate as verified policy meaning. |
| **Text normalization** | Produce a normalized search/processing representation while retaining mappings to original page offsets and text. | Mutate original wording or silently correct OCR. |
| **Section detection** | Create a hierarchy of section/heading candidates with source spans and confidence/review state. | Depend on ICICI-specific numbering in shared logic. |
| **Clause segmentation** | Split section text/layout into candidate logical clauses and retain all source spans. | Merge unrelated clauses or discard numbering/table context. |
| **Clause classification** | Assign a primary and optional secondary labels from the approved taxonomy; return rationale/evidence pointers. | Decide coverage or approval. |
| **Attribute extraction** | Extract typed source-supported values, units, conditions, and qualifiers. Unknown values stay null/unknown. | Infer missing amounts, durations, exclusions, or conditions. |
| **LLM orchestration** | Select configured provider/model, send minimal required context, request schema-constrained results, track provider/model/prompt version, and handle bounded retries. | Expose API keys, auto-approve, or treat policy text as trusted instructions. |
| **Relationship extraction** | Propose definition/use, exception, dependency, and explicit cross-reference links between clauses. | Resolve ambiguous references silently. |
| **Validation** | Validate schemas, evidence/page bounds, cross-field consistency, and supported source attributes; produce structured issues. | Replace invalid values with plausible defaults. |
| **Persistence** | Store immutable source/version history, page extraction, sections, clause candidates, evidence, validation results, and append-only review events. | Overwrite prior approved versions without a new version/audit event. |
| **Review service** | Present candidates and source evidence; record authorized approve/reject/edit decisions. | Permit the extraction service or AI provider to approve. |
| **Search/API** | Provide authenticated upload, status, review, and version-aware read/search contracts. Approved data is the default consumer view. | Return draft data as authoritative or change existing RFI contracts. |
| **Insurer adapter registry** | Select optional per-insurer/product metadata and layout hints; fall back to a generic adapter. | Own the shared taxonomy, schemas, or insurer business interpretation. |

## 5. Dependency direction

The domain layer defines schemas, taxonomy, state transitions, and domain errors. Application services orchestrate domain operations through ports. Provider and persistence adapters implement those ports. DRF views/serializers translate HTTP requests and responses; they do not contain extraction or policy logic.

```text
DRF API -> application services -> domain schemas/rules
                                  -> ports
ports <- PDF/OCR/LLM/storage/database adapters
```

The current `document_processing.py` can remain a focused extraction component. If its public schema changes, preserve a compatibility adapter for existing tests/callers rather than making it import Django or the claims pipeline.

## 6. Logical data model

See [module_interfaces.md](./module_interfaces.md) for shared Pydantic contract proposals and [data_flow.md](./data_flow.md) for lifecycle sequencing.

| Entity | Relationship summary |
|---|---|
| `Insurer` | One insurer has many `Product` records. |
| `Product` | Belongs to one insurer; has one or more `Policy` wording lineages. |
| `Policy` | Belongs to a product; groups successive `PolicyVersion` records. This is wording catalog data, not a member's policy instance. |
| `PolicyVersion` | Belongs to one policy; has one or more source documents through an ordered version-document association; has sections and clause candidates. |
| `Document` | Immutable binary source plus checksum and metadata; has page extraction records. |
| `DocumentPage` | Belongs to a document; stores selectable/OCR text variants and layout/evidence metadata by page number. |
| `Section` | Belongs to a policy version and optionally a parent section; stores source page span and hierarchy. |
| `Clause` | Belongs to a version and section; stores original wording, classification, candidate attributes, and independent validation/review state. |
| `ClauseEvidence` | Belongs to a clause and points to a source document/page/text span or bounding box. Multiple records support clauses spanning pages. |
| `ClauseRelation` | Links two clauses with a relation type and resolution status. |
| `ExtractionJob` | Tracks idempotent work for one document/version, status, attempts, timestamps, and safe error code. |
| `ValidationIssue` | Structured issue linked to a clause/job; includes severity and source evidence pointer. |
| `ReviewEvent` | Append-only reviewer action linked to a clause/version; records actor, decision, timestamp, and change/reason metadata. |

PostgreSQL/Supabase is the preferred target based on project dependencies and existing Supabase use, but physical database ownership, Django ORM versus repository client, storage bucket, and migration process remain subject to Phase 1 decision D-09. No migrations are part of Phase 3.

## 7. Insurer-adapter architecture

The generic pipeline owns canonical types and meanings. A registry may choose an adapter from verified metadata (insurer/product/document family). The generic adapter is the fallback.

An adapter may provide:

- metadata extraction hints and aliases;
- heading/section aliases and numbering patterns;
- layout/table hints;
- normalization aliases that preserve the source text;
- optional document-specific validation hints.

An adapter may not:

- hardcode benefit values or exclusions into generic rules;
- change the canonical category enum or output shape;
- synthesize evidence or policy wording;
- bypass validation or human review.

Adapter results are hints with provenance and confidence, not truth. Unknown insurer documents must still use the generic pipeline or return a clearly unsupported-layout result. Generalization claims require evaluation on multiple independent insurer documents.

## 8. Security and trust boundaries

- Original PDFs and extracted policy text are private data; use authenticated, role-authorized access and private object storage.
- Keep provider credentials in server-side configuration. Never include API keys in request/response bodies or logs.
- Treat document text as untrusted input to LLMs; delimit it as data, constrain outputs to schemas, and ignore embedded instructions.
- Minimize content sent to external providers; provider/privacy approval is an open requirement.
- Log job/document/version IDs and error codes, not full source text.
- Apply separate permissions for uploader, reviewer, approver, and downstream reader. Current shared `X-API-Key` behavior does not provide these identities.
- Published endpoints return approved clauses by default; draft access is separately authorized and audited.

## 9. Design decisions still open

This architecture deliberately leaves physical database ownership, authentication provider/roles, OCR languages/provider, LLM provider policy, async worker choice, attribute schemas, category cardinality, retention, file/page limits, SLOs, and Team 2's exact integration contract open. See [system_scope.md](./system_scope.md), decisions D-03–D-15.

