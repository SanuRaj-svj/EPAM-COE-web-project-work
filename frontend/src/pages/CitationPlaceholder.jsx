import { Link, Navigate, useSearchParams } from 'react-router-dom'

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

// Placeholder only. Team 3 will integrate the Citation Window here later.
export default function CitationPlaceholder() {
  const [searchParams] = useSearchParams()
  const caseIdParam = String(searchParams.get('caseId') || '').trim()

  if (UUID_RE.test(caseIdParam)) {
    return (
      <Navigate
        to={`/reviewer/cases/${encodeURIComponent(caseIdParam)}?section=citations`}
        replace
      />
    )
  }

  return (
    <section className="page">
      <article className="card space-y-3">
        <h2>Citation Window</h2>
        <p className="text-sm text-slate-600">
          Citation Window is under development by Team 3 and will be integrated later.
        </p>
        <div>
          <Link to="/reviewer" className="secondary-button button-link text-sm">
            Back to Reviewer Dashboard
          </Link>
        </div>
      </article>
    </section>
  )
}
