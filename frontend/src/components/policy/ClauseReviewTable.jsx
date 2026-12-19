import { Eye, FileSearch } from 'lucide-react'
import StatusBadge from '../uploader/StatusBadge'
import { formatMetadataValue } from '../../services/policyReviewService'

function formatConfidence(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return 'Not provided'
  }
  const num = Number(value)
  const pct = num <= 1 ? Math.round(num * 100) : Math.round(num)
  return `${pct}%`
}

function formatSourcePage(pageStart, pageEnd) {
  if (pageStart === null || pageStart === undefined) {
    return 'Not provided'
  }
  if (pageEnd !== null && pageEnd !== undefined && pageEnd !== pageStart) {
    return `pp. ${pageStart}–${pageEnd}`
  }
  return `p. ${pageStart}`
}

function truncateText(text, maxLength = 120) {
  const cleaned = String(text || '').replace(/\s+/g, ' ').trim()
  if (!cleaned) return 'Not provided'
  if (cleaned.length <= maxLength) return cleaned
  return `${cleaned.slice(0, maxLength - 1)}…`
}

export default function ClauseReviewTable({
  clauses = [],
  selectedClauseId = null,
  onSelectClause,
  loading = false,
  error = '',
}) {
  if (loading && clauses.length === 0) {
    return (
      <div className="space-y-2.5" role="status" aria-label="Loading clause queue">
        {[1, 2, 3, 4, 5].map((row) => (
          <div
            key={row}
            className="h-14 animate-pulse rounded-lg border border-slate-200 bg-slate-100"
          />
        ))}
      </div>
    )
  }

  if (clauses.length === 0) {
    return (
      <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-8 text-center space-y-2">
        <FileSearch className="mx-auto h-8 w-8 text-slate-400" aria-hidden="true" />
        <p className="text-sm font-semibold text-slate-700">
          {error
            ? 'Clause queue could not be loaded.'
            : 'No clauses match the current filters.'}
        </p>
        <p className="text-xs text-slate-500">
          {error
            ? 'Check the error alert above and retry.'
            : 'Try clearing filters or switching Review Status to All Statuses.'}
        </p>
      </div>
    )
  }

  return (
    <div
      className={`table-wrapper transition-opacity ${loading ? 'opacity-60' : ''}`}
      tabIndex={0}
      role="region"
      aria-busy={loading ? 'true' : 'false'}
      aria-labelledby="clause-queue-heading"
    >
      <table className="docs-table">
        <caption>Click a clause row or Inspect to view wording, evidence excerpts, and history</caption>
        <thead>
          <tr>
            <th>Clause</th>
            <th>Category</th>
            <th>Review Status</th>
            <th>Confidence</th>
            <th>Source Page</th>
            <th>Text Preview</th>
            <th>Inspect</th>
          </tr>
        </thead>
        <tbody>
          {clauses.map((clause) => {
            const isSelected = selectedClauseId === clause.clause_id
            return (
              <tr
                key={clause.clause_id}
                onClick={() => onSelectClause?.(clause)}
                aria-selected={isSelected}
                className={`cursor-pointer transition-colors ${
                  isSelected ? 'bg-slate-100/90' : 'hover:bg-slate-50'
                }`}
              >
                <td>
                  <div className="font-semibold text-slate-900">
                    {formatMetadataValue(clause.clause_number, 'Unnumbered')}
                  </div>
                  <div className="font-mono text-[11px] text-slate-500">
                    {clause.clause_id}
                  </div>
                </td>
                <td className="text-xs font-semibold text-slate-700 whitespace-nowrap">
                  {formatMetadataValue(clause.primary_category).replace(/_/g, ' ')}
                </td>
                <td>
                  <StatusBadge status={clause.review_status || 'PENDING'} />
                </td>
                <td className="text-xs font-semibold text-slate-700 whitespace-nowrap">
                  {formatConfidence(clause.classification_confidence)}
                </td>
                <td className="text-xs text-slate-700 whitespace-nowrap">
                  {formatSourcePage(clause.page_start, clause.page_end)}
                </td>
                <td className="max-w-xs text-xs text-slate-700">
                  {truncateText(clause.exact_text || clause.normalized_text)}
                </td>
                <td>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation()
                      onSelectClause?.(clause)
                    }}
                    className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-semibold cursor-pointer ${
                      isSelected
                        ? 'border-[#0c2340] bg-[#0c2340] text-white'
                        : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-100'
                    }`}
                  >
                    <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                    {isSelected ? 'Viewing' : 'Inspect'}
                  </button>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
