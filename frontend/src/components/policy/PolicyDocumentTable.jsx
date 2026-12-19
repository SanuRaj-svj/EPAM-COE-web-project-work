import { Link } from 'react-router-dom'
import { ArrowRight, FileText } from 'lucide-react'
import StatusBadge from '../uploader/StatusBadge'
import { formatMetadataValue } from '../../services/policyReviewService'

function formatEffectiveWindow(fromDate, toDate) {
  const from = formatMetadataValue(fromDate, '')
  const to = formatMetadataValue(toDate, '')
  if (!from && !to) return 'Not provided'
  if (from && to) return `${from} to ${to}`
  if (from) return `From ${from}`
  return `Until ${to}`
}

function ClauseCountPills({ counts }) {
  const safe = counts || {}
  return (
    <div className="flex flex-wrap gap-1.5" aria-label="Clause review counts">
      <span className="inline-flex items-center rounded border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
        Needs Review: {safe.NEEDS_REVIEW ?? 0}
      </span>
      <span className="inline-flex items-center rounded border border-slate-200 bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
        Pending: {safe.PENDING ?? 0}
      </span>
      <span className="inline-flex items-center rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
        Approved: {safe.APPROVED ?? 0}
      </span>
      <span className="inline-flex items-center rounded border border-rose-200 bg-rose-50 px-2 py-0.5 text-[11px] font-semibold text-rose-800">
        Rejected: {safe.REJECTED ?? 0}
      </span>
    </div>
  )
}

export default function PolicyDocumentTable({
  documents = [],
  loading = false,
  error = '',
}) {
  if (loading) {
    return (
      <div className="space-y-3" role="status" aria-label="Loading policy documents">
        {[1, 2, 3].map((row) => (
          <div
            key={row}
            className="h-16 animate-pulse rounded-lg border border-slate-200 bg-slate-100"
          />
        ))}
      </div>
    )
  }

  if (documents.length === 0) {
    return (
      <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-8 text-center space-y-2">
        <FileText className="mx-auto h-8 w-8 text-slate-400" aria-hidden="true" />
        <p className="text-sm font-semibold text-slate-700">
          {error
            ? 'Policy documents could not be loaded.'
            : 'No registered policy documents found.'}
        </p>
        <p className="text-xs text-slate-500">
          {error
            ? 'Verify your session and backend connectivity, then click Refresh.'
            : 'Registered policy PDFs and their extracted clause queues will appear here.'}
        </p>
      </div>
    )
  }

  return (
    <div
      className="table-wrapper"
      tabIndex={0}
      role="region"
      aria-labelledby="policy-documents-heading"
    >
      <table className="docs-table">
        <caption>Select Review Clauses to inspect and adjudicate extracted policy clauses</caption>
        <thead>
          <tr>
            <th>Insurer &amp; Product</th>
            <th>Filename</th>
            <th>Version &amp; Effective Dates</th>
            <th>Extraction Status</th>
            <th>Pages</th>
            <th>Clause Counts</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
          {documents.map((doc) => {
            const docId = doc.document_id
            return (
              <tr key={docId}>
                <td>
                  <div className="font-semibold text-slate-900">
                    {formatMetadataValue(doc.insurer_name)}
                  </div>
                  <div className="text-xs text-slate-600">
                    {formatMetadataValue(doc.product_name)}
                  </div>
                </td>
                <td>
                  <span className="font-mono text-xs text-slate-800 break-all">
                    {formatMetadataValue(doc.original_filename)}
                  </span>
                </td>
                <td>
                  <div className="text-xs font-semibold text-slate-800">
                    Version: {formatMetadataValue(doc.policy_version)}
                  </div>
                  <div className="text-xs text-slate-600">
                    {formatEffectiveWindow(doc.effective_from, doc.effective_to)}
                  </div>
                </td>
                <td>
                  <StatusBadge status={doc.status || 'UNKNOWN'} />
                </td>
                <td className="text-xs font-semibold text-slate-700 whitespace-nowrap">
                  {doc.page_count !== null && doc.page_count !== undefined
                    ? `${doc.page_count} pp.`
                    : 'Not provided'}
                </td>
                <td>
                  <ClauseCountPills counts={doc.clause_counts} />
                </td>
                <td>
                  <Link
                    to={`/reviewer/policies/${encodeURIComponent(String(docId))}`}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#0c2340] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#08182c] no-underline whitespace-nowrap"
                  >
                    Review Clauses
                    <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </Link>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
