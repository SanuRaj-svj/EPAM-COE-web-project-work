import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  FileText,
  FolderOpen,
  RefreshCw,
  ScanLine,
  Upload,
} from 'lucide-react'
import StatusBadge from '../../components/uploader/StatusBadge'
import { fetchDashboardSummary } from '../../services/uploaderService'

const KPI_CARDS = [
  { key: 'total_assigned_cases', label: 'Total Assigned Cases', icon: FolderOpen, tone: 'text-slate-700 bg-slate-100', to: '/cases' },
  { key: 'documents_uploaded', label: 'Documents Uploaded', icon: FileText, tone: 'text-teal-700 bg-teal-50', to: '/cases' },
  { key: 'ocr_processing', label: 'OCR Processing', icon: Activity, tone: 'text-sky-700 bg-sky-50', to: '/ocr-processing' },
  { key: 'action_required', label: 'Action Required (Text)', icon: AlertCircle, tone: 'text-amber-700 bg-amber-50', to: '/text-corrections' },
  { key: 'pending_rescan', label: 'Pending Rescan', icon: ScanLine, tone: 'text-orange-700 bg-orange-50', to: '/rescan-requests' },
  { key: 'missing_document_requests', label: 'Missing Document RFIs', icon: Upload, tone: 'text-rose-700 bg-rose-50', to: '/missing-documents' },
  { key: 'completed_uploader_tasks', label: 'Completed Uploader Tasks', icon: CheckCircle2, tone: 'text-emerald-700 bg-emerald-50', to: '/completed-cases' },
]

export default function DashboardOverview() {
  const [summary, setSummary] = useState(null)
  const [recentCases, setRecentCases] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setError('')
    try {
      const data = await fetchDashboardSummary()
      setSummary(data.summary || {})
      setRecentCases(data.recent_cases || [])
    } catch (err) {
      setError(err.message || 'Unable to load dashboard summary.')
    } finally {
      setLoading(false)
    }
  }, [])

  const hasActiveWork =
    Boolean(summary?.ocr_processing > 0) ||
    recentCases.some((c) => ['PROCESSING', 'PACKAGE_MATCHING'].includes(String(c.uploader_status || '').toUpperCase()))

  useEffect(() => {
    let active = true
    async function init() {
      try {
        const data = await fetchDashboardSummary()
        if (active) {
          setSummary(data.summary || {})
          setRecentCases(data.recent_cases || [])
          setError('')
        }
      } catch (err) {
        if (active) setError(err.message || 'Unable to load dashboard summary.')
      } finally {
        if (active) setLoading(false)
      }
    }
    init()
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (!hasActiveWork) return undefined
    const timer = setInterval(() => {
      if (typeof document === 'undefined' || !document.hidden) {
        load()
      }
    }, 20000)
    return () => clearInterval(timer)
  }, [hasActiveWork, load])

  return (
    <section className="page space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm text-slate-600">
            Monitor patient case uploads, independent OCR progress, text corrections, page rescans, and missing-document RFIs.
          </p>
        </div>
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

      {error ? (
        <p className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-semibold text-rose-800" role="alert">
          {error}
        </p>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {KPI_CARDS.map((item) => {
          const Icon = item.icon
          const val = loading ? '—' : (summary?.[item.key] ?? 0)
          return (
            <Link
              key={item.key}
              to={item.to}
              className="group rounded-xl border border-slate-200 bg-white p-4 shadow-xs transition hover:border-teal-500 no-underline"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  {item.label}
                </span>
                <span className={`rounded-lg p-2 ${item.tone}`}>
                  <Icon className="h-4 w-4" aria-hidden="true" />
                </span>
              </div>
              <p className="mt-3 text-2xl font-bold text-slate-900">{val}</p>
            </Link>
          )
        })}
      </div>

      <article className="card">
        <div className="card-header-row">
          <h2 id="recent-cases-heading">Recent Cases</h2>
          <Link to="/cases" className="text-sm font-semibold text-teal-700 hover:underline">
            View All Cases
          </Link>
        </div>

        {loading ? (
          <p className="text-sm text-slate-500">Loading cases…</p>
        ) : recentCases.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-6 text-center">
            <p className="text-sm font-semibold text-slate-700">No cases assigned or uploaded yet.</p>
            <p className="mt-1 text-xs text-slate-500">
              Upload medical documents for a patient case to start OCR processing.
            </p>
          </div>
        ) : (
          <div
            className="table-wrapper"
            tabIndex={0}
            role="region"
            aria-labelledby="recent-cases-heading"
          >
            <table className="docs-table">
              <caption>Recent hospital coordinator cases</caption>
              <thead>
                <tr>
                  <th scope="col">Case ID / Number</th>
                  <th scope="col">Hospital / Ref</th>
                  <th scope="col">Documents</th>
                  <th scope="col">Pending Actions</th>
                  <th scope="col">Status</th>
                  <th scope="col">Workspace</th>
                </tr>
              </thead>
              <tbody>
                {recentCases.map((c) => (
                  <tr key={c.case_id}>
                    <th scope="row">
                      <Link
                        to={`/cases/${c.case_id}`}
                        className="font-semibold text-teal-800 hover:underline"
                      >
                        {c.case_number}
                      </Link>
                    </th>
                    <td>{c.hospital_reg_no || c.patient_pseudo_id || '—'}</td>
                    <td>{c.total_documents}</td>
                    <td>
                      <div className="flex flex-wrap gap-1.5 text-xs">
                        {c.uncertain_blocks_count > 0 ? (
                          <span className="rounded bg-amber-50 px-2 py-0.5 font-semibold text-amber-800 border border-amber-200">
                            {c.uncertain_blocks_count} text
                          </span>
                        ) : null}
                        {c.open_rescan_count > 0 ? (
                          <span className="rounded bg-orange-50 px-2 py-0.5 font-semibold text-orange-800 border border-orange-200">
                            {c.open_rescan_count} rescan
                          </span>
                        ) : null}
                        {c.missing_mandatory_count > 0 ? (
                          <span className="rounded bg-rose-50 px-2 py-0.5 font-semibold text-rose-800 border border-rose-200">
                            {c.missing_mandatory_count} RFI doc
                          </span>
                        ) : null}
                        {c.uncertain_blocks_count === 0 &&
                        c.open_rescan_count === 0 &&
                        c.missing_mandatory_count === 0 ? (
                          <span className="text-slate-400">None</span>
                        ) : null}
                      </div>
                    </td>
                    <td>
                      <StatusBadge status={c.uploader_status} />
                    </td>
                    <td>
                      <Link
                        to={`/cases/${c.case_id}`}
                        className="secondary-button button-link text-xs"
                      >
                        Open Case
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
