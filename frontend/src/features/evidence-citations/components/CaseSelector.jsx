import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { listSampleReviewerCases } from '../../../mocks/reviewerSampleData'
import { fetchReviewerCases } from '../../../services/reviewerService'
import { getEvidenceDataMode } from '../services/evidenceService'

const IS_DEV_SAMPLE_MODE =
  Boolean(import.meta.env?.DEV) &&
  String(import.meta.env?.VITE_REVIEWER_SAMPLE_MODE || '').toLowerCase() === 'true'

export default function CaseSelector({ currentCaseNumber }) {
  const navigate = useNavigate()
  const [cases, setCases] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const mode = getEvidenceDataMode()

  useEffect(() => {
    let active = true
    async function loadCases() {
      setLoading(true)
      setError('')
      try {
        if (IS_DEV_SAMPLE_MODE) {
          if (active) setCases(listSampleReviewerCases())
          return
        }
        const rows = await fetchReviewerCases()
        if (active) {
          setCases(Array.isArray(rows) ? rows : [])
        }
      } catch (err) {
        if (active) {
          setError(err?.message || 'Case list is unavailable.')
          setCases([])
        }
      } finally {
        if (active) setLoading(false)
      }
    }
    loadCases()
    return () => {
      active = false
    }
  }, [])

  const validOptions = cases.filter((c) => c?.case_id && c?.case_number)
  const currentMatch = validOptions.find((c) => c.case_number === currentCaseNumber)

  if (loading) {
    return (
      <div className="text-xs text-slate-500" aria-live="polite">
        Loading cases…
      </div>
    )
  }

  if (error || validOptions.length === 0) {
    return (
      <div className="flex flex-col items-end gap-0.5">
        <label htmlFor="ec-case-selector" className="sr-only">
          Switch reviewer case
        </label>
        <select
          id="ec-case-selector"
          disabled
          value=""
          className="rounded-lg border border-slate-200 bg-slate-100 px-2.5 py-1.5 text-xs text-slate-500 cursor-not-allowed"
          aria-describedby="ec-case-selector-error"
        >
          <option value="">{currentCaseNumber || 'Case selector unavailable'}</option>
        </select>
        <span id="ec-case-selector-error" className="text-[11px] text-amber-800">
          {error || 'Case-number-to-case-ID mapping unavailable.'}
        </span>
      </div>
    )
  }

  function handleChange(event) {
    const selectedCaseId = event.target.value
    if (!selectedCaseId) return
    navigate(`/reviewer/cases/${encodeURIComponent(selectedCaseId)}?section=citations`)
  }

  return (
    <div className="flex items-center gap-2">
      <label htmlFor="ec-case-selector" className="text-xs font-semibold text-slate-600">
        Case{mode === 'mock' && IS_DEV_SAMPLE_MODE ? ' (Demo)' : ''}:
      </label>
      <select
        id="ec-case-selector"
        value={currentMatch?.case_id || ''}
        onChange={handleChange}
        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800 focus:border-teal-700 focus:outline-none focus:ring-2 focus:ring-teal-700/20"
      >
        {!currentMatch && currentCaseNumber ? (
          <option value="" disabled>
            {currentCaseNumber} (unmapped)
          </option>
        ) : null}
        {validOptions.map((item) => (
          <option key={item.case_id} value={item.case_id}>
            {item.case_number}
          </option>
        ))}
      </select>
    </div>
  )
}
