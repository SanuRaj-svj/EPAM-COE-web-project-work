import { RotateCcw, Search } from 'lucide-react'
import {
  ALL_REVIEW_STATUSES_PARAM,
  POLICY_CLAUSE_CATEGORIES,
  POLICY_REVIEW_STATUSES,
} from '../../services/policyReviewService'

export default function ClauseFilterBar({
  search = '',
  clauseNumber = '',
  primaryCategory = '',
  reviewStatus = '',
  onSearchChange,
  onClauseNumberChange,
  onPrimaryCategoryChange,
  onReviewStatusChange,
  onClearFilters,
}) {
  const hasActiveFilters = Boolean(
    search || clauseNumber || primaryCategory || reviewStatus,
  )

  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4 space-y-3">
      <div className="grid grid-cols-1 gap-3 md:grid-cols-12">
        <div className="md:col-span-5">
          <label
            htmlFor="clause-search-input"
            className="block text-xs font-semibold text-slate-700 mb-1"
          >
            Search Clause Text or ID
          </label>
          <div className="relative">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
              aria-hidden="true"
            />
            <input
              id="clause-search-input"
              type="search"
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search wording, clause number, or CLAUSE-ID…"
              className="w-full rounded-lg border border-slate-300 bg-white py-2 pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#0c2340] focus:outline-none"
            />
          </div>
        </div>

        <div className="md:col-span-2">
          <label
            htmlFor="clause-number-input"
            className="block text-xs font-semibold text-slate-700 mb-1"
          >
            Clause Number
          </label>
          <input
            id="clause-number-input"
            type="text"
            value={clauseNumber}
            onChange={(e) => onClauseNumberChange(e.target.value)}
            placeholder="e.g. 4.1"
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#0c2340] focus:outline-none"
          />
        </div>

        <div className="md:col-span-3">
          <label
            htmlFor="clause-category-select"
            className="block text-xs font-semibold text-slate-700 mb-1"
          >
            Primary Category
          </label>
          <select
            id="clause-category-select"
            value={primaryCategory}
            onChange={(e) => onPrimaryCategoryChange(e.target.value)}
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#0c2340] focus:outline-none"
          >
            <option value="">All Categories</option>
            {POLICY_CLAUSE_CATEGORIES.map((category) => (
              <option key={category} value={category}>
                {category.replace(/_/g, ' ')}
              </option>
            ))}
          </select>
        </div>

        <div className="md:col-span-2">
          <label
            htmlFor="clause-status-select"
            className="block text-xs font-semibold text-slate-700 mb-1"
          >
            Review Status
          </label>
          <select
            id="clause-status-select"
            value={reviewStatus}
            onChange={(e) => onReviewStatusChange(e.target.value)}
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#0c2340] focus:outline-none"
          >
            <option value="">Pending &amp; Needs Review</option>
            <option value={ALL_REVIEW_STATUSES_PARAM}>All Statuses</option>
            {POLICY_REVIEW_STATUSES.map((status) => (
              <option key={status} value={status}>
                {status.replace(/_/g, ' ')}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="flex items-center justify-between gap-2">
        <p className="text-xs text-slate-500">
          Server-side filtering &amp; pagination active. Default queue shows Pending and Needs Review clauses.
        </p>
        <button
          type="button"
          onClick={onClearFilters}
          disabled={!hasActiveFilters}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
        >
          <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
          Clear Filters
        </button>
      </div>
    </div>
  )
}
