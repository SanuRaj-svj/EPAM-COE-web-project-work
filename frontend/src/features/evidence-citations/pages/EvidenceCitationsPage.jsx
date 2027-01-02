import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { FileText } from 'lucide-react'
import { listSampleReviewerCases } from '../../../mocks/reviewerSampleData'
import { fetchReviewerCases } from '../../../services/reviewerService'
import MaskedDocumentViewer from '../components/MaskedDocumentViewer'
import AvailableDocuments from '../components/AvailableDocuments'
import CaseSelector from '../components/CaseSelector'
import ClinicalFacts from '../components/ClinicalFacts'
import EvidenceCitations from '../components/EvidenceCitations'
import {
  EvidenceEmptyState,
  EvidenceErrorState,
  EvidenceLoadingState,
  EvidenceWarningBanner,
} from '../components/EvidenceStates'
import {
  getAvailableEvidenceCases,
  getEvidenceByCase,
  getEvidenceDataMode,
} from '../services/evidenceService'
import '../styles/evidence-citations.css'

const IS_DEV_SAMPLE_MODE =
  Boolean(import.meta.env?.DEV) &&
  String(import.meta.env?.VITE_REVIEWER_SAMPLE_MODE || '').toLowerCase() === 'true'

export default function EvidenceCitationsPage({ caseNumber: propCaseNumber, caseId, evaluationId }) {
  const [searchParams] = useSearchParams()
  const queryCaseNumber = String(searchParams.get('case') || '').trim()
  const [resolvedCaseNumber, setResolvedCaseNumber] = useState(
    propCaseNumber || queryCaseNumber || '',
  )
  const [selectedCitation, selectCitation] = useState(null)
  const [evidence, setEvidence] = useState(null)
  const [selectedFactId, setSelectedFactId] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const mode = getEvidenceDataMode()

  useEffect(() => {
    let active = true
    async function resolveCase() {
      const explicit = propCaseNumber || queryCaseNumber
      if (explicit) {
        if (active) setResolvedCaseNumber(explicit)
        return
      }
      try {
        if (IS_DEV_SAMPLE_MODE) {
          const sample = listSampleReviewerCases()
          if (active) setResolvedCaseNumber(sample?.[0]?.case_number || 'P01-DEMO-001')
          return
        }
        if (mode === 'mock') {
          const mockCases = await getAvailableEvidenceCases()
          if (active) setResolvedCaseNumber(mockCases?.[0] || 'P01-DEMO-001')
          return
        }
        const rows = await fetchReviewerCases()
        if (active) setResolvedCaseNumber(rows?.[0]?.case_number || '')
      } catch {
        if (active) setResolvedCaseNumber(mode === 'mock' ? 'P01-DEMO-001' : '')
      }
    }
    resolveCase()
    return () => {
      active = false
    }
  }, [propCaseNumber, queryCaseNumber, mode])

  const caseNumber = propCaseNumber || queryCaseNumber || resolvedCaseNumber

  useEffect(() => {
    let active = true

    async function load() {
      if (!caseNumber) {
        if (active) {
          setEvidence(null)
          setSelectedFactId(null)
          setLoading(false)
          setError('')
        }
        return
      }

      setLoading(true)
      selectCitation(null)
      setError('')
      try {
        const result = await getEvidenceByCase(caseNumber, caseId, evaluationId)
        if (!active) return
        setEvidence(result)
        const firstFactId = result?.clinical_facts?.[0]?.fact_id || null
        setSelectedFactId(firstFactId)
      } catch (err) {
        if (!active) return
        setEvidence(null)
        setSelectedFactId(null)
        setError(err?.message || 'Unable to load evidence for this case.')
      } finally {
        if (active) setLoading(false)
      }
    }

    load()
    return () => {
      active = false
    }
  }, [caseNumber, caseId, evaluationId])

  const current = evidence?.case_number === caseNumber && (!evaluationId || evaluationId === evidence?.evaluation_id)
  const facts = current && Array.isArray(evidence?.clinical_facts) ? evidence.clinical_facts : []
  const documents = current && Array.isArray(evidence?.documents) ? evidence.documents : []
  const selectedFact = facts.find((f) => f.fact_id === selectedFactId) || facts[0] || null

  const links = selectedFact?.citations || []
  const citation = links.find((c) => c.citation_id === selectedCitation && c.navigable) ||
    links.find((c) => c.navigable)
  const source = documents.find((d) => d.document_id === citation?.document_id)

  return (
    <article className="card ec-root" aria-labelledby="ec-main-heading">
      <div className="ec-header">
        <div className="flex items-start gap-2.5">
          <FileText className="h-5 w-5 text-teal-700 mt-0.5 shrink-0" aria-hidden="true" />
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 id="ec-main-heading" className="mb-0 text-base font-bold text-slate-900">
                Clinical Facts &amp; Evidence Citations
              </h2>
              {mode === 'mock' ? (
                <span className="inline-flex items-center rounded-full border border-slate-200 bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                  Demo Mode
                </span>
              ) : null}
            </div>
            <p className="text-xs text-slate-600 mt-0.5">
              Case Number: <strong>{caseNumber || 'Not available'}</strong>
              {current && evidence?.hospital ? ` · Hospital: ${evidence.hospital}` : ''}
            </p>
          </div>
        </div>

        {!propCaseNumber && <CaseSelector currentCaseNumber={caseNumber} />}
      </div>

      {!caseNumber ? (
        <EvidenceEmptyState
          title="No case selected"
          description="Select a reviewer case to inspect its clinical facts, citations, and masked documents."
        />
      ) : loading ? (
        <EvidenceLoadingState />
      ) : error ? (
        <EvidenceErrorState title="Evidence could not be loaded" message={error} />
      ) : !evidence ? (
        <EvidenceEmptyState
          title={`No evidence found for ${caseNumber}`}
          description="Evidence matching output is not yet available for this case."
        />
      ) : (
        <>
          <EvidenceWarningBanner warnings={evidence.warnings} />

          <section aria-label="Clinical facts and evidence citations" className="ec-two-col">
            <div className="min-w-0 space-y-3">
              <ClinicalFacts
              facts={facts}
              selectedFactId={selectedFact?.fact_id || null}
              onSelectFact={(id) => { setSelectedFactId(id); selectCitation(null) }}
            />
              <EvidenceCitations fact={selectedFact} onPreview={selectCitation} />
            </div>
            <div className="min-w-0">
              {source && citation ? (
                <MaskedDocumentViewer
                  key={`${caseNumber}:${selectedFact.fact_id}:${citation.citation_id}`}
                  documentItem={source} caseNumber={caseNumber}
                  initialPageNumber={citation.page_number} activeCitation={citation}
                />
              ) : <EvidenceEmptyState title="No released page for this finding" description="Check the citation details or select another finding." />}
            </div>
          </section>

          <section aria-label="Available masked documents">
            <AvailableDocuments documents={documents} />
          </section>
        </>
      )}
    </article>
  )
}
