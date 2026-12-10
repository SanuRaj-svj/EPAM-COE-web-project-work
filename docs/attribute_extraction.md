# Structured Attribute Extraction

Phase 13 extracts explicit policy values from classified clause candidates.
It uses deterministic rules and never infers unavailable information.

## Extracted fields

- `amount`: an explicit monetary or numeric limit accompanied by supported
  currency or amount syntax;
- `currency`: `INR`, `USD`, or another recognized explicit currency code;
- `percentage`: an explicit percent or percentage value;
- `duration`: an explicit day, month, year or hour duration;
- `conditions`: text introduced by conditions such as “if”, “where”, or
  “provided that”;
- `exceptions`: text introduced by exception markers;
- `obligations`: explicit shall/must/required constructions;
- `permissions`: explicit may/can/entitled constructions;
- `negations`: explicit exclusions and negative wording;
- `policy_terms`: terms defined through means/shall mean patterns;
- `references`: explicit section, clause, schedule, annexure or table references.

## Evidence

Each extracted value has an evidence record containing:

- the field name;
- the exact supporting excerpt;
- the source page and source-offset spans.

Null values are preserved instead of guessing. Candidate segmentation review
reasons and missing structured evidence are surfaced for later human review.
