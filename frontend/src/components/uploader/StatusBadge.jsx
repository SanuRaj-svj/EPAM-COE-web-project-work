const STATUS_STYLES = {
  COMPLETED: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  OCR_COMPLETED: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  VERIFIED: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  RESOLVED: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  HUMAN_VERIFIED: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  COMPLETE: 'bg-emerald-50 text-emerald-800 border-emerald-200',

  PROCESSING: 'bg-sky-50 text-sky-800 border-sky-200',
  PROCESSING_OCR: 'bg-sky-50 text-sky-800 border-sky-200',
  REPROCESSING: 'bg-sky-50 text-sky-800 border-sky-200',
  PACKAGE_MATCHING: 'bg-sky-50 text-sky-800 border-sky-200',
  QUEUED: 'bg-indigo-50 text-indigo-800 border-indigo-200',
  UPLOADED: 'bg-slate-100 text-slate-700 border-slate-300',
  INTAKE: 'bg-slate-100 text-slate-700 border-slate-300',
  RUNNING: 'bg-sky-50 text-sky-800 border-sky-200',

  ACTION_REQUIRED: 'bg-amber-50 text-amber-800 border-amber-300',
  WAITING_FOR_UPLOADER: 'bg-amber-50 text-amber-800 border-amber-300',
  WAITING_FOR_HUMAN_REVIEW: 'bg-violet-50 text-violet-800 border-violet-300',
  RFI_RESCAN_REQUIRED: 'bg-orange-50 text-orange-800 border-orange-300',
  WAITING_FOR_REPLACEMENT: 'bg-orange-50 text-orange-800 border-orange-300',
  MISSING_DOCUMENTS: 'bg-amber-50 text-amber-900 border-amber-300',
  OPEN: 'bg-orange-50 text-orange-800 border-orange-300',
  PENDING: 'bg-amber-50 text-amber-800 border-amber-300',
  STILL_MISSING: 'bg-rose-50 text-rose-800 border-rose-300',

  FAILED: 'bg-rose-50 text-rose-800 border-rose-300',
  UNREADABLE_REPORTED: 'bg-rose-50 text-rose-800 border-rose-300',
  SUPERSEDED: 'bg-slate-100 text-slate-500 border-slate-200',
  MANDATORY: 'bg-rose-50 text-rose-800 border-rose-200',
  CONDITIONAL: 'bg-slate-100 text-slate-700 border-slate-300',

  // Team 1 / Team 2 / Team 4 / Team 5 Reviewer statuses
  READY_FOR_REVIEW: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  PROCESSING_FAILED: 'bg-rose-50 text-rose-800 border-rose-300',
  RECOMMEND_APPROVAL: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  RECOMMEND_REJECTION: 'bg-rose-50 text-rose-800 border-rose-300',
  REQUEST_ADDITIONAL_INFO: 'bg-amber-50 text-amber-900 border-amber-300',
  RECOMMENDATION_RECORDED: 'bg-teal-50 text-teal-800 border-teal-200',
  APPROVED: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  SUPPORTED: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  SUPPORTS_COVERAGE: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  CORROBORATED: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  CONFLICT: 'bg-rose-50 text-rose-800 border-rose-300',
  CONFLICT_FOUND: 'bg-rose-50 text-rose-800 border-rose-300',
  REJECTED: 'bg-rose-50 text-rose-800 border-rose-300',
  NEEDS_REVIEW: 'bg-amber-50 text-amber-800 border-amber-300',
  EVIDENCE_INCOMPLETE: 'bg-amber-50 text-amber-900 border-amber-300',
  INSUFFICIENT_PATIENT_EVIDENCE: 'bg-orange-50 text-orange-800 border-orange-300',
  NO_APPROVED_POLICY_CLAUSES: 'bg-rose-50 text-rose-800 border-rose-300',
  NO_POLICY_MATCH: 'bg-slate-100 text-slate-700 border-slate-300',
  SUPPORTING_ONLY: 'bg-sky-50 text-sky-800 border-sky-200',
  INVESTIGATION_SKIPPED: 'bg-slate-100 text-slate-600 border-slate-300',
  SINGLE_SOURCE: 'bg-sky-50 text-sky-800 border-sky-200',
  NO_SOURCE_DOCUMENT: 'bg-orange-50 text-orange-800 border-orange-300',
  NO_EVIDENCE: 'bg-rose-50 text-rose-800 border-rose-300',
}

export default function StatusBadge({ status, label }) {
  const normalized = String(status || 'UNKNOWN').toUpperCase()
  const cls = STATUS_STYLES[normalized] || 'bg-slate-100 text-slate-700 border-slate-300'
  const text = label || normalized.replace(/_/g, ' ')

  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold tracking-wide whitespace-nowrap ${cls}`}
    >
      {text}
    </span>
  )
}
