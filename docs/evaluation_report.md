# Cross-Insurer Evaluation Report

## Scope

The available repository policy source is the ICICI Lombard Elevate wording
snapshot. No verified HDFC ERGO, Niva Bupa or Care Health wording PDFs are
present, so cross-insurer performance has not been established.

## Implemented evaluation

The evaluation harness measures:

- clause detection precision, recall and F1;
- classification precision, recall and F1;
- exact-text fidelity;
- source-page accuracy;
- attribute extraction accuracy;
- relationship extraction accuracy;
- Pydantic/schema validity;
- OCR confidence;
- unsupported-layout issue codes;
- processing time.

## Available document baseline

- Document: ICICI Lombard Elevate policy wording snapshot
- Source status: user-supplied; official provenance not independently verified
- Pages: 45
- Selectable-text pages: 45
- OCR fallback indicated: none
- Table candidates: 29 across the reported structure

## Findings

The generic pipeline and fixtures cover numbered and unnumbered clause layouts.
No layout-specific InsurerAdapter is claimed as proven. Table and OCR behavior
must be evaluated on additional official PDFs before universal-support claims.

## Required before cross-insurer production use

1. Supply verified official PDFs for each insurer.
2. Create human-labelled clause and category datasets.
3. Capture exact-text and page-level expected spans.
4. Label attribute and relationship targets.
5. Run the harness per insurer and publish separate metrics.
6. Add adapters only for measured layout-specific failures.
