import { AlertCircle, ExternalLink, FileText, Quote } from 'lucide-react'
import { EvidenceEmptyState } from './EvidenceStates'

export default function EvidenceCitations({ fact, onPreview }) {
  if (!fact) {
    return (
      <div className="ec-panel">
        <div className="ec-panel-header">
          <h3 className="text-sm font-bold text-slate-900">Evidence Citations</h3>
        </div>
        <div className="p-4">
          <EvidenceEmptyState
            title="Select a clinical fact"
            description="Choose a clinical fact on the left to inspect its supporting citations and masked source references."
          />
        </div>
      </div>
    )
  }

  const citations = Array.isArray(fact.citations) ? fact.citations : []

  return (
    <div className="ec-panel">
      <div className="ec-panel-header">
        <div className="min-w-0">
          <h3 className="text-sm font-bold text-slate-900 truncate">
            Evidence Citations · {fact.name}
          </h3>
          {fact.source_text ? (
            <p className="text-xs text-slate-600 mt-0.5 line-clamp-2">{fact.source_text}</p>
          ) : null}
        </div>
        <span className="text-xs font-medium text-slate-600 shrink-0">
          {citations.length} {citations.length === 1 ? 'citation' : 'citations'}
        </span>
      </div>

      {citations.length === 0 ? (
        <div className="p-4">
          <EvidenceEmptyState
            title="No citations linked"
            description="This clinical fact does not currently have any linked document citations."
          />
        </div>
      ) : (
        <div className="ec-citation-list">
          {citations.map((citation) => {
            const pageLabel = citation.page_number ? `Page ${citation.page_number}` : 'Page unknown'
            const titleLabel = `${citation.file_name} · ${pageLabel}`
            const evidenceIds = (citation.regions || [])
              .map((r) => r.evidence_id)
              .filter(Boolean)

            return (
              <div
                key={citation.citation_id}
                className={`ec-citation-card ${!citation.navigable ? 'ec-citation-card--disabled' : ''}`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  {citation.navigable && citation.viewer_route ? (
                    <a
                      href={citation.viewer_route}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="ec-citation-link"
                      aria-label={`Open ${titleLabel} in new tab`}
                    >
                      <FileText className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span>{titleLabel}</span>
                      <ExternalLink className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    </a>
                  ) : (
                    <span
                      className="inline-flex items-center gap-1.5 text-sm font-semibold text-slate-500 cursor-not-allowed"
                      aria-disabled="true"
                    >
                      <FileText className="h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
                      <span>{titleLabel}</span>
                    </span>
                  )}

                  <span className="text-[11px] font-mono text-slate-500">
                    {citation.citation_id}
                  </span>
                </div>

                {citation.navigable && onPreview && (
                  <button type="button" className="ec-citation-link" onClick={() => onPreview(citation.citation_id)}>
                    Show page here
                  </button>
                )}
                {citation.verified !== true && <p role="status">Source verification required</p>}
                {[...citation.issues, ...citation.warnings].map((note, i) => <p key={i}>{note}</p>)}
                {citation.quote ? (
                  <blockquote className="ec-quote-box">
                    <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-amber-900 mr-1.5">
                      <Quote className="h-3 w-3" aria-hidden="true" />
                      Quote:
                    </span>
                    <span>“{citation.quote}”</span>
                  </blockquote>
                ) : (
                  <p className="text-xs text-slate-500 italic">No verbatim quote provided.</p>
                )}

                {evidenceIds.length > 0 ? (
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                    <span className="font-semibold text-slate-600">Source ref:</span>
                    {evidenceIds.map((eid) => (
                      <code
                        key={eid}
                        className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-700"
                      >
                        {eid}
                      </code>
                    ))}
                  </div>
                ) : null}

                {!citation.navigable && citation.disabled_reason ? (
                  <p className="inline-flex items-center gap-1.5 text-xs font-medium text-rose-700">
                    <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    <span>{citation.disabled_reason}</span>
                  </p>
                ) : null}

                {citation.navigable && citation.highlight_error ? (
                  <p className="inline-flex items-center gap-1.5 text-xs text-amber-800">
                    <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    <span>{citation.highlight_error}</span>
                  </p>
                ) : null}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
