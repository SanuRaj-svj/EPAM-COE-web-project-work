import { useEffect, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import MaskedDocumentViewer from '../components/MaskedDocumentViewer'
import { EvidenceErrorState, EvidenceLoadingState } from '../components/EvidenceStates'
import { getEvidenceByCase } from '../services/evidenceService'
import '../styles/evidence-citations.css'

export default function MaskedDocumentViewerPage() {
  const { documentId } = useParams()
  const [searchParams] = useSearchParams()
  const caseNumber = searchParams.get('case') || ''
  const rawPage = searchParams.get('page')
  const citationId = searchParams.get('citation') || ''

  const [evidence, setEvidence] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    async function load() {
      if (!caseNumber) {
        if (active) {
          setError('Case number (?case=...) is missing from the viewer URL.')
          setLoading(false)
        }
        return
      }

      setLoading(true)
      setError('')
      try {
        const result = await getEvidenceByCase(caseNumber)
        if (!active) return
        if (!result) {
          setError(`No evidence data was found for case ${caseNumber}.`)
          setEvidence(null)
        } else {
          setEvidence(result)
        }
      } catch (err) {
        if (!active) return
        setError(err?.message || 'Unable to load masked document.')
        setEvidence(null)
      } finally {
        if (active) setLoading(false)
      }
    }
    load()
    return () => {
      active = false
    }
  }, [caseNumber])

  const decodedDocId = documentId ? decodeURIComponent(documentId) : ''

  const documentItem = evidence?.documents?.find((d) => d.document_id === decodedDocId) || null

  let activeCitation = null
  let citationError = null
  if (citationId && evidence?.clinical_facts) {
    let found = false
    for (const fact of evidence.clinical_facts) {
      for (const cit of fact.citations || []) {
        if (cit.citation_id === citationId) {
          found = true
          if (cit.document_id !== decodedDocId) {
            citationError = `Citation ${citationId} belongs to a different document (${cit.file_name}).`
          } else {
            activeCitation = cit
          }
          break
        }
      }
      if (found) break
    }
    if (!found) {
      citationError = `Citation ID "${citationId}" was not found for case ${caseNumber}.`
    }
  }

  const parsedPage = rawPage !== null ? Number(rawPage) : NaN
  const initialPageNumber =
    Number.isInteger(parsedPage) && parsedPage >= 1
      ? parsedPage
      : activeCitation?.page_number || 1

  useEffect(() => {
    if (documentItem?.file_name) {
      document.title = `${documentItem.file_name} · Masked Document`
    } else {
      document.title = 'Masked Document Viewer'
    }
  }, [documentItem])

  if (loading) {
    return (
      <div className="p-6 max-w-3xl mx-auto">
        <EvidenceLoadingState message="Loading masked document…" />
      </div>
    )
  }

  if (error) {
    return (
      <div className="p-6 max-w-3xl mx-auto">
        <EvidenceErrorState title="Unable to open masked document" message={error} />
      </div>
    )
  }

  return (
    <MaskedDocumentViewer
      documentItem={documentItem}
      caseNumber={caseNumber}
      initialPageNumber={initialPageNumber}
      activeCitation={activeCitation}
      citationError={citationError}
    />
  )
}
