import EvidenceCitationsPage from '../../features/evidence-citations/pages/EvidenceCitationsPage'

// Reusable integration slot for Team 3's Citation Window inside the selected Case Review workspace.
export default function CitationWindowSection({ caseNumber }) {
  return <EvidenceCitationsPage caseNumber={caseNumber} />
}
