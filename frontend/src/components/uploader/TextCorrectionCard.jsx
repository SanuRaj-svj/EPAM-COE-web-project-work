import { useId, useState } from 'react'
import { AlertTriangle, CheckCircle2, EyeOff } from 'lucide-react'
import StatusBadge from './StatusBadge'

export default function TextCorrectionCard({ block, onSubmitCorrection }) {
  const inputId = useId()
  const [editedText, setEditedText] = useState(
    block.corrected_text ?? block.original_text ?? '',
  )
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [imageError, setImageError] = useState(false)

  const confidence =
    typeof block.confidence === 'number'
      ? block.confidence.toFixed(2)
      : block.raw_confidence != null
        ? Number(block.raw_confidence).toFixed(2)
        : '—'

  const isUnreadable =
    block.task_status === 'UNREADABLE' ||
    block.verified_status === 'UNREADABLE_REPORTED'

  async function handleAction(action) {
    setError('')
    if (action === 'EDIT' && !editedText.trim()) {
      setError('Enter the corrected text before saving.')
      return
    }
    setSubmitting(true)
    try {
      await onSubmitCorrection(block, action, editedText.trim())
    } catch (err) {
      setError(err.message || 'Could not save OCR correction.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="font-semibold text-slate-900">
            {block.file_name || 'Document'}
          </span>
          <span className="text-slate-400">·</span>
          <span className="font-mono text-xs text-slate-700">
            Case {block.case_number || block.case_id}
          </span>
          <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-xs font-semibold text-slate-800">
            p{block.page_number} #{block.block_id}
          </span>
          <span className="rounded-md bg-amber-50 px-2 py-0.5 text-xs font-semibold text-amber-800 border border-amber-200">
            conf {confidence}
          </span>
          {block.is_critical ? (
            <span className="inline-flex items-center gap-1 rounded-md bg-rose-50 px-2 py-0.5 text-xs font-bold text-rose-700 border border-rose-200">
              <AlertTriangle className="h-3 w-3" aria-hidden="true" />
              CRITICAL
            </span>
          ) : null}
        </div>
        <StatusBadge status={block.task_status || block.verified_status || block.routing_decision} />
      </div>

      <div className="mt-3 grid gap-4 md:grid-cols-[220px_1fr]">
        <div className="flex flex-col gap-2">
          <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Cropped Scan Region
          </span>
          <div className="flex min-h-20 items-center justify-center rounded-lg border border-slate-200 bg-slate-50 p-2 overflow-hidden">
            {block.snippet_url && !imageError ? (
              <img
                src={block.snippet_url}
                alt={`Cropped OCR region page ${block.page_number} block ${block.block_id}`}
                className="max-h-24 w-auto object-contain"
                onError={() => setImageError(true)}
              />
            ) : (
              <span className="text-xs italic text-slate-500">
                Preview crop unavailable
              </span>
            )}
          </div>
          <div className="rounded-md bg-slate-50 px-2.5 py-1.5 text-xs text-slate-600 border border-slate-200">
            <span className="font-semibold text-slate-700">Original OCR:</span>{' '}
            <code className="font-mono text-slate-900">{block.original_text}</code>
          </div>
        </div>

        <div className="flex flex-col justify-between gap-3">
          <div>
            <label
              htmlFor={inputId}
              className="block text-sm font-semibold text-slate-800 mb-1.5"
            >
              Corrected Text
            </label>
            <input
              id={inputId}
              type="text"
              value={editedText}
              onChange={(e) => setEditedText(e.target.value)}
              disabled={submitting}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-base text-slate-900 focus:border-teal-600 focus:outline-none"
              placeholder="Enter verified text as seen in scan"
            />
            {isUnreadable ? (
              <p className="mt-1.5 text-xs font-medium text-rose-700">
                Marked unreadable — routed for reviewer exception; not treated as verified text.
              </p>
            ) : null}
            {error ? (
              <p className="mt-1.5 text-xs font-semibold text-rose-700" role="alert">
                {error}
              </p>
            ) : null}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={submitting}
              onClick={() => handleAction('EDIT')}
              className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-3.5 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60 cursor-pointer"
            >
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
              {submitting ? 'Saving…' : 'Save Correction'}
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={() => handleAction('CONFIRM')}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-60 cursor-pointer"
            >
              Correct as Shown
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={() => handleAction('UNREADABLE')}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-sm font-semibold text-rose-800 hover:bg-rose-100 disabled:opacity-60 cursor-pointer"
            >
              <EyeOff className="h-4 w-4" aria-hidden="true" />
              Mark Unreadable
            </button>
          </div>
        </div>
      </div>
    </article>
  )
}
