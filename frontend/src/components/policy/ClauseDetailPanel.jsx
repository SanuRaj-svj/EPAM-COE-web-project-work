import { useState } from 'react'
import { AlertTriangle, CheckCircle2, Clock, FileText, ShieldAlert, X, XCircle } from 'lucide-react'
import StatusBadge from '../uploader/StatusBadge'
import { formatMetadataValue } from '../../services/policyReviewService'

function formatTimestamp(isoString) {
  if (!isoString) return 'Not provided'
  const date = new Date(isoString)
  if (Number.isNaN(date.getTime())) return String(isoString)
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function formatConfidence(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return 'Not provided'
  }
  const num = Number(value)
  return num <= 1 ? `${Math.round(num * 100)}%` : `${Math.round(num)}%`
}

export default function ClauseDetailPanel({
  clause,
  isAdmin = false,
  history = [],
  historyLoading = false,
  historyError = '',
  submitting = false,
  decisionError = '',
  decisionSuccess = '',
  onSubmitDecision,
  onClose,
}) {
  const [reason, setReason] = useState('')
  const [validationError, setValidationError] = useState('')

  if (!clause) {
    return (
      <aside className="card p-6 text-center text-sm text-slate-500">
        Select a clause from the queue to inspect its wording, evidence excerpts, and audit history.
      </aside>
    )
  }

  const evidenceList = Array.isArray(clause.evidence) ? clause.evidence : []
  const attributeEntries =
    clause.attributes && typeof clause.attributes === 'object'
      ? Object.entries(clause.attributes).filter(
          ([, val]) => val !== null && val !== undefined && String(val).trim() !== '',
        )
      : []

  async function handleAction(targetStatus) {
    const trimmedReason = reason.trim()
    if ((targetStatus === 'APPROVED' || targetStatus === 'REJECTED') && !trimmedReason) {
      setValidationError('A non-empty reason is required when approving or rejecting a clause.')
      return
    }
    setValidationError('')
    const ok = await onSubmitDecision?.({
      candidateId: clause.clause_id,
      status: targetStatus,
      reason: trimmedReason,
    })
    if (ok) {
      setReason('')
    }
  }

  return (
    <aside
      className="card space-y-5"
      aria-label={`Clause details for ${clause.clause_id}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 pb-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-bold text-slate-900">
              Clause {formatMetadataValue(clause.clause_number, 'Unnumbered')}
            </h3>
            <StatusBadge status={clause.review_status || 'PENDING'} />
          </div>
          <p className="font-mono text-xs text-slate-500">{clause.clause_id}</p>
        </div>

        {onClose ? (
          <button
            type="button"
            onClick={onClose}
            aria-label="Close clause details"
            className="rounded-lg border border-slate-200 p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800 cursor-pointer"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        ) : null}
      </div>

      <dl className="grid grid-cols-2 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs sm:grid-cols-3">
        <div>
          <dt className="font-semibold text-slate-500">Category</dt>
          <dd className="mt-0.5 font-semibold text-slate-900">
            {formatMetadataValue(clause.primary_category).replace(/_/g, ' ')}
          </dd>
        </div>
        <div>
          <dt className="font-semibold text-slate-500">Confidence</dt>
          <dd className="mt-0.5 font-semibold text-slate-900">
            {formatConfidence(clause.classification_confidence)}
          </dd>
        </div>
        <div>
          <dt className="font-semibold text-slate-500">Source Pages</dt>
          <dd className="mt-0.5 font-semibold text-slate-900">
            {clause.page_start !== null && clause.page_start !== undefined
              ? clause.page_end && clause.page_end !== clause.page_start
                ? `Pages ${clause.page_start}–${clause.page_end}`
                : `Page ${clause.page_start}`
              : 'Not provided'}
          </dd>
        </div>
      </dl>

      <section className="space-y-2">
        <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
          Extracted Policy Wording
        </h4>
        <div className="rounded-lg border border-slate-200 bg-white p-3 text-sm leading-relaxed text-slate-800 whitespace-pre-wrap">
          {formatMetadataValue(clause.exact_text)}
        </div>
        {clause.normalized_text &&
        clause.normalized_text.trim() !== String(clause.exact_text || '').trim() ? (
          <details className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs text-slate-700">
            <summary className="cursor-pointer font-semibold text-slate-600">
              Normalized Text
            </summary>
            <p className="mt-2 whitespace-pre-wrap leading-relaxed">
              {clause.normalized_text}
            </p>
          </details>
        ) : null}
      </section>

      {attributeEntries.length > 0 ? (
        <section className="space-y-2">
          <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
            Extracted Attributes
          </h4>
          <dl className="grid grid-cols-1 gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs sm:grid-cols-2">
            {attributeEntries.map(([key, val]) => (
              <div key={key}>
                <dt className="font-semibold text-slate-500">
                  {key.replace(/_/g, ' ')}
                </dt>
                <dd className="mt-0.5 text-slate-800 break-words">
                  {typeof val === 'object' ? JSON.stringify(val) : String(val)}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      ) : null}

      <section className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
            Source Evidence Excerpts
          </h4>
          <span className="text-[11px] text-slate-500">
            {evidenceList.length} excerpt(s)
          </span>
        </div>
        <p className="rounded border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-600">
          Full policy PDF preview is not enabled in this phase. Inspect page references, offsets, and verbatim excerpts below.
        </p>
        {evidenceList.length === 0 ? (
          <p className="text-xs text-slate-500">No source evidence excerpts recorded.</p>
        ) : (
          <ul className="space-y-2">
            {evidenceList.map((ev, index) => (
              <li
                key={`${ev.page_number}-${ev.start_offset}-${index}`}
                className="rounded-lg border border-slate-200 bg-white p-3 text-xs space-y-1.5"
              >
                <div className="space-y-1 border-b border-slate-100 pb-2 text-[11px] text-slate-600">
                  <div className="flex items-center gap-1.5 font-semibold">
                    <FileText className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />
                    <span>Page: {ev.page_number ?? 'Not provided'}</span>
                  </div>
                  {ev.source_kind ? (
                    <div className="flex items-center gap-1.5">
                      <span className="font-semibold">Source:</span>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-700">
                        {ev.source_kind}
                      </span>
                    </div>
                  ) : null}
                  {ev.start_offset !== null && ev.start_offset !== undefined ? (
                    <div className="flex items-center gap-1.5">
                      <span className="font-semibold">Offsets:</span>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                        {ev.start_offset}–{ev.end_offset ?? '?'}
                      </span>
                    </div>
                  ) : null}
                </div>
                <blockquote className="border-l-2 border-slate-300 pl-2.5 text-slate-800 whitespace-pre-wrap">
                  {formatMetadataValue(ev.excerpt)}
                </blockquote>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="space-y-3 border-t border-slate-200 pt-4">
        <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
          Adjudication Decision
        </h4>

        {!isAdmin ? (
          <div
            className="flex items-start gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700"
            data-testid="reviewer-readonly-notice"
          >
            <ShieldAlert className="h-4 w-4 shrink-0 text-slate-500 mt-0.5" aria-hidden="true" />
            <p>
              Read-only reviewer view. Approving or rejecting policy clauses requires an allowlisted administrator.
            </p>
          </div>
        ) : (
          <div className="space-y-3" data-testid="admin-decision-controls">
            <div>
              <label
                htmlFor="clause-decision-reason"
                className="block text-xs font-semibold text-slate-700 mb-1"
              >
                Decision Reason (required for Approve / Reject)
              </label>
              <textarea
                id="clause-decision-reason"
                rows={3}
                maxLength={500}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                disabled={submitting}
                placeholder="Document verification notes against source wording…"
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#0c2340] focus:outline-none"
              />
            </div>

            {validationError ? (
              <p className="text-xs font-semibold text-rose-700" role="alert">
                {validationError}
              </p>
            ) : null}

            {decisionError ? (
              <div
                className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-800"
                role="alert"
              >
                <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
                <span>{decisionError}</span>
              </div>
            ) : null}

            {decisionSuccess ? (
              <div
                className="flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-800"
                role="status"
              >
                <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
                <span>{decisionSuccess}</span>
              </div>
            ) : null}

            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={submitting}
                onClick={() => handleAction('APPROVED')}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50 cursor-pointer"
              >
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                Approve Clause
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={() => handleAction('REJECTED')}
                className="inline-flex items-center gap-1.5 rounded-lg bg-rose-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-rose-800 disabled:opacity-50 cursor-pointer"
              >
                <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                Reject Clause
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={() => handleAction('NEEDS_REVIEW')}
                className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-900 hover:bg-amber-100 disabled:opacity-50 cursor-pointer"
              >
                Flag Needs Review
              </button>
            </div>
          </div>
        )}
      </section>

      <section className="space-y-2 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-1.5">
          <Clock className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
          <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
            Review Audit History
          </h4>
        </div>

        {historyLoading ? (
          <p className="text-xs text-slate-500">Loading review history…</p>
        ) : historyError ? (
          <p className="text-xs text-rose-700" role="alert">
            {historyError}
          </p>
        ) : history.length === 0 ? (
          <p className="text-xs text-slate-500">No review decisions recorded for this clause yet.</p>
        ) : (
          <ul className="space-y-2">
            {history.map((entry, idx) => (
              <li
                key={`${entry.timestamp}-${idx}`}
                className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs space-y-1"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-slate-800">
                    {entry.previous_status} → {entry.new_status}
                  </span>
                  <span className="text-[11px] text-slate-500">
                    {formatTimestamp(entry.timestamp)}
                  </span>
                </div>
                <p className="text-[11px] text-slate-600">
                  Actor: <span className="font-mono">{entry.reviewer}</span>
                </p>
                {entry.reason ? (
                  <p className="text-slate-700">Reason: {entry.reason}</p>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>
    </aside>
  )
}
