# Team 2 Integration API

Phase 18 exposes evidence-backed policy clauses through the API.

## Authentication

Send `X-API-Key: <RFI_API_KEY>` on every request.

## Main endpoints

- `POST /api/policy/v1/policies/`
- `GET /api/policy/v1/policies/`
- `POST /api/policy/v1/policies/{id}/documents/`
- `GET /api/policy/v1/policies/{id}/versions/`
- `GET /api/policy/v1/policies/{id}/clauses/`
- `GET /api/policy/v1/clauses/{id}/`
- `GET /api/policy/v1/clauses/{id}/evidence/`
- `GET /api/policy/v1/clauses/search/?q=...`
- `GET /api/policy/v1/extraction-jobs/{id}/`

## Stable response fields

Clause responses include:

- `clause_id`
- `clause_number`
- `primary_category`
- `classification_confidence`
- `review_status`
- exact and normalized text
- page range
- structured attributes
- evidence with page and source offsets

Unapproved clauses are hidden by default. Downstream consumers must not
treat `PENDING`, `NEEDS_REVIEW`, or `REJECTED` clauses as authoritative.

## Team 2 approved-clause endpoint

`GET /api/policy/v1/integrations/team2/clauses/`

Required query parameters:

- `insurer`
- `product`

Optional query parameters:

- `version`
- `applicable_date` in `YYYY-MM-DD` format
- `category`
- `page`
- `page_size`

Only approved clauses are returned. Missing insurer or product identity is
rejected rather than approximated. Missing applicable-date metadata is
handled conservatively and must not be interpreted as confirmed coverage.
