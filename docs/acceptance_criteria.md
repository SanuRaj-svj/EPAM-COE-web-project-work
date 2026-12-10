# Policy & Clause Intelligence Engine — Acceptance Criteria

**Status:** Draft for review; quantitative service targets remain open.  
These criteria describe the expected system. They do not claim that future clause extraction or review functionality is already implemented.

## A. Repository and scope

- **AC-01:** Existing claims, OCR, PII masking, clinical extraction, Team 2, and RFI behavior remain unchanged unless an approved change explicitly requires otherwise.
- **AC-02:** Policy processing is a distinct, reusable workflow and contains no hardcoded ICICI-specific clause rules.
- **AC-03:** An official reference policy is not analyzed or represented as a source unless that exact source is supplied and verified.

## B. Intake and page extraction

- **AC-04:** A valid text-based PDF produces ordered page records with one-based page numbers and the selectable text associated with each page.
- **AC-05:** A scanned or text-sparse page is sent to the configured OCR provider. The provider can be replaced without changing clause or persistence code.
- **AC-06:** Selectable text and OCR text remain separately identifiable; OCR output does not silently overwrite the original PDF text layer.
- **AC-07:** A hybrid PDF can use selectable text on some pages and OCR on others.
- **AC-08:** A failure to open, render, or OCR a page is explicit and identifies the document/page context. It is not reported as successful empty extraction.
- **AC-09:** Unsupported file types, invalid inputs, and configured size/page-limit violations are rejected with actionable errors.
- **AC-10:** Source page evidence stays associated with the source document through all later transformations.

## C. Document structure and clauses

- **AC-11:** The system represents insurer, product, policy wording lineage, version, source document, section hierarchy, clause, and clause evidence as distinct records or typed objects. The current typed hierarchy is persisted in the document extraction JSON and preserves numbering, parent-child links, and heading/clause source references; separate relational clause/version records remain future work.
- **AC-12:** Every clause includes original wording and source-document/page evidence. A clause spanning pages can reference every supporting page.
- **AC-13:** Clause categories are limited to the approved values in [clause_taxonomy.md](./clause_taxonomy.md). Ambiguous or unsupported classifications can be routed to review instead of being forced.
- **AC-14:** Structured attributes include only source-supported values. Missing values remain null/unknown; the system does not generate plausible defaults.
- **AC-15:** A source excerpt used as evidence is traceable to retained raw page text or page image; normalized text is stored separately and its offsets map to that source or are explicitly unresolved.
- **AC-16:** Cross-references retain the source clause, target reference, and resolution status.

## D. Validation, review, and version history

- **AC-17:** Invalid schema output is rejected or marked invalid with validation details; it is not persisted as valid or published.
- **AC-18:** Evidence page references are validated against the source document's page count.
- **AC-19:** AI-extracted clauses cannot enter an approved/published state without an authorized human review event.
- **AC-20:** Review events record reviewer identity, decision, timestamp, and any edit/reason required by the agreed workflow.
- **AC-21:** A new policy wording revision creates a distinct version and does not overwrite prior extraction, review, or approval history.
- **AC-22:** Downstream consumers can distinguish draft, validated, needs-review, rejected, and approved/published data.

## E. Team 2 and API boundary

- **AC-23:** Existing Team 2 inputs, outputs, and current RFI contract continue to pass their existing tests after policy functionality is introduced.
- **AC-24:** If Team 2 integration is approved, it can request data only for an identified insurer/product/version and relevant date.
- **AC-25:** Team 2 receives only the agreed publication state (proposed: approved clauses) and can access clause/page provenance.
- **AC-26:** Missing policy metadata or missing clauses are surfaced as unknown/not available, not as evidence that coverage exists or does not exist.
- **AC-27:** The final REST or internal interface has a versioned schema and documented error responses before implementation.

## F. Security, operations, and tests

- **AC-28:** Original files and extracted policy data are private by default and access is authenticated/authorized.
- **AC-29:** No API keys, service-role credentials, or full policy text are exposed in frontend responses/logs unless specifically authorized.
- **AC-30:** Processing and review actions are auditable by document/version identifiers.
- **AC-31:** Unit tests cover text PDFs, scanned PDFs, hybrid pages, page evidence, invalid input, schema failures, and review gating without live AI/cloud services.
- **AC-32:** Integration tests verify persistence, access control, and version history against isolated test resources.
- **AC-33:** Acceptance tests use explicitly sourced policy documents and reviewed annotations; synthetic fixtures are clearly labeled and never represented as actual policy information.
- **AC-34:** Throughput, latency, availability, storage retention, and recovery targets are agreed and tested before a production-readiness claim.

## G. Current Phase 1 baseline

The current policy module has focused tests for selectable text, page evidence, sparse-page OCR routing through an injected provider, input validation, PaddleOCR adapter behavior using a controlled stub, source-mapped normalization, wrapped-line/list preservation, conservative repeated-header/footer handling, section titles and special sections, nested clause hierarchy, cross-page heading evidence, evidence-linked clause drafts, and persistence of Phase 9–10 structure JSON. Drafts remain unclassified and review-required. Criteria for clause classification, structured attributes, relational policy-version history, review workflows, publication, policy read APIs, and Team 2 integration are not yet satisfied.

