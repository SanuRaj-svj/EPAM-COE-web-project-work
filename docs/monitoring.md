# Monitoring

## Health

- `GET /api/health/` reports database readiness and HTTP 503 during outage.
- `GET /api/metrics/` requires `X-API-Key`.

## Recommended metrics

- Documents uploaded, processed, partial and failed
- Processing success rate
- Page count and low-text/OCR fallback count
- Clauses extracted and invalid extraction count
- Approved, rejected and needs-review clause counts
- Relationship resolution rate
- Human-review turnaround
- Processing duration
- LLM latency and token usage
- Extraction-job failure and retry count
- API status codes and request duration

Audit middleware logs method, path, status and duration. Add a log shipper or
Sentry DSN for centralized collection. Do not log API keys or source documents.
