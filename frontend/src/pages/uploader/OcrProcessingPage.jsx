import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Play, RefreshCw } from 'lucide-react'
import StatusBadge from '../../components/uploader/StatusBadge'
import { fetchProcessingJobs, processJobsNow } from '../../services/uploaderService'

export default function OcrProcessingPage() {
  const [jobs, setJobs] = useState([])
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setError('')
    try {
      const data = await fetchProcessingJobs()
      setJobs(data)
    } catch (err) {
      setError(err.message || 'Unable to load processing jobs.')
    } finally {
      setLoading(false)
    }
  }, [])

  const hasActiveJobs = jobs.some((j) =>
    ['QUEUED', 'RUNNING'].includes(String(j.status || '').toUpperCase()),
  )

  useEffect(() => {
    let active = true
    async function init() {
      try {
        const data = await fetchProcessingJobs()
        if (active) {
          setJobs(data)
          setError('')
        }
      } catch (err) {
        if (active) setError(err.message || 'Unable to load processing jobs.')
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
    if (!hasActiveJobs) return undefined
    const timer = setInterval(() => {
      if (typeof document === 'undefined' || !document.hidden) {
        load()
      }
    }, 15000)
    return () => clearInterval(timer)
  }, [hasActiveJobs, load])

  async function handleRunNow() {
    setRunning(true)
    setMessage('')
    setError('')
    try {
      const res = await processJobsNow()
      setMessage(`Processed ${res.processed?.length || 0} queued job(s).`)
      await load()
    } catch (err) {
      setError(err.message || 'Could not process jobs.')
    } finally {
      setRunning(false)
    }
  }

  return (
    <section className="page space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-600">
          Real-time background processing jobs across documents and individual replacement pages.
        </p>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleRunNow}
            disabled={running}
            className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-3.5 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60 cursor-pointer"
          >
            <Play className="h-4 w-4" aria-hidden="true" />
            {running ? 'Running…' : 'Process Queued Jobs'}
          </button>
          <button
            type="button"
            onClick={load}
            className="inline-flex items-center gap-1.5 secondary-button text-sm"
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            Refresh
          </button>
        </div>
      </div>

      {message ? (
        <p className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm font-medium text-emerald-900" role="status">
          {message}
        </p>
      ) : null}
      {error ? (
        <p className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm font-semibold text-rose-800" role="alert">
          {error}
        </p>
      ) : null}

      <article className="card">
        <div className="card-header-row">
          <h2 id="ocr-jobs-heading">Processing Queue</h2>
          <span className="meta-pill">{jobs.length} job(s)</span>
        </div>

        {loading ? (
          <p className="text-sm text-slate-500">Loading jobs…</p>
        ) : jobs.length === 0 ? (
          <p className="text-sm text-slate-500">No processing jobs recorded yet.</p>
        ) : (
          <div className="table-wrapper" tabIndex={0} role="region" aria-labelledby="ocr-jobs-heading">
            <table className="docs-table">
              <caption>Background OCR and pipeline jobs</caption>
              <thead>
                <tr>
                  <th scope="col">Case</th>
                  <th scope="col">Job Type</th>
                  <th scope="col">Target</th>
                  <th scope="col">Status</th>
                  <th scope="col">Retries</th>
                  <th scope="col">Created</th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((j) => (
                  <tr key={j.job_id}>
                    <th scope="row">
                      <Link to={`/cases/${j.case_id}?tab=history`} className="font-semibold text-teal-800 hover:underline">
                        {j.case_number || j.case_id.slice(0, 8)}
                      </Link>
                    </th>
                    <td>{j.job_type}</td>
                    <td>{j.page_number ? `Page ${j.page_number}` : j.doc_id ? `Doc ${j.doc_id.slice(0, 8)}…` : 'Case'}</td>
                    <td><StatusBadge status={j.status} /></td>
                    <td>{j.retry_count}</td>
                    <td>{j.created_at ? new Date(j.created_at).toLocaleString() : '—'}</td>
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
