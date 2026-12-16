import StatusBadge from '../uploader/StatusBadge'

function buildClauseRows(policy, team2Matching) {
  const rowsByKey = new Map()

  const clauses = Array.isArray(policy?.clauses) ? policy.clauses : []
  clauses.forEach((c) => {
    const key = String(c.clause_id || c.clause_number)
    rowsByKey.set(key, {
      key,
      clauseLabel: c.clause_number ? `Clause ${c.clause_number}` : c.clause_id,
      clauseId: c.clause_id,
      category: c.primary_category || 'OTHER',
      status: c.review_status || 'APPROVED',
      explanation: c.exact_text || c.normalized_text || '',
      evidenceItems: [],
      pageRef: c.page_start ? `p.${c.page_start}` : null,
    })
  })

  const facts = Array.isArray(team2Matching?.clinical_facts) ? team2Matching.clinical_facts : []
  facts.forEach((fact) => {
    const pm = fact.policy_match || {}
    ;(pm.clauses || []).forEach((mc) => {
      const key = String(mc.clause_id || mc.clause_number)
      const existing = rowsByKey.get(key) || {
        key,
        clauseLabel: mc.clause_number ? `Clause ${mc.clause_number}` : mc.clause_id,
        clauseId: mc.clause_id,
        category: mc.category || 'OTHER',
        status: pm.status || 'NEEDS_REVIEW',
        explanation: (pm.reasons || [])[0] || mc.text || '',
        evidenceItems: [],
        pageRef: mc.page_start ? `p.${mc.page_start}` : null,
      }
      // Escalate status to reflect actual Team 2 evaluation outcome for this clause
      const priority = { CONFLICT: 3, NEEDS_REVIEW: 2, SUPPORTED: 1 }
      if ((priority[pm.status] || 0) >= (priority[existing.status] || 0)) {
        existing.status = pm.status
      }
      if ((pm.reasons || []).length > 0) {
        existing.explanation = pm.reasons.join(' ')
      }
      const matchedWords = (mc.matched_on || []).length > 0 ? ` (matched: ${mc.matched_on.join(', ')})` : ''
      existing.evidenceItems.push(`${fact.name}${matchedWords}`)
      rowsByKey.set(key, existing)
    })
  })

  const missing = Array.isArray(team2Matching?.policy_verification?.missing_evidence)
    ? team2Matching.policy_verification.missing_evidence
    : []
  missing
    .filter((m) => m.clause)
    .forEach((m) => {
      const c = m.clause
      const key = String(c.clause_id || c.clause_number)
      const existing = rowsByKey.get(key) || {
        key,
        clauseLabel: c.clause_number ? `Clause ${c.clause_number}` : c.clause_id,
        clauseId: c.clause_id,
        category: c.category || 'DOCUMENT_REQUIREMENT',
        status: 'EVIDENCE_INCOMPLETE',
        explanation: m.why || c.text || '',
        evidenceItems: [],
        pageRef: c.page_start ? `p.${c.page_start}` : null,
      }
      existing.status = existing.status === 'CONFLICT' ? 'CONFLICT' : 'EVIDENCE_INCOMPLETE'
      existing.explanation = m.why || existing.explanation
      existing.evidenceItems.push(`Missing: ${m.item}`)
      rowsByKey.set(key, existing)
    })

  return Array.from(rowsByKey.values())
}

export default function PolicyComplianceSection({ policy, team2Matching, caseStatus, evaluationNote }) {
  const pv = team2Matching?.policy_verification
  const isWaitingForPipeline = !team2Matching && (caseStatus === 'PROCESSING' || caseStatus === 'PROCESSING_FAILED')
  const rows = isWaitingForPipeline ? [] : buildClauseRows(policy, team2Matching)

  return (
    <article className="card space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 id="policy-compliance-heading" className="mb-0">
            Policy Compliance (Team 1 &amp; Team 2)
          </h2>
          <p className="text-xs text-slate-600 mt-0.5">
            {policy?.insurer ? `${policy.insurer} · ${policy.product || 'Policy'}` : 'Approved policy clauses'}
            {pv ? ` · ${pv.approved_clauses_used ?? 0} approved clause(s) evaluated` : ''}
          </p>
        </div>
        {pv?.overall_status ? (
          <StatusBadge status={pv.overall_status} />
        ) : isWaitingForPipeline ? (
          <StatusBadge status={caseStatus} />
        ) : null}
      </div>

      {pv?.note ? (
        <p className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
          {pv.note}
        </p>
      ) : null}

      {isWaitingForPipeline ? (
        <p className="text-sm text-slate-600">
          {evaluationNote || 'Policy compliance results will appear once document processing and clinical extraction finish.'}
        </p>
      ) : rows.length === 0 ? (
        <p className="text-sm text-slate-600">
          No approved policy clauses are available for this policy yet (pending policy clauses: {policy?.pending_clauses_count ?? 0}).
        </p>
      ) : (
        <div
          className="table-wrapper"
          tabIndex={0}
          role="region"
          aria-labelledby="policy-compliance-heading"
        >
          <table className="docs-table">
            <caption>Policy clauses and compliance status</caption>
            <thead>
              <tr>
                <th scope="col">Clause</th>
                <th scope="col">Category</th>
                <th scope="col">Status</th>
                <th scope="col">Explanation</th>
                <th scope="col">Matched / Missing Evidence</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.key}>
                  <th scope="row" className="whitespace-nowrap">
                    {row.clauseLabel}
                    {row.pageRef ? (
                      <span className="ml-1.5 text-xs font-normal text-slate-500">({row.pageRef})</span>
                    ) : null}
                  </th>
                  <td className="whitespace-nowrap text-xs font-semibold text-slate-700">
                    {String(row.category).replace(/_/g, ' ')}
                  </td>
                  <td>
                    <StatusBadge status={row.status} />
                  </td>
                  <td className="text-sm text-slate-700">{row.explanation || '—'}</td>
                  <td className="text-xs text-slate-700">
                    {row.evidenceItems.length > 0 ? row.evidenceItems.join('; ') : 'No finding matched'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </article>
  )
}
