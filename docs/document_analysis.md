# ICICI Lombard Elevate — Document Analysis

**Status:** Phase 2 analysis of the user-supplied PDF snapshot  
**Source file:** `sample_data/source_documents/elevate-policy-wordings.pdf`  
**Analysis scope:** Document structure and evidence locations; clause annotations are paraphrased and are not an authoritative coverage interpretation.

## 1. Source identity and metadata

| Field | Observed value |
|---|---|
| Filename | `elevate-policy-wordings.pdf` |
| Insurer printed in document | ICICI Lombard General Insurance Company Limited |
| Product name printed | Elevate |
| UIN printed | `ICIHLIP25048V042425` |
| Separate policy-version label | Not found in extracted text or PDF metadata |
| Effective date | Not identified in the inspected text/metadata |
| PDF format | PDF 1.4 |
| Page count | 45 |
| Page dimensions | A4-sized pages (approximately 595.3 × 841.9 PDF points) |
| PDF metadata title/author | Blank |
| PDF creator/producer | Adobe InDesign 20.1 (Windows) / Adobe PDF Library 17.0 |
| PDF creation/modification metadata | 2025-02-24 12:34:47 / 12:34:49 at UTC+05:30 |
| File size | 891,156 bytes |
| SHA-256 | `46d61cbee18e10a56dca3ff4924290a5f48565d71eb91cce7e079d48015a61d8` |

The printed UIN is an observed document identifier; no separate version label or effective date was found. Do not infer either from the UIN or PDF creation timestamp.

The PDF was supplied in the project workspace. The accompanying [source-selection rationale](./source_research/ICICI_Elevate_Primary_Policy_Selection_Rationale.pdf) cites an official ICICI Lombard URL, but that URL returned HTTP 403 during this work. The file's official origin and whether this is the intended/current version are therefore **not independently verified**. The rationale also reports a different UIN on a current product page; that statement is not verified against this snapshot.

## 2. Table of contents and document hierarchy

No explicit “Table of Contents”/“Contents” page or PDF outline/bookmarks was detected. The hierarchy below is inferred from visible headings and page content, not from an authoritative table of contents.

| Structural area | PDF pages | Observed organization |
|---|---:|---|
| Preamble and definitions | 1–6 | Preamble followed by a glossary-style set of terms; definitions are primarily unnumbered and use letter/roman sub-items in places. |
| Basic cover provisions | 6–15 | Numbered benefits and nested sub-provisions, including hospitalization, day-care, pre/post-hospitalization, AYUSH, ambulance, donor, and related provisions. |
| Add-ons / optional covers | 16–32 | The document labels this area as add-ons/optional covers; headings are numbered and continue through a sequence reaching 32, with nested roman/lettered conditions and tables. |
| Exclusions | 33–35 | An exclusions heading, followed by standard exclusions and numbered disease/procedure and general exclusion entries. |
| General terms and conditions | 36–41 | Numbered general terms include renewal, portability/migration, cancellation, grievance handling, claims administration, cashless/reimbursement procedure, and claim documents. |
| Annexure I | 42–43 | Insurance Ombudsman/contact listing. |
| Annexure II | 44–45 | Multi-page list of non-payable items/charges. |

## 3. Numbering and clause conventions

- Definitions are mostly term-led rather than assigned a unique clause number.
- Cover and optional-cover provisions use Arabic-numbered headings and nested roman numerals/letters. Repeated numbering occurs in different structural areas.
- Exclusions and general terms also use their own numbered lists. A bare number is therefore not a stable clause identifier; identifiers should include the parent section/heading and source page.
- Optional-cover headings and nested provisions sometimes use table layouts. A table row may itself carry a condition or limit and should not be detached from its heading.
- Annexures use roman-numeral labels. The document refers to Annexure I and Annexure II from the body.
- An explicit “Section 56(1)” reference appears to refer to external legislation, not an internal policy clause. Text extraction did not establish a consistent internal “Clause N” cross-reference scheme.
- Named references to basic or optional covers occur throughout the wording. These should be retained as candidate relationships and manually verified; simple text matching is insufficient to resolve all references.

## 4. Topic locations

