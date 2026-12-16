import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { RefreshCw, Upload } from 'lucide-react'
import StatusBadge from '../../components/uploader/StatusBadge'
import { fetchCases } from '../../services/uploaderService'

export default function CasesListPage({ completedOnly = false }) {
  const [cases, setCases] = useState([])
  const [statusFilter, setStatusFilter] = useState('')
  const [searchTerm, setSearchTerm] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const effectiveFilter = completedOnly ? 'COMPLETED' : statusFilter

  const load = useCallback(async () => {
    setError('')
    try {
      const data = await fetchCases(effectiveFilter)
      setCases(data)
    } catch (err) {
      setError(err.message || 'Unable to load cases.')
    } finally {
      setLoading(false)
    }
  }, [effectiveFilter])

  useEffect(() => {
    let active = true
    async function init() {
      try {
        const data = await fetchCases(effectiveFilter)
        if (active) {
          setCases(data)
          setError('')
        }
      } catch (err) {
        if (active) setError(err.message || 'Unable to load cases.')
      } finally {
        if (active) setLoading(false)
      }
    }
    init()
    return () => {
      active = false
    }
  }, [effectiveFilter])

  const visibleCases = cases.filter((c) => {
    if (!searchTerm.trim()) return true
    const q = searchTerm.trim().toLowerCase()
    return (
      String(c.case_number || '').toLowerCase().includes(q) ||
      String(c.hospital_reg_no || '').toLowerCase().includes(q) ||
      String(c.patient_pseudo_id || '').toLowerCase().includes(q)
    )
  })

  return (
    <section className="page space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-600">
          {completedOnly
            ? 'Cases where all uploader actions, OCR verifications, and document RFIs are complete.'
            : 'All hospital medical document cases assigned to your account.'}
        </p>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={load}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 cursor-pointer"
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            Refresh
          </button>
          <Link
            to="/upload"
            className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 no-underline"
          >
            <Upload className="h-4 w-4" aria-hidden="true" />
            Upload Documents
          </Link>
        </div>
      </div>

      <article className="card">
        <search>
          <div className="flex flex-wrap items-end gap-3 mb-4">
            <div className="min-w-56 flex-1">
              <label htmlFor="case-search" className="block text-xs font-semibold text-slate-700 mb-1">
                Search by Case Number, Hospital, or Ref
              </label>
              <input
                id="case-search"
                type="search"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="e.g. GH-07-1010"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            {!completedOnly ? (
              <div className="min-w-48">
                <label htmlFor="case-status-filter" className="block text-xs font-semibold text-slate-700 mb-1">
                  Case Status
                </label>
                <select
                  id="case-status-filter"
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
                >
                  <option value="">All Statuses</option>
                  <option value="INTAKE">Intake</option>
                  <option value="PROCESSING">Processing</option>
                  <option value="WAITING_FOR_UPLOADER">Waiting for Uploader</option>
                  <option value="WAITING_FOR_HUMAN_REVIEW">Waiting for Human Review</option>
                  <option value="PACKAGE_MATCHING">Package Matching</option>
                  <option value="MISSING_DOCUMENTS">Missing Documents</option>
                  <option value="COMPLETED">Completed</option>
                  <option value="FAILED">Failed</option>
                </select>
              </div>
            ) : null}
          </div>
        </search>

        {error ? (
          <p className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm font-semibold text-rose-800" role="alert">
            {error}
          </p>
        ) : loading ? (
          <p className="text-sm text-slate-500">Loading cases…</p>
        ) : visibleCases.length === 0 ? (
          <p className="text-sm text-slate-500">No matching cases found.</p>
        ) : (
          <div className="table-wrapper" tabIndex={0} role="region" aria-label="Cases table">
            <table className="docs-table">
              <caption>Hospital medical claim cases</caption>
              <thead>
                <tr>
                  <th scope="col">Case Number</th>
                  <th scope="col">Hospital / Ref</th>
                  <th scope="col">Docs</th>
                  <th scope="col">Text Fixes</th>
                  <th scope="col">Rescans</th>
                  <th scope="col">Missing RFIs</th>
                  <th scope="col">Uploader Status</th>
                  <th scope="col">Action</th>
                </tr>
              </thead>
              <tbody>
                {visibleCases.map((c) => (
                  <tr key={c.case_id}>
                    <th scope="row">
                      <Link to={`/cases/${c.case_id}`} className="font-semibold text-teal-800 hover:underline">
                        {c.case_number}
                      </Link>
                    </th>
                    <td>
                      <div className="text-sm font-medium text-slate-800">{c.hospital_reg_no || '—'}</div>
                      <div className="text-xs text-slate-500">{c.patient_pseudo_id || ''}</div>
                    </td>
                    <td>{c.total_documents}</td>
                    <td>{c.uncertain_blocks_count}</td>
                    <td>{c.open_rescan_count}</td>
                    <td>{c.missing_mandatory_count}</td>
                    <td><StatusBadge status={c.uploader_status} /></td>
                    <td>
                      <Link to={`/cases/${c.case_id}`} className="secondary-button button-link text-xs">
                        Workspace
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </article>
    </section>
  )
}
