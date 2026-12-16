import { useId, useState } from 'react'
import { RefreshCw, Upload } from 'lucide-react'
import StatusBadge from './StatusBadge'

export default function PageReplacementCard({ request, onSubmitReplacement }) {
  const fileInputId = useId()
  const reasonInputId = useId()
  const [selectedFile, setSelectedFile] = useState(null)
  const [reason, setReason] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [previewError, setPreviewError] = useState(false)

  const metrics = request.quality_metrics || {}
  const isActionable = request.status === 'OPEN'

  async function handleSubmit(e) {
    e.preventDefault()
    setError('')
    if (!selectedFile) {
      setError(`Select a clearer image or single-page PDF for page ${request.page_number}.`)
      return
    }
    setSubmitting(true)
    try {
      await onSubmitReplacement(request, selectedFile, reason)
      setSelectedFile(null)
      setReason('')
    } catch (err) {
      setError(err.message || 'Page replacement failed.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Case {request.case_number || request.case_id} · {request.file_name || 'Document'}
          </p>
          <h3 className="text-base font-bold text-slate-900">
            Page {request.page_number}
            {request.total_pages ? ` of ${request.total_pages}` : ''} — Rescan Requested
          </h3>
        </div>
        <StatusBadge status={request.status} />
      </div>

      <div className="mt-3 grid gap-4 md:grid-cols-[200px_1fr]">
        <div className="flex flex-col gap-2">
          <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Original Page Preview
          </span>
          <div className="flex h-44 items-center justify-center rounded-lg border border-slate-200 bg-slate-50 p-2 overflow-hidden">
            {request.original_preview_url && !previewError ? (
              <img
                src={request.original_preview_url}
                alt={`Original page ${request.page_number} preview`}
                className="max-h-40 w-auto object-contain"
                onError={() => setPreviewError(true)}
              />
            ) : (
              <span className="text-xs italic text-slate-500 text-center">
                Original preview unavailable
              </span>
            )}
          </div>
        </div>

        <div className="flex flex-col justify-between gap-3">
          <div className="space-y-2">
            <p className="rounded-lg border border-orange-200 bg-orange-50 px-3 py-2 text-sm text-orange-900">
              {request.reason ||
                `Page ${request.page_number} could not be processed reliably. Please upload a clearer image of page ${request.page_number}.`}
            </p>
            <div className="flex flex-wrap gap-2 text-xs text-slate-600">
              <span className="rounded-md bg-slate-100 px-2.5 py-1">
                Sharpness: <strong>{metrics.sharpness ?? '—'}</strong>
              </span>
              <span className="rounded-md bg-slate-100 px-2.5 py-1">
                Contrast: <strong>{metrics.contrast ?? '—'}</strong>
              </span>
              <span className="rounded-md bg-slate-100 px-2.5 py-1">
                Brightness: <strong>{metrics.brightness ?? '—'}</strong>
              </span>
            </div>
          </div>

          {isActionable ? (
            <form onSubmit={handleSubmit} className="space-y-3 border-t border-slate-100 pt-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor={fileInputId}
                    className="block text-xs font-semibold text-slate-700 mb-1"
                  >
                    Replacement for Page {request.page_number} (PNG, JPG, or 1-page PDF)
                  </label>
                  <input
                    id={fileInputId}
                    type="file"
                    accept=".png,.jpg,.jpeg,.pdf"
                    onChange={(e) => {
                      setSelectedFile(e.target.files?.[0] || null)
                      setError('')
                    }}
                    className="block w-full text-sm text-slate-700 file:mr-3 file:rounded-md file:border file:border-slate-300 file:bg-slate-50 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-slate-700 hover:file:bg-slate-100"
                  />
                </div>
                <div>
                  <label
                    htmlFor={reasonInputId}
                    className="block text-xs font-semibold text-slate-700 mb-1"
                  >
                    Coordinator Note (Optional)
                  </label>
                  <input
                    id={reasonInputId}
                    type="text"
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    placeholder="e.g., Re-scanned at 300 DPI"
                    className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-900"
                  />
                </div>
              </div>

              {error ? (
                <p className="text-xs font-semibold text-rose-700" role="alert">
                  {error}
                </p>
              ) : null}

              <button
                type="submit"
                disabled={submitting}
                className="inline-flex items-center gap-2 rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60 cursor-pointer"
              >
                {submitting ? (
                  <RefreshCw className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <Upload className="h-4 w-4" aria-hidden="true" />
                )}
                {submitting
                  ? 'Uploading & Reprocessing Page…'
                  : `Submit Page ${request.page_number} Replacement`}
              </button>
            </form>
          ) : (
            <p className="text-xs font-medium text-slate-600">
              Status: {request.status}
              {request.resolved_page_version ? ` (Resolved with page v${request.resolved_page_version})` : ''}
            </p>
          )}
        </div>
      </div>
    </article>
  )
}
