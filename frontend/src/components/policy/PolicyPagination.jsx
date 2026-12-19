import { ChevronLeft, ChevronRight } from 'lucide-react'

export default function PolicyPagination({
  page = 1,
  pages = 1,
  count = 0,
  pageSize = 20,
  onPageChange,
  disabled = false,
  itemLabel = 'items',
}) {
  const safePages = Math.max(1, Number(pages) || 1)
  const safePage = Math.min(Math.max(1, Number(page) || 1), safePages)
  const startItem = count === 0 ? 0 : (safePage - 1) * pageSize + 1
  const endItem = Math.min(count, safePage * pageSize)

  return (
    <nav
      className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4 text-sm text-slate-600"
      aria-label="Pagination"
    >
      <p className="text-xs sm:text-sm text-slate-600">
        {count === 0
          ? `Showing 0 ${itemLabel}`
          : `Showing ${startItem}–${endItem} of ${count} ${itemLabel}`}
      </p>

      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => onPageChange(safePage - 1)}
          disabled={disabled || safePage <= 1}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
        >
          <ChevronLeft className="h-4 w-4" aria-hidden="true" />
          Previous
        </button>

        <span className="px-2 text-xs font-semibold text-slate-700">
          Page {safePage} of {safePages}
        </span>

        <button
          type="button"
          onClick={() => onPageChange(safePage + 1)}
          disabled={disabled || safePage >= safePages}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
        >
          Next
          <ChevronRight className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
    </nav>
  )
}
