import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bell, RefreshCw } from 'lucide-react'
import { fetchNotifications } from '../../services/uploaderService'

export default function NotificationsPage() {
  const [notifications, setNotifications] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setError('')
    try {
      const data = await fetchNotifications()
      setNotifications(data)
    } catch (err) {
      setError(err.message || 'Unable to load notifications.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    async function init() {
      try {
        const data = await fetchNotifications()
        if (active) {
          setNotifications(data)
          setError('')
        }
      } catch (err) {
        if (active) setError(err.message || 'Unable to load notifications.')
      } finally {
        if (active) setLoading(false)
      }
    }
    init()
    return () => {
      active = false
    }
  }, [])

  return (
    <section className="page space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-600">
          Updates on OCR completion, uncertain text alerts, page rescan requests, and missing-document RFIs.
        </p>
        <button type="button" onClick={load} className="inline-flex items-center gap-1.5 secondary-button text-sm">
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          Refresh
        </button>
      </div>

      {error ? (
        <p className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm font-semibold text-rose-800" role="alert">
          {error}
        </p>
      ) : null}

      <article className="card">
        {loading ? (
          <p className="text-sm text-slate-500">Loading notifications…</p>
        ) : notifications.length === 0 ? (
          <div className="flex items-center gap-2 text-sm text-slate-500">
            <Bell className="h-4 w-4" aria-hidden="true" />
            <span>No notifications yet.</span>
          </div>
        ) : (
          <ul className="space-y-2.5 list-none p-0 m-0">
            {notifications.map((n) => (
                <li
                  key={n.notification_id}
                  className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-teal-200 bg-teal-50/40 p-3.5"
                >
                  <div>
                    <p className="text-sm font-bold text-slate-900">{n.title}</p>
                    <p className="text-sm text-slate-600 mt-0.5">{n.message}</p>
                    <div className="mt-1.5 flex items-center gap-3 text-xs text-slate-500">
                      <span>{n.created_at ? new Date(n.created_at).toLocaleString() : ''}</span>
                      {n.case_id ? (
                        <Link to={`/cases/${n.case_id}`} className="font-semibold text-teal-700 hover:underline">
                          Open Case
                        </Link>
                      ) : null}
                    </div>
                  </div>
                  <span className="text-xs font-semibold text-teal-800 uppercase">{n.type}</span>
                </li>
            ))}
          </ul>
        )}
      </article>
    </section>
  )
}
