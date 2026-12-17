import { Navigate, useSearchParams } from 'react-router-dom'
import EvidenceCitationsPage from '../features/evidence-citations/pages/EvidenceCitationsPage'

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

// Entry route for Team 3's Citation Window when opened from the sidebar or with ?caseId=...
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
      <EvidenceCitationsPage />
    </section>
  )
}
