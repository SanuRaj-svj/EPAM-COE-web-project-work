import { useId, useRef, useState } from 'react'
import { CheckCircle2 } from 'lucide-react'
import StatusBadge from '../uploader/StatusBadge'
import { submitReviewerDecision } from '../../services/reviewerService'

const DECISION_OPTIONS = [
  {
    value: 'RECOMMEND_APPROVAL',
    label: 'Recommend Approval',
    hint: 'Evidence and policy checks support claim admissibility.',
  },
  {
    value: 'RECOMMEND_REJECTION',
    label: 'Recommend Rejection',
    hint: 'Policy exclusion, conflict, or unmet eligibility prevents admissibility.',
  },
  {
    value: 'REQUEST_ADDITIONAL_INFO',
    label: 'Request Additional Information',
    hint: 'Further clinical clarification or supporting documentation is needed.',
  },
]

function formatTimestamp(isoString) {
  if (!isoString) return 'Not available'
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

export default function ReviewerDecisionSection({
  caseId, evaluationId, ready, mayApprove, note,
  decisionRecord,
  readOnlyDemo = false,
  onDecisionSaved,
}) {
  const headingId = useId()
  const reasonId = useId()
  const reasonHelpId = useId()
  const reasonErrorId = useId()
  const decisionErrorId = useId()
  const remarksId = useId()

  const firstRadioRef = useRef(null)
  const reasonRef = useRef(null)

  const [decision, setDecision] = useState('')
  const [reason, setReason] = useState('')
  const [remarks, setRemarks] = useState('')

  const [decisionTouched, setDecisionTouched] = useState(false)
  const [reasonTouched, setReasonTouched] = useState(false)
  const [submitAttempted, setSubmitAttempted] = useState(false)

  const [submitting, setSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState('')

  if (decisionRecord?.decision) {
    return (
      <article className="card space-y-4" aria-labelledby={headingId}>
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-3">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="h-5 w-5 text-emerald-700" aria-hidden="true" />
            <div>
              <h2 id={headingId} className="mb-0">
                Reviewer Decision &amp; Response
              </h2>
              <p className="text-xs text-slate-600 mt-0.5">
                Recorded reviewer assessment (decision-support recommendation; does not automatically approve or reject claims).
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={decisionRecord.decision} label={decisionRecord.decision_label} />
            <StatusBadge status={decisionRecord.review_status || 'RECOMMENDATION_RECORDED'} />
          </div>
        </div>

        <dl className="detail-grid" role="status">
          <div className="detail-item">
            <dt>Recorded Decision</dt>
            <dd>{decisionRecord.decision_label || decisionRecord.decision}</dd>
          </div>
          <div className="detail-item">
            <dt>Current Review Status</dt>
            <dd>{String(decisionRecord.review_status || 'RECOMMENDATION_RECORDED').replace(/_/g, ' ')}</dd>
          </div>
          <div className="detail-item">
            <dt>Reviewer Identity</dt>
            <dd>
              {decisionRecord.reviewer_name || 'Not available'}
              {decisionRecord.reviewer_email ? ` (${decisionRecord.reviewer_email})` : ''}
            </dd>
          </div>
          <div className="detail-item">
            <dt>Submitted At</dt>
            <dd>{formatTimestamp(decisionRecord.submitted_at)}</dd>
          </div>
        </dl>

        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 space-y-2 text-sm">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">Reason</p>
            <p className="text-slate-900 mt-0.5">{decisionRecord.reason || 'Not available'}</p>
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">Reviewer Remarks</p>
            <p className="text-slate-800 mt-0.5">
              {decisionRecord.remarks ? decisionRecord.remarks : 'No additional remarks provided.'}
            </p>
          </div>
        </div>
      </article>
    )
  }

  if (!readOnlyDemo && (!ready || !evaluationId)) {
    return <p role="status">{note || 'A current evaluation is required before a recommendation.'}</p>
  }

  const trimmedReason = reason.trim()
  const showDecisionError = (decisionTouched || submitAttempted) && !decision
  const showReasonError = (reasonTouched || submitAttempted) && trimmedReason.length < 10

  async function handleSubmit(event) {
    event.preventDefault()
    if (submitting) return
    setSubmitError('')
    setSubmitAttempted(true)

    if (!decision) {
      firstRadioRef.current?.focus()
      return
    }
    if (trimmedReason.length < 10) {
      reasonRef.current?.focus()
      return
    }
    if (readOnlyDemo) {
      setSubmitError('Reviewer recommendations cannot be persisted in sample demo mode.')
      return
    }

    setSubmitting(true)
    try {
      const response = await submitReviewerDecision(caseId, {
        decision,
        evaluation_id: evaluationId,
        reason: trimmedReason,
        remarks: remarks.trim(),
      })
      if (response?.reviewer_decision && onDecisionSaved) {
        onDecisionSaved(response.reviewer_decision)
      }
    } catch (err) {
      setSubmitError(err.message || 'Unable to record reviewer decision.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <article className="card space-y-4">
      <div className="border-b border-slate-100 pb-3">
        <h2 id={headingId} className="mb-0">
          Reviewer Decision &amp; Response
        </h2>
        <p className="text-xs text-slate-600 mt-0.5">
          Record your assessment after reviewing patient, policy, compliance, findings, and admissibility evidence. This records a reviewer recommendation and does not auto-adjudicate the claim.
        </p>
      </div>

      {submitError ? (
        <p
          className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-semibold text-rose-800"
          role="alert"
        >
          {submitError}
        </p>
      ) : null}

      <form
        method="POST"
        onSubmit={handleSubmit}
        aria-labelledby={headingId}
        noValidate
        className="space-y-4"
      >
        <fieldset
          className="space-y-2 border-0 p-0 m-0"
          aria-invalid={showDecisionError ? 'true' : 'false'}
          aria-describedby={showDecisionError ? decisionErrorId : undefined}
        >
          <legend className="text-sm font-semibold text-slate-800 mb-2">
            Assessment Recommendation <span aria-hidden="true" className="text-rose-600">*</span>
          </legend>
          {!mayApprove && <p>Approval requires verified coverage with no unresolved flags.</p>}
          <div className="grid gap-2.5 sm:grid-cols-3">
            {DECISION_OPTIONS.map((opt, idx) => {
              const optionId = `${headingId}-${opt.value}`
              const checked = decision === opt.value
              return (
                <div
                  key={opt.value}
                  className={`rounded-lg border p-3 transition-colors ${
                    checked
                      ? 'border-teal-700 bg-teal-50/70'
                      : 'border-slate-200 bg-white hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-start gap-2.5">
                    <input
                      ref={idx === 0 ? firstRadioRef : undefined}
                      type="radio"
                      id={optionId}
                      name="decision"
                      disabled={opt.value === 'RECOMMEND_APPROVAL' && !mayApprove}
                      value={opt.value}
                      checked={checked}
                      required
                      onChange={(e) => {
                        setDecision(e.target.value)
                        setDecisionTouched(true)
                        setSubmitError('')
                      }}
                      className="mt-1 h-4 w-4 accent-teal-700"
                    />
                    <label htmlFor={optionId} className="cursor-pointer space-y-0.5">
                      <span className="block text-sm font-semibold text-slate-900">{opt.label}</span>
                      <span className="block text-xs text-slate-600">{opt.hint}</span>
                    </label>
                  </div>
                </div>
              )
            })}
          </div>
          {showDecisionError ? (
            <p id={decisionErrorId} className="text-xs font-semibold text-rose-700 mt-1" role="alert">
              Error: Select one assessment recommendation before submitting.
            </p>
          ) : null}
        </fieldset>

        <div className="flex flex-col gap-1.5">
          <label htmlFor={reasonId} className="text-sm font-semibold text-slate-800">
            Reason for Decision <span aria-hidden="true" className="text-rose-600">*</span>
          </label>
          <span id={reasonHelpId} className="text-xs text-slate-500">
            Provide a concise clinical or policy rationale (at least 10 characters).
          </span>
          <input
            ref={reasonRef}
            id={reasonId}
            name="reason"
            type="text"
            required
            minLength={10}
            value={reason}
            onChange={(e) => {
              setReason(e.target.value)
              setSubmitError('')
            }}
            onBlur={() => setReasonTouched(true)}
            aria-invalid={showReasonError ? 'true' : 'false'}
            aria-describedby={showReasonError ? `${reasonHelpId} ${reasonErrorId}` : reasonHelpId}
            placeholder="e.g., Surgery supported by clause 3.4 and discharge summary; awaiting post-op notes."
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 focus:border-teal-700 focus:outline-2 focus:outline-teal-700/30"
          />
          {showReasonError ? (
            <p id={reasonErrorId} className="text-xs font-semibold text-rose-700" role="alert">
              Error: Enter a meaningful reason of at least 10 characters.
            </p>
          ) : null}
        </div>

        <div className="flex flex-col gap-1.5">
          <label htmlFor={remarksId} className="text-sm font-semibold text-slate-800">
            Reviewer Remarks / Comments (Optional)
          </label>
          <textarea
            id={remarksId}
            name="remarks"
            rows={3}
            value={remarks}
            onChange={(e) => setRemarks(e.target.value)}
            placeholder="Add any follow-up notes for claims operations or audit history..."
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 focus:border-teal-700 focus:outline-2 focus:outline-teal-700/30"
          />
        </div>

        <div className="flex flex-wrap items-center justify-end gap-3 pt-1">
          <button
            type="submit"
            disabled={submitting}
            className="primary-button"
          >
            {submitting ? 'Submitting Review…' : 'Submit Review'}
          </button>
        </div>
      </form>
    </article>
  )
}
