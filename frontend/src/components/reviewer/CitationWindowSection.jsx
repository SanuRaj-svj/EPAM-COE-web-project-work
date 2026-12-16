import { FileText } from 'lucide-react'
import StatusBadge from '../uploader/StatusBadge'

// Reusable integration slot for Team 3's Citation Window inside the selected Case Review workspace.
export default function CitationWindowSection({ caseNumber }) {
  return (
    <article className="card space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-3">
        <div className="flex items-center gap-2">
          <FileText className="h-5 w-5 text-teal-700" aria-hidden="true" />
          <div>
            <h2 className="mb-0">Citation Window</h2>
            <p className="text-xs text-slate-600 mt-0.5">
              Case Number: <strong>{caseNumber || 'Not available'}</strong>
            </p>
          </div>
        </div>
        <StatusBadge status="PENDING" label="Pending Team 3 Integration" />
      </div>

      <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-6 space-y-2">
        <p className="text-sm font-medium text-slate-800">
          Evidence citations and supporting document inspection for this case will be integrated here when Team 3 completes its Citation Window component.
        </p>
        <p className="text-xs text-slate-500">
          Your selected case and review context remain active while switching between sections.
        </p>
      </div>
    </article>
  )
}
