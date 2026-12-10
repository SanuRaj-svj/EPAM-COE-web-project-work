# Clause Classification Strategy

## Approach

Phase 12 uses deterministic, insurer-independent rule-based classification
before adding contextual section-heading signals. The engine never infers claim
eligibility or changes the original clause wording.

## Output

Each clause candidate receives:

- one primary category;
- zero or more secondary categories;
- a confidence score;
- a classification method;
- source spans and source-page evidence;
- evidence phrases or section context;
- review flags for ambiguous or uncertain classifications.

Supported categories match `docs/clause_taxonomy.md`. `NEEDS_REVIEW` is used
when no approved category can be supported by text or section context.

## Evidence rules

1. Direct keyword and phrase matches produce the strongest score.
2. Matching the containing section heading adds contextual support.
3. Multiple close category scores produce secondary tags and a review flag.
4. A clause remains in its original source wording; labels are metadata.
5. Candidate segmentation or OCR review reasons are carried into the
   classification result.

No classifier result is authoritative without the later validation and review
phase.
