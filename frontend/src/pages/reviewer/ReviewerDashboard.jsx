import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { FileText, RefreshCw } from 'lucide-react'
import StatusBadge from '../../components/uploader/StatusBadge'
import { listSampleReviewerCases } from '../../mocks/reviewerSampleData'
import { fetchReviewerCases } from '../../services/reviewerService'

const IS_DEV_SAMPLE_MODE =
  Boolean(import.meta.env?.DEV) &&
  String(import.meta.env?.VITE_REVIEWER_SAMPLE_MODE || '').toLowerCase() === 'true'

const POLL_INTERVAL_MS = 5000

export default function ReviewerDashboard() {
  const [cases, setCases] = useState([])
  const [loadingList, setLoadingList] = useState(true)
  const [error, setError] = useState('')
  const refreshInFlightRef = useRef(false)

  const loadCases = useCallback(async ({ silent = false } = {}) => {
    if (IS_DEV_SAMPLE_MODE) {
      setCases(listSampleReviewerCases())
      setError('')
      setLoadingList(false)
      return
    }

    if (silent && refreshInFlightRef.current) {
      return
    }
    refreshInFlightRef.current = true
    if (!silent) {
      setError('')
      setLoadingList(true)
    }

    try {
      const rows = await fetchReviewerCases()
      setCases(rows)
      setError('')
    } catch (err) {
      if (!silent) {
        setCases([])
      }
      setError(err.message || 'Unable to load cases for review.')
    } finally {
      refreshInFlightRef.current = false
      setLoadingList(false)
    }
  }, [])

  const hasProcessingCases = cases.some((c) => c.case_status === 'PROCESSING')

  useEffect(() => {
    let active = true
    async function init() {
      await loadCases({ silent: false })
    }
    if (active) {
      init()
    }
    if (IS_DEV_SAMPLE_MODE) {
      return () => {
        active = false
      }
    }

    function handleFocusOrVisible() {
      if (active && (typeof document === 'undefined' || !document.hidden)) {
        loadCases({ silent: true })
      }
    }

    window.addEventListener('focus', handleFocusOrVisible)
    document.addEventListener('visibilitychange', handleFocusOrVisible)

    return () => {
      active = false
      window.removeEventListener('focus', handleFocusOrVisible)
      document.removeEventListener('visibilitychange', handleFocusOrVisible)
    }
  }, [loadCases])

  useEffect(() => {
    if (IS_DEV_SAMPLE_MODE || !hasProcessingCases) {
      return undefined
    }
    const timer = setInterval(() => {
      if (typeof document === 'undefined' || !document.hidden) {
        loadCases({ silent: true })
      }
    }, POLL_INTERVAL_MS)
    return () => clearInterval(timer)
  }, [hasProcessingCases, loadCases])

  return (
    <section className="page space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-600">
          Review extracted policy compliance, clinical evidence findings, and admissibility confidence scores for claim cases.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => loadCases({ silent: false })}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 cursor-pointer"
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            Refresh
          </button>
          <Link
            to="/citations"
            className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 no-underline"
          >
            <FileText className="h-4 w-4" aria-hidden="true" />
            Citation Window
          </Link>
        </div>
      </div>

      {error ? (
        <p
          className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-semibold text-rose-800"
          role="alert"
        >
          {error}
        </p>
      ) : null}

      <article className="card">
        <div className="card-header-row">
          <h2 id="reviewer-cases-heading">Cases for Review</h2>
          <span className="meta-pill">{cases.length} case(s)</span>
        </div>

        {loadingList ? (
          <p className="text-sm text-slate-500">Loading cases…</p>
        ) : cases.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-6 text-center space-y-2">
            <p className="text-sm font-semibold text-slate-700">
              {error ? 'Cases could not be loaded from the backend.' : 'No claim cases found in the backend.'}
            </p>
            <p className="text-xs text-slate-500">
              {error
                ? 'Check that the backend API is running and retry with Refresh.'
                : 'Once medical coordinators upload and process cases, they appear here for review.'}
            </p>
          </div>
        ) : (
          <div
            className="table-wrapper"
            tabIndex={0}
            role="region"
            aria-labelledby="reviewer-cases-heading"
          >
            <table className="docs-table">
              <caption>Select Inspect Case to open full review details</caption>
              <thead>
                <tr>
                  <th scope="col">Case Number</th>
                  <th scope="col">Insurer</th>
                  <th scope="col">Hospital</th>
                  <th scope="col">Package</th>
                  <th scope="col">Confidence</th>
                  <th scope="col">Status</th>
                  <th scope="col">Action</th>
                </tr>
              </thead>
              <tbody>
                {cases.map((c) => {
                  const hospitalLabel =
                    c.hospital_name ||
                    (c.hospital_reg_no ? `Reg: ${c.hospital_reg_no}` : 'Not available')
                  return (
                    <tr key={c.case_id}>
                      <th scope="row">{c.case_number || c.case_id}</th>
                      <td>{c.insurer_name || 'Not available'}</td>
                      <td>{hospitalLabel}</td>
                      <td>{c.package_code || 'Not available'}</td>
                      <td className="font-semibold tabular-nums">
                        {(IS_DEV_SAMPLE_MODE || c.case_status === 'READY_FOR_REVIEW') &&
                        c.admissibility_score !== null &&
                        c.admissibility_score !== undefined
                          ? `${c.admissibility_score} / 100`
                          : '—'}
                      </td>
                      <td>
                        <StatusBadge status={c.case_status || c.pipeline_stage} />
                        {c.evaluation_note && <p className="mt-1 text-xs">{c.evaluation_note}</p>}
                      </td>
                      <td>
                        <Link
                          to={`/reviewer/cases/${encodeURIComponent(c.case_id)}`}
                          className="primary-button button-link text-xs py-1.5 px-3"
                        >
                          Inspect Case
                        </Link>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </article>
    </section>
  )
}
