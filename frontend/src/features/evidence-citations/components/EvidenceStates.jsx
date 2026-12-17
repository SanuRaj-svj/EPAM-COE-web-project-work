import { AlertTriangle, FileX, Info, Loader2 } from 'lucide-react'

export function EvidenceLoadingState({ message = 'Loading clinical facts and evidence citations…' }) {
  return (
    <div
      className="flex items-center gap-2.5 rounded-lg border border-slate-200 bg-slate-50 px-4 py-6 text-sm text-slate-700"
      role="status"
      aria-live="polite"
    >
      <Loader2 className="h-4 w-4 animate-spin text-teal-700 shrink-0" aria-hidden="true" />
      <span>{message}</span>
    </div>
  )
}

export function EvidenceErrorState({ title = 'Unable to load evidence', message }) {
  return (
    <div
      className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-4 text-sm text-rose-900 space-y-1"
      role="alert"
    >
      <div className="flex items-center gap-2 font-semibold">
        <AlertTriangle className="h-4 w-4 text-rose-700 shrink-0" aria-hidden="true" />
        <span>{title}</span>
      </div>
      {message ? <p className="text-xs text-rose-800">{message}</p> : null}
    </div>
  )
}

export function EvidenceEmptyState({ title, description }) {
  return (
    <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center space-y-1">
      <FileX className="h-5 w-5 text-slate-400 mx-auto" aria-hidden="true" />
      <p className="text-sm font-semibold text-slate-800">{title}</p>
      {description ? <p className="text-xs text-slate-600">{description}</p> : null}
    </div>
  )
}

export function EvidenceWarningBanner({ warnings = [] }) {
  if (!Array.isArray(warnings) || warnings.length === 0) return null
  return (
    <div
      className="rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900 space-y-1"
      role="status"
    >
      <div className="flex items-center gap-1.5 font-semibold">
        <Info className="h-3.5 w-3.5 text-amber-700 shrink-0" aria-hidden="true" />
        <span>Evidence Metadata Notices</span>
      </div>
      <ul className="list-disc pl-5 space-y-0.5">
        {warnings.map((w, idx) => (
          <li key={`${idx}-${w}`}>{w}</li>
        ))}
      </ul>
    </div>
  )
}
