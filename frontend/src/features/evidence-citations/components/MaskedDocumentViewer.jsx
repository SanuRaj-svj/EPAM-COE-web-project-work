import { useState } from 'react'
import {
  ChevronLeft,
  ChevronRight,
  Eye,
  EyeOff,
  RotateCcw,
  ShieldCheck,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import CitationHighlight from './CitationHighlight'
import { EvidenceErrorState, EvidenceWarningBanner } from './EvidenceStates'

const MIN_ZOOM = 0.5
const MAX_ZOOM = 2.5
const ZOOM_STEP = 0.25

export default function MaskedDocumentViewer({
  documentItem,
  caseNumber,
  initialPageNumber = 1,
  activeCitation = null,
  citationError = null,
}) {
  const pages = Array.isArray(documentItem?.pages) ? documentItem.pages : []
  const totalPages = pages.length || documentItem?.page_count || 1
  const isMultiPage = documentItem?.document_type === 'PDF' || totalPages > 1

  const [currentPage, setCurrentPage] = useState(initialPageNumber)
  const [zoom, setZoom] = useState(1)
  const [showHighlight, setShowHighlight] = useState(Boolean(activeCitation))
  const [imageError, setImageError] = useState(false)
  const [naturalSize, setNaturalSize] = useState(null)

  if (!documentItem) {
    return (
      <div className="p-6 max-w-3xl mx-auto w-full">
        <EvidenceErrorState
          title="Document not found"
          message="The requested masked document could not be found for this case."
        />
      </div>
    )
  }

  if (!documentItem.masked_available) {
    return (
      <div className="p-6 max-w-3xl mx-auto w-full">
        <EvidenceErrorState
          title="Masked document unavailable"
          message={`A masked version of ${documentItem.file_name} is not available for viewing.`}
        />
      </div>
    )
  }

  const pageEntry = pages.find((p) => p.page_number === currentPage) || null
  const invalidPage = !pageEntry

  const isCitedPage =
    activeCitation && Number(activeCitation.page_number) === Number(currentPage)
  const regionsToRender = isCitedPage ? activeCitation.regions || [] : []

  const warnings = []
  if (pageEntry && (!pageEntry.width_px || !pageEntry.height_px)) {
    if (naturalSize) {
      warnings.push(
        `Page dimensions were absent in metadata; using loaded image dimensions (${naturalSize.width}×${naturalSize.height}px).`,
      )
    } else {
      warnings.push('Page dimensions (width_px/height_px) are missing from document metadata.')
    }
  }
  if (citationError) {
    warnings.push(citationError)
  }
  if (isCitedPage && activeCitation.highlight_error) {
    warnings.push(activeCitation.highlight_error)
  }

  function goToPage(nextPage) {
    if (nextPage < 1 || nextPage > totalPages) return
    setImageError(false)
    setNaturalSize(null)
    setCurrentPage(nextPage)
  }

  const baseWidthPx = 820
  const scaledWidth = Math.round(baseWidthPx * zoom)

  return (
    <div className="ec-viewer-shell">
      <header className="ec-viewer-toolbar">
        <div className="flex flex-wrap items-center gap-2.5 min-w-0">
          <h1 className="text-base font-bold text-slate-900 truncate">{documentItem.file_name}</h1>
          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
            Masked document
          </span>
          {caseNumber ? (
            <span className="text-xs font-medium text-slate-500">Case: {caseNumber}</span>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {isMultiPage ? (
            <div className="flex items-center gap-1.5 mr-2">
              <button
                type="button"
                onClick={() => goToPage(currentPage - 1)}
                disabled={currentPage <= 1}
                className="secondary-button inline-flex items-center gap-1 text-xs disabled:opacity-40 disabled:cursor-not-allowed"
                aria-label="Previous page"
              >
                <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                Prev
              </button>
              <span className="text-xs font-semibold text-slate-700 px-1.5">
                Page {currentPage} of {totalPages}
              </span>
              <button
                type="button"
                onClick={() => goToPage(currentPage + 1)}
                disabled={currentPage >= totalPages}
                className="secondary-button inline-flex items-center gap-1 text-xs disabled:opacity-40 disabled:cursor-not-allowed"
                aria-label="Next page"
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          ) : null}

          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => setZoom((z) => Math.max(MIN_ZOOM, +(z - ZOOM_STEP).toFixed(2)))}
              disabled={zoom <= MIN_ZOOM}
              className="secondary-button p-1.5 disabled:opacity-40"
              aria-label="Zoom out"
            >
              <ZoomOut className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
            <span className="text-xs font-mono text-slate-700 min-w-[3.2rem] text-center">
              {Math.round(zoom * 100)}%
            </span>
            <button
              type="button"
              onClick={() => setZoom((z) => Math.min(MAX_ZOOM, +(z + ZOOM_STEP).toFixed(2)))}
              disabled={zoom >= MAX_ZOOM}
              className="secondary-button p-1.5 disabled:opacity-40"
              aria-label="Zoom in"
            >
              <ZoomIn className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              onClick={() => setZoom(1)}
              className="secondary-button inline-flex items-center gap-1 text-xs"
              aria-label="Reset zoom"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              Reset
            </button>
          </div>

          {activeCitation ? (
            <button
              type="button"
              onClick={() => setShowHighlight((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold ${
                showHighlight
                  ? 'border-amber-300 bg-amber-50 text-amber-900'
                  : 'border-slate-300 bg-white text-slate-700'
              }`}
              aria-pressed={showHighlight}
            >
              {showHighlight ? (
                <Eye className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <EyeOff className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              {showHighlight ? 'Highlight On' : 'Highlight Off'}
            </button>
          ) : null}
        </div>
      </header>

      {isMultiPage && pages.length > 0 ? (
        <nav
          className="flex flex-wrap items-center justify-center gap-1.5 bg-white border-b border-slate-200 px-4 py-2"
          aria-label="Page selector"
        >
          {pages.map((p) => {
            const active = p.page_number === currentPage
            const hasCitation =
              activeCitation && Number(activeCitation.page_number) === Number(p.page_number)
            return (
              <button
                key={p.page_number}
                type="button"
                onClick={() => goToPage(p.page_number)}
                className={`rounded-full px-2.5 py-0.5 text-xs font-semibold border transition-colors ${
                  active
                    ? 'border-teal-700 bg-teal-700 text-white'
                    : hasCitation
                      ? 'border-amber-300 bg-amber-50 text-amber-900 hover:bg-amber-100'
                      : 'border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100'
                }`}
                aria-current={active ? 'page' : undefined}
              >
                {p.page_number}
              </button>
            )
          })}
        </nav>
      ) : null}

      <div className="ec-viewer-canvas">
        {warnings.length > 0 ? (
          <div className="w-full max-w-3xl">
            <EvidenceWarningBanner warnings={warnings} />
          </div>
        ) : null}

        {isCitedPage && activeCitation.quote ? (
          <div className="w-full max-w-3xl rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2 text-xs text-amber-950">
            <strong>Cited quote ({activeCitation.citation_id}):</strong> “{activeCitation.quote}”
          </div>
        ) : null}

        {invalidPage ? (
          <div className="w-full max-w-3xl">
            <EvidenceErrorState
              title="Invalid page number"
              message={`Page ${currentPage} does not exist in ${documentItem.file_name}.`}
            />
          </div>
        ) : !pageEntry.image_url ? (
          <div className="w-full max-w-3xl">
            <EvidenceErrorState
              title="Masked page URL unavailable"
              message={`No masked page image URL was provided for page ${currentPage}.`}
            />
          </div>
        ) : imageError ? (
          <div className="w-full max-w-3xl">
            <EvidenceErrorState
              title="Failed to load masked page image"
              message="The masked page image could not be loaded. If this is a signed URL, it may have expired or access may be unauthorized."
            />
          </div>
        ) : (
          <div
            className="ec-page-stage"
            style={{
              width: `${scaledWidth}px`,
              maxWidth: 'none',
            }}
          >
            <img
              src={pageEntry.image_url}
              alt={`${documentItem.file_name} masked page ${currentPage}`}
              className="ec-page-image"
              onLoad={(e) => {
                setImageError(false)
                if (e.currentTarget?.naturalWidth && e.currentTarget?.naturalHeight) {
                  setNaturalSize({
                    width: e.currentTarget.naturalWidth,
                    height: e.currentTarget.naturalHeight,
                  })
                }
              }}
              onError={() => setImageError(true)}
            />
            <CitationHighlight regions={regionsToRender} visible={showHighlight} />
          </div>
        )}
      </div>
    </div>
  )
}
