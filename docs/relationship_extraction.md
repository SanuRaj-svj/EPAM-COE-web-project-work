# Clause Relationship and Cross-Reference Engine

Phase 15 records relationships between policy clause candidates.

## Supported relationship types

- `EXCEPTION_TO`
- `CONDITION_OF`
- `DEFINES`
- `REFERS_TO`
- `SUPERSEDES`
- `CONFLICTS_WITH`
- `RELATED_TO`

## Resolution behavior

1. Explicit references are extracted from source text.
2. Reference numbers are matched against clause numbers only when a
   deterministic match exists.
3. Definitions are tagged as unresolved until their use sites are resolved.
4. Exceptions and conditions are recorded as evidence-backed candidates, not
   as legal interpretations.
5. Supersedes text is never resolved without an explicit clause target.
6. Automatic `CONFLICTS_WITH` detection is not performed.

Unresolved references remain visible for human review. Relationship records
always retain their source clause and source text spans.
