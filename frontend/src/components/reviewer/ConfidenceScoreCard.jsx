import StatusBadge from '../uploader/StatusBadge'

function ComponentRow({ label, component }) {
  const score = component?.score
  const max = component?.maximum
  const isAvailable = score !== null && score !== undefined

  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5 flex items-center justify-between gap-3">
      <div>
        <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">{label}</p>
        {component?.eligible_findings !== undefined ? (
          <p className="text-xs text-slate-500 mt-0.5">
            Eligible findings evaluated: {component.eligible_findings}
          </p>
        ) : null}
      </div>
      <p className="text-base font-bold text-slate-900 tabular-nums">
        {isAvailable ? `${score} / ${max}` : `Unavailable (/ ${max ?? '—'})`}
      </p>
    </div>
  )
}

export default function ConfidenceScoreCard({ confidence, evaluationNote, caseStatus }) {
  if (confidence?.admissibility_confidence_score == null) {
    const badgeStatus =
      caseStatus === 'PROCESSING_FAILED' || caseStatus === 'PROCESSING'
        ? caseStatus
        : 'PENDING'
    const badgeLabel =
      caseStatus === 'PROCESSING_FAILED' || caseStatus === 'PROCESSING'
        ? undefined
        : 'Not Scored'

    return (
      <article className="card space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="mb-0">Admissibility Confidence (Team 4)</h2>
          <StatusBadge status={badgeStatus} label={badgeLabel} />
        </div>
        <p className="text-sm text-slate-600">
          {evaluationNote || 'Admissibility confidence score is not available until document processing and Team 2 policy matching finish.'}
        </p>
      </article>
    )
  }

  const components = confidence.component_scores || {}
  const justification = confidence.justification || {}
  const flags = Array.isArray(confidence.flags) ? confidence.flags : []
  const score = confidence.admissibility_confidence_score

  const scoreTone =
    score >= 75 && flags.length === 0
      ? 'text-emerald-700 bg-emerald-50 border-emerald-200'
      : score >= 45
        ? 'text-amber-800 bg-amber-50 border-amber-200'
        : 'text-rose-800 bg-rose-50 border-rose-200'

  return (
    <article className="card space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="mb-0">Admissibility Confidence (Team 4)</h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Calculation method: {String(confidence.calculation_method || 'ALL_COMPONENTS_INCLUDED').replace(/_/g, ' ')} · Decision-support indicator only
          </p>
        </div>
        <div className={`rounded-xl border px-4 py-2 text-right ${scoreTone}`}>
          <p className="text-xs font-semibold uppercase tracking-wide">Overall Score</p>
          <p className="text-2xl font-bold tabular-nums">
            {score ?? '—'} <span className="text-sm font-semibold">/ 100</span>
          </p>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        <ComponentRow label="Policy Compliance" component={components.policy_compliance} />
        <ComponentRow label="Evidence Availability" component={components.evidence_availability} />
        <ComponentRow label="Clinical Finding Matches" component={components.clinical_finding_matches} />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3 text-xs text-slate-600">
        <div className="flex flex-wrap gap-4">
          <span>
            Policy pts: <strong>{justification.policy_compliance_points ?? '—'}</strong>
          </span>
          <span>
            Evidence pts: <strong>{justification.evidence_availability_points ?? '—'}</strong>
          </span>
          <span>
            Evidence strength pts: <strong>{justification.clinical_evidence_strength_points ?? 'Unavailable'}</strong>
          </span>
          <span>
            Clause match pts: <strong>{justification.clinical_clause_match_points ?? 'Unavailable'}</strong>
          </span>
        </div>

        {flags.length > 0 ? (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-semibold text-slate-700">Flags:</span>
            {flags.map((flag) => (
              <span
                key={flag}
                className="rounded-md border border-amber-200 bg-amber-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-amber-900"
              >
                {flag}
              </span>
            ))}
          </div>
        ) : (
          <span className="text-slate-500">No review flags</span>
        )}
      </div>
    </article>
  )
}
