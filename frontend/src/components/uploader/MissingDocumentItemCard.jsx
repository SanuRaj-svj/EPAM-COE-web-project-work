import { useId, useState } from 'react'
import { FilePlus2, RefreshCw } from 'lucide-react'
import StatusBadge from './StatusBadge'

export default function MissingDocumentItemCard({ item, rfiId, onUploadItem }) {
  const inputId = useId()
  const [file, setFile] = useState(null)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState('')

  const fulfilmentStatus = item.fulfilment_status || item.status || 'PENDING'
  const needsUpload = fulfilmentStatus !== 'VERIFIED'

  async function handleSubmit(e) {
    e.preventDefault()
    setError('')
    if (!file) {
      setError(`Choose a PDF or image file for ${item.document_name}.`)
      return
    }
    setUploading(true)
    try {
      await onUploadItem(rfiId, item.item_id, file)
      setFile(null)
    } catch (err) {
      setError(err.message || 'Upload failed.')
    } finally {
      setUploading(false)
    }
  }

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h4 className="text-base font-bold text-slate-900">{item.document_name}</h4>
            <StatusBadge status={item.requirement_type || 'MANDATORY'} />
            <StatusBadge status={fulfilmentStatus} />
          </div>
          <p className="mt-1 text-sm text-slate-600">
            {item.reason || 'Required supporting medical document.'}
          </p>
          {item.source_reference ? (
            <p className="mt-1 text-xs font-medium text-slate-500">
              Reference: {item.source_reference}
            </p>
          ) : null}
        </div>
      </div>

      {needsUpload ? (
        <form onSubmit={handleSubmit} className="mt-3 flex flex-wrap items-end gap-3 border-t border-slate-100 pt-3">
          <div className="min-w-60 flex-1">
            <label htmlFor={inputId} className="block text-xs font-semibold text-slate-700 mb-1">
              Upload {item.document_name}
            </label>
            <input
              id={inputId}
              type="file"
              accept=".pdf,.png,.jpg,.jpeg"
              onChange={(e) => {
                setFile(e.target.files?.[0] || null)
                setError('')
              }}
              className="block w-full text-sm text-slate-700 file:mr-3 file:rounded-md file:border file:border-slate-300 file:bg-slate-50 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-slate-700 hover:file:bg-slate-100"
            />
          </div>
          <button
            type="submit"
            disabled={uploading}
            className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-3.5 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60 cursor-pointer"
          >
            {uploading ? (
              <RefreshCw className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <FilePlus2 className="h-4 w-4" aria-hidden="true" />
            )}
            {uploading ? 'Uploading…' : 'Upload & Submit'}
          </button>
        </form>
      ) : null}

      {error ? (
        <p className="mt-2 text-xs font-semibold text-rose-700" role="alert">
          {error}
        </p>
      ) : null}
    </article>
  )
}
