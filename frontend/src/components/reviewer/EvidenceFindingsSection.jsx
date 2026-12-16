import StatusBadge from '../uploader/StatusBadge'

export default function EvidenceFindingsSection({ team2Matching, caseStatus, evaluationNote }) {
  const isWaitingForPipeline = !team2Matching && (caseStatus === 'PROCESSING' || caseStatus === 'PROCESSING_FAILED')
  const facts = isWaitingForPipeline
    ? []
    : Array.isArray(team2Matching?.clinical_facts)
      ? team2Matching.clinical_facts
      : []
  const missingEvidence = !isWaitingForPipeline && Array.isArray(team2Matching?.policy_verification?.missing_evidence)
    ? team2Matching.policy_verification.missing_evidence
    : []

  return (
    <article className="card space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 id="evidence-findings-heading" className="mb-0">
            Evidence &amp; Clinical Findings (Team 2)
          </h2>
          <p className="text-xs text-slate-600 mt-0.5">
            Extracted findings matched against approved policy clauses with supporting evidence strength.
          </p>
        </div>
        {isWaitingForPipeline ? (
          <StatusBadge status={caseStatus} />
        ) : (
          <span className="meta-pill">{facts.length} finding(s)</span>
        )}
      </div>

      {facts.length === 0 ? (
        <p className="text-sm text-slate-600">
          {isWaitingForPipeline
            ? evaluationNote || 'Clinical findings extraction and matching are pending until document processing finishes.'
            : 'No extracted clinical findings are available for this case yet.'}
        </p>
      ) : (
        <div
          className="table-wrapper"
          tabIndex={0}
          role="region"
          aria-labelledby="evidence-findings-heading"
        >
          <table className="docs-table">
            <caption>Clinical findings, match status, and evidence strength</caption>
            <thead>
              <tr>
                <th scope="col">Clinical Finding</th>
                <th scope="col">Category</th>
                <th scope="col">Match Status</th>
                <th scope="col">Evidence Strength</th>
                <th scope="col">Related Policy Clause &amp; Reason</th>
              </tr>
            </thead>
            <tbody>
              {facts.map((fact) => {
                const pm = fact.policy_match || {}
                const clauses = Array.isArray(pm.clauses) ? pm.clauses : []
                const clauseText = clauses.length > 0
                  ? clauses
                      .map((c) => `Clause ${c.clause_number || c.clause_id} (${c.match || 'match'})`)
                      .join(', ')
                  : 'None'
                const reasonText = (pm.reasons || [])[0] || ''

                return (
                  <tr key={fact.fact_id || fact.name}>
                    <th scope="row">
                      <span className="font-semibold text-slate-900">{fact.name}</span>
                      {fact.event_date ? (
                        <span className="block text-xs font-normal text-slate-500">
                          Date: {fact.event_date}
                        </span>
                      ) : null}
                    </th>
                    <td className="whitespace-nowrap text-xs font-semibold text-slate-700">
                      {String(fact.category || 'FINDING').replace(/_/g, ' ')}
                    </td>
                    <td>
                      <StatusBadge status={pm.status || 'UNKNOWN'} />
                    </td>
                    <td>
                      <StatusBadge status={pm.evidence_strength || 'UNKNOWN'} />
                    </td>
                    <td className="text-xs text-slate-700">
                      <p className="font-semibold text-slate-900">{clauseText}</p>
                      {reasonText ? <p className="text-slate-600 mt-0.5">{reasonText}</p> : null}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      {missingEvidence.length > 0 ? (
        <div className="border-t border-slate-100 pt-3 space-y-2">
          <h3 className="text-sm font-bold text-slate-900">Missing Evidence Reported</h3>
          <ul className="space-y-1.5 text-xs text-slate-700">
            {missingEvidence.map((item, idx) => (
              <li
                key={`${item.item}-${idx}`}
                className="rounded-lg border border-amber-200 bg-amber-50/70 px-3 py-2 flex flex-wrap items-center justify-between gap-2"
              >
                <span>
                  <strong className="text-slate-900">{item.item}</strong> — {item.why}
                </span>
                <span className="font-mono text-[11px] font-semibold text-amber-900">
                  {item.source}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </article>
  )
}
