import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { RefreshCw } from 'lucide-react'
import PageReplacementCard from '../../components/uploader/PageReplacementCard'
import { fetchRescanRequests, submitPageReplacement } from '../../services/uploaderService'

export default function RescanRequestsQueuePage() {
  const [requests, setRequests] = useState([])
  const [loading, setLoading] = useState(true)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setError('')
    try {
      const data = await fetchRescanRequests({ status: 'OPEN' })
      setRequests(data)
    } catch (err) {
      setError(err.message || 'Unable to load rescan requests.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    async function init() {
      try {
        const data = await fetchRescanRequests({ status: 'OPEN' })
        if (active) {
          setRequests(data)
          setError('')
        }
      } catch (err) {
        if (active) setError(err.message || 'Unable to load rescan requests.')
      } finally {
        if (active) setLoading(false)
      }
    }
    init()
    return () => {
      active = false
    }
  }, [])

  async function handleSubmitReplacement(req, file, reason) {
    setNotice('')
    await submitPageReplacement(req.doc_id, req.page_number, file, reason)
    setNotice(
      `Replacement for page ${req.page_number} of ${req.file_name} uploaded. Only page ${req.page_number} will be reprocessed.`,
    )
    await load()
  }

  return (
    <section className="page space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-600">
          Replace only the specific poor-quality page(s). Completed pages in multi-page documents remain untouched.
        </p>
        <button type="button" onClick={load} className="inline-flex items-center gap-1.5 secondary-button text-sm">
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          Refresh
        </button>
      </div>

      {notice ? (
        <p className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm font-medium text-emerald-900" role="status">
          {notice}
        </p>
      ) : null}
      {error ? (
        <p className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm font-semibold text-rose-800" role="alert">
          {error}
        </p>
      ) : null}

      {loading ? (
        <article className="card">
          <p className="text-sm text-slate-500">Loading page rescan requests…</p>
        </article>
      ) : requests.length === 0 ? (
        <article className="card">
          <p className="text-sm font-semibold text-slate-700">No open page rescan requests.</p>
        </article>
      ) : (
        <div className="space-y-3">
          {requests.map((req) => (
            <div key={req.rescan_id} className="space-y-1">
              <div className="flex justify-end">
                <Link to={`/cases/${req.case_id}?tab=rescans`} className="text-xs font-semibold text-teal-700 hover:underline">
                  Open Case {req.case_number} Workspace
                </Link>
              </div>
              <PageReplacementCard request={req} onSubmitReplacement={handleSubmitReplacement} />
            </div>
          ))}
        </div>
      )}
    </section>
  )
}
