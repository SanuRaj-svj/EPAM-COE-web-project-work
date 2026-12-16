import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { RefreshCw } from 'lucide-react'
import MissingDocumentItemCard from '../../components/uploader/MissingDocumentItemCard'
import StatusBadge from '../../components/uploader/StatusBadge'
import { fetchRfis, uploadMissingRfiDocument } from '../../services/uploaderService'

export default function MissingDocumentsRfiPage() {
  const [rfis, setRfis] = useState([])
  const [loading, setLoading] = useState(true)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setError('')
    try {
      const data = await fetchRfis()
      setRfis(data)
    } catch (err) {
      setError(err.message || 'Unable to load missing-document RFIs.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    async function init() {
      try {
        const data = await fetchRfis()
        if (active) {
          setRfis(data)
          setError('')
        }
      } catch (err) {
        if (active) setError(err.message || 'Unable to load missing-document RFIs.')
      } finally {
        if (active) setLoading(false)
      }
    }
    init()
    return () => {
      active = false
    }
  }, [])

  async function handleUploadItem(rfiId, itemId, file) {
    setNotice('')
    await uploadMissingRfiDocument(rfiId, itemId, file)
    setNotice('Document uploaded against RFI requirement and queued for targeted OCR & re-evaluation.')
    await load()
  }

  return (
    <section className="page space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-600">
          Upload missing medical documents requested by package matching directly against the existing patient case and RFI item.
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
          <p className="text-sm text-slate-500">Loading RFI requests…</p>
        </article>
      ) : rfis.length === 0 ? (
        <article className="card">
          <p className="text-sm font-semibold text-slate-700">No missing-document RFIs found.</p>
        </article>
      ) : (
        <div className="space-y-4">
          {rfis.map((rfi) => (
            <article key={rfi.rfi_id} className="card space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                <div>
                  <h2 className="mb-0 text-base font-bold text-slate-900">
                    <Link to={`/cases/${rfi.case_id}?tab=rfis`} className="text-teal-800 hover:underline">
                      Case {rfi.case_number}
                    </Link>{' '}
                    · Package {rfi.matched_package_code || 'Pending'}
                  </h2>
                  <p className="text-xs text-slate-500 mt-0.5">
                    {rfi.rfi_message || 'Document completeness evaluation'}
                  </p>
                </div>
                <StatusBadge status={rfi.rfi_status} />
              </div>

              {rfi.items?.length ? (
                <div className="space-y-2.5">
                  {rfi.items.map((item) => (
                    <MissingDocumentItemCard
                      key={item.item_id}
                      item={item}
                      rfiId={rfi.rfi_id}
                      onUploadItem={handleUploadItem}
                    />
                  ))}
                </div>
              ) : (
                <p className="text-sm text-slate-600">
                  {rfi.rfi_status === 'complete'
                    ? 'All mandatory document requirements have been fulfilled.'
                    : 'No individual missing document items pending.'}
                </p>
              )}
            </article>
          ))}
        </div>
      )}
    </section>
  )
}