These are navigation aids, not exhaustive legal interpretations.

| Topic | Main location(s) | Notes |
|---|---:|---|
| Definitions | 1–6 | Includes terms relevant to pre-existing disease, co-payment, deductible, policy period, renewal, and claim concepts. |
| Base coverage | 6–15 | Hospital and related benefit provisions. |
| Optional/add-on coverage | 16–32 | Includes conditional benefits, age-related/condition-specific provisions, co-payment/deductible options, and waiting-period reduction options. |
| Pre-existing disease and specified-disease provisions | 17–18, 33–34 | Includes a condition-related optional cover and exclusion/waiting-period material; the relationship between these provisions requires reviewer validation. |
| Waiting periods | 17–19, 29–30, 33–34 | Includes waiting-period reduction options and specified-condition provisions. |
| Exclusions | 33–35 | Standard exclusions and general exclusions occupy multiple pages. |
| Renewal and continuation | 37–38 | Renewal, portability/migration, and related policy terms. |
| Claims and preauthorization | 20–21, 40–41 | Optional-cover claim process appears earlier; general claims administration and cashless/reimbursement procedures appear near the end. |
| Grievance handling | 38 | Located within general terms and conditions. |
| Annexures | 42–45 | Ombudsman information and non-payable items. |

## 5. Tables and annexures

`pdfplumber` 0.11.8 `find_tables()` detected **29 candidate table regions** on pages 7, 9, 11–14, 17, 20, 22, 24, 27–28, 31–32, 38, and 42–45. These are detector candidates, not 29 confirmed semantic tables: dense columns and lists can be over-segmented or merged by automatic table detection. Manual verification against the rendered pages is required before using extracted cell values.

Phase 8 extraction against this supplied snapshot also produced 29 candidates.
The page 12 multi-row candidate was extracted as ten columns with ten data rows
after a three-row header region; the header/layout remains explicitly
ambiguous for human review. The one-column candidate on page 20 is likewise
flagged as ambiguous. Tests inspect these actual source pages and verify
structure, cell geometry, and page references without copying policy table
contents into test fixtures.

Annexure I spans pages 42–43 and contains an Ombudsman listing. Annexure II spans pages 44–45 and contains a non-payable items list. Their table/list relationships need visual review before they are represented as structured data.

## 6. Text-based versus scanned pages

- All 45 pages returned substantial selectable text (roughly 2,200–6,500 characters per page).
- No page was empty or below the current processor's 40-character sparse-text threshold.
- Embedded images are present on all pages, but that alone does not make them scanned pages; selectable text is available throughout.
- Based on text extraction, this PDF is **text-based**, not an image-only scan. The existing page processor would not need OCR fallback for this snapshot.
- Some glyphs/line breaks are imperfect in extracted text. Table boundaries, ligatures, and wrapped column text should be checked against the source page before exact attribute extraction.

## 7. Cross-references and review notes

- Annexure I and Annexure II are referenced from the policy body.
- A statutory Section 56(1) reference is present; it should not be mistaken for an internal clause link.
- The policy uses named cover references and dependencies, including references between base cover and optional-cover provisions. Many do not use a stable explicit clause identifier.
- Automated extraction found no reliable, general internal numbered clause-reference convention. Candidate links must be recorded with a resolution status and reviewed.
- Product option selection and policy schedule may affect applicability. The wording alone does not establish that an optional cover applies to a particular insured person.

## 8. Evaluation sample and copyright handling

The [annotated clause sample](../sample_data/annotated_clauses.json) contains 30 concise paraphrased candidate annotations with page references. It intentionally does not duplicate long verbatim policy passages. The original source wording remains in the retained PDF; reviewers can verify each annotation against the cited page(s). All annotations remain pending human review and must not be treated as approved extraction results.

## 9. Limitations and next validation

1. Confirm that the PDF's provenance and UIN `ICIHLIP25048V042425` are the intended source/version.
2. Obtain an authoritative effective date/version label where available.
3. Visually inspect table candidates and verify annexure boundaries.
4. Have a policy-domain reviewer verify the paraphrased sample, classifications, and page spans.
5. Do not generalize this layout or numbering scheme to other insurers.

