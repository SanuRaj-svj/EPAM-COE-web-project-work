import { Calendar, ChevronRight } from 'lucide-react'
import { EvidenceEmptyState } from './EvidenceStates'

export default function ClinicalFacts({ facts, selectedFactId, onSelectFact }) {
  return (
    <div className="ec-panel">
      <div className="ec-panel-header">
        <h3 className="text-sm font-bold text-slate-900">Clinical Facts</h3>
        <span className="text-xs font-medium text-slate-600">{facts.length} fact(s)</span>
      </div>

      {facts.length === 0 ? (
        <div className="p-4">
          <EvidenceEmptyState
            title="No clinical facts available"
            description="No extracted clinical facts were returned for this case."
          />
        </div>
      ) : (
        <div className="ec-fact-list" role="listbox" aria-label="Clinical facts">
          {facts.map((fact) => {
            const isSelected = fact.fact_id === selectedFactId
            const citCount = Array.isArray(fact.citations) ? fact.citations.length : 0

            return (
              <button
                key={fact.fact_id}
                type="button"
                role="option"
                aria-selected={isSelected}
                onClick={() => onSelectFact(fact.fact_id)}
                className={`ec-fact-item ${isSelected ? 'ec-fact-item--selected' : ''}`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="inline-block rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-600">
                        {fact.category}
                      </span>
                      {fact.is_illustrative ? (
                        <span className="inline-block rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                          Illustrative Demo
                        </span>
                      ) : null}
                    </div>
                    <p className="text-sm font-semibold text-slate-900 break-words">{fact.name}</p>
                    <div className="flex flex-wrap items-center gap-3 text-xs text-slate-500">
                      <span className="inline-flex items-center gap-1">
                        <Calendar className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        {fact.event_date ? fact.event_date : 'Date not specified'}
                      </span>
                      <span>
                        {citCount} {citCount === 1 ? 'citation' : 'citations'}
                      </span>
                    </div>
                  </div>
                  <ChevronRight
                    className={`h-4 w-4 shrink-0 mt-1 ${isSelected ? 'text-teal-700' : 'text-slate-400'}`}
                    aria-hidden="true"
                  />
                </div>
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}
