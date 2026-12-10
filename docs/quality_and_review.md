# Validation and Human Review

Phase 16 separates three quality signals:

1. **Extraction confidence** from classification or extraction logic.
2. **Evidence confidence** from exact source excerpt and page validation.
3. **Review status** from the human review workflow.

## Validation

The validation layer:

- verifies source excerpts exist in the normalized source page;
- verifies source offsets and page ranges;
- detects exact duplicate candidate text;
- detects unresolved clause references;
- assigns a bounded quality score;
- routes uncertain clauses to `NEEDS_REVIEW`.

Only validated, approved clauses may be exposed as authoritative by later
API layers.

## Review statuses

- `PENDING`
- `APPROVED`
- `REJECTED`
- `NEEDS_REVIEW`

Every database review action creates an append-only audit record containing the
candidate ID, reviewer, previous status, new status and reason.
