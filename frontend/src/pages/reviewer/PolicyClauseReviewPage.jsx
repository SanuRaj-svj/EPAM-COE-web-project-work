import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, RefreshCw } from 'lucide-react'
import ClauseDetailPanel from '../../components/policy/ClauseDetailPanel'
import ClauseFilterBar from '../../components/policy/ClauseFilterBar'
import ClauseReviewTable from '../../components/policy/ClauseReviewTable'
import PolicyPagination from '../../components/policy/PolicyPagination'
import StatusBadge from '../../components/uploader/StatusBadge'
import { useAuth } from '../../context/authContextObject'
import {
  fetchClauseReviewHistory,
  fetchPolicyClauses,
  fetchPolicyDocumentDetail,
  formatMetadataValue,
  submitClauseDecision,
} from '../../services/policyReviewService'

const DEFAULT_PAGE_SIZE = 20
export const SEARCH_DEBOUNCE_MS = 450

function formatEffectiveWindow(fromDate, toDate) {
  const from = formatMetadataValue(fromDate, '')
  const to = formatMetadataValue(toDate, '')
  if (!from && !to) return 'Not provided'
  if (from && to) return `${from} to ${to}`
  if (from) return `From ${from}`
  return `Until ${to}`
}

// eslint-disable-next-line react-refresh/only-export-components
export async function runGuardedClauseHistory({
  documentId,
  candidateId,
  seqRef,
  mountedRef,
  isActive = () => true,
  fetcher = fetchClauseReviewHistory,
  setHistory,
  setHistoryError,
  setHistoryLoading,
}) {
  if (!documentId || !candidateId) return
  const seq = ++seqRef.current
  try {
    const data = await fetcher(documentId, candidateId)
    if (!isActive() || !mountedRef.current || seq !== seqRef.current) return
    setHistory(Array.isArray(data?.history) ? data.history : [])
    setHistoryError('')
  } catch (err) {
    if (!isActive() || !mountedRef.current || seq !== seqRef.current) return
    setHistory([])
    setHistoryError(err?.message || 'Unable to load clause review history.')
  } finally {
    if (isActive() && mountedRef.current && seq === seqRef.current) {
      setHistoryLoading(false)
    }
  }
}

// eslint-disable-next-line react-refresh/only-export-components
export async function runGuardedClauseQueue({
  documentId,
  page,
  pageSize = DEFAULT_PAGE_SIZE,
  search,
  clauseNumber,
  primaryCategory,
  reviewStatus,
  seqRef,
  mountedRef,
  isActive = () => true,
  fetcher = fetchPolicyClauses,
  setClauses,
  setPage,
  setPages,
  setCount,
  setClausesError,
  setSelectedClause,
  setClausesLoading,
  onSettled,
}) {
  if (!documentId) return
  const seq = ++seqRef.current
  try {
    const data = await fetcher(documentId, {
      page,
      pageSize,
      search,
      clauseNumber,
      primaryCategory,
      reviewStatus,
    })
    if (!isActive() || !mountedRef.current || seq !== seqRef.current) return
    const rows = Array.isArray(data?.results) ? data.results : []
    setClauses(rows)
    setPage(Number(data?.page) || page)
    setPages(Number(data?.pages) || 1)
    setCount(Number(data?.count) || 0)
    setClausesError('')
    setSelectedClause((prev) => {
      if (!prev) return null
      return rows.find((item) => item.clause_id === prev.clause_id) || prev
    })
  } catch (err) {
    if (!isActive() || !mountedRef.current || seq !== seqRef.current) return
    setClauses([])
    if (err?.statusCode === 403) {
      setClausesError(
        err.message ||
          'Access denied. Active reviewer or administrator privileges are required.',
      )
    } else {
      setClausesError(err?.message || 'Unable to load clause review queue.')
    }
  } finally {
    if (isActive() && mountedRef.current && seq === seqRef.current) {
      setClausesLoading?.(false)
      onSettled?.()
    }
  }
}

function PolicyClauseReviewContent({ documentId }) {
  const { isAdmin } = useAuth()

  const [documentInfo, setDocumentInfo] = useState(null)
  const [docLoading, setDocLoading] = useState(true)
  const [docError, setDocError] = useState('')
  const [docRefreshNonce, setDocRefreshNonce] = useState(0)

  const [clauses, setClauses] = useState([])
  const [page, setPage] = useState(1)
  const [pages, setPages] = useState(1)
  const [count, setCount] = useState(0)
  const [settledQueueKey, setSettledQueueKey] = useState('')
  const [clausesError, setClausesError] = useState('')
  const [queueRefreshNonce, setQueueRefreshNonce] = useState(0)

  const [searchInput, setSearchInput] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [clauseNumberInput, setClauseNumberInput] = useState('')
  const [debouncedClauseNumber, setDebouncedClauseNumber] = useState('')
  const [primaryCategory, setPrimaryCategory] = useState('')
  const [reviewStatus, setReviewStatus] = useState('')

  const [selectedClause, setSelectedClause] = useState(null)
  const [history, setHistory] = useState([])
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historyError, setHistoryError] = useState('')
  const [historyRefreshNonce, setHistoryRefreshNonce] = useState(0)

  const [submitting, setSubmitting] = useState(false)
  const [decisionError, setDecisionError] = useState('')
  const [decisionSuccess, setDecisionSuccess] = useState('')

  const mountedRef = useRef(true)
  const docSeqRef = useRef(0)
  const queueSeqRef = useRef(0)
  const historySeqRef = useRef(0)

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])

  useEffect(() => {
    const nextSearch = searchInput.trim()
    const nextClauseNumber = clauseNumberInput.trim()
    if (nextSearch === debouncedSearch && nextClauseNumber === debouncedClauseNumber) {
      return undefined
    }
    const timer = setTimeout(() => {
      setDebouncedSearch(nextSearch)
      setDebouncedClauseNumber(nextClauseNumber)
      setPage(1)
    }, SEARCH_DEBOUNCE_MS)
    return () => clearTimeout(timer)
  }, [searchInput, clauseNumberInput, debouncedSearch, debouncedClauseNumber])

  useEffect(() => {
    if (!documentId) return undefined
    let active = true
    const seq = ++docSeqRef.current
    async function initDoc() {
      try {
        const doc = await fetchPolicyDocumentDetail(documentId)
        if (!active || !mountedRef.current || seq !== docSeqRef.current) return
        setDocumentInfo(doc)
        setDocError('')
      } catch (err) {
        if (!active || !mountedRef.current || seq !== docSeqRef.current) return
        setDocumentInfo(null)
        setDocError(err?.message || 'Unable to load policy document details.')
      } finally {
        if (active && mountedRef.current && seq === docSeqRef.current) {
          setDocLoading(false)
        }
      }
    }
    initDoc()
    return () => {
      active = false
    }
  }, [documentId, docRefreshNonce])

  const currentQueryKey = `${documentId || ''}|${page}|${debouncedSearch}|${debouncedClauseNumber}|${primaryCategory}|${reviewStatus}|${queueRefreshNonce}`
  const isQueueLoading = Boolean(documentId) && settledQueueKey !== currentQueryKey

  useEffect(() => {
    if (!documentId) return undefined
    let active = true
    runGuardedClauseQueue({
      documentId,
      page,
      pageSize: DEFAULT_PAGE_SIZE,
      search: debouncedSearch,
      clauseNumber: debouncedClauseNumber,
      primaryCategory,
      reviewStatus,
      seqRef: queueSeqRef,
      mountedRef,
      isActive: () => active,
      setClauses,
      setPage,
      setPages,
      setCount,
      setClausesError,
      setSelectedClause,
      onSettled: () => setSettledQueueKey(currentQueryKey),
    })
    return () => {
      active = false
    }
  }, [
    documentId,
    page,
    debouncedSearch,
    debouncedClauseNumber,
    primaryCategory,
    reviewStatus,
    queueRefreshNonce,
    currentQueryKey,
  ])

  const selectedClauseId = selectedClause?.clause_id || null

  useEffect(() => {
    if (!documentId || !selectedClauseId) return undefined
    let active = true
    runGuardedClauseHistory({
      documentId,
      candidateId: selectedClauseId,
      seqRef: historySeqRef,
      mountedRef,
      isActive: () => active,
      setHistory,
      setHistoryError,
      setHistoryLoading,
    })
    return () => {
      active = false
    }
  }, [documentId, selectedClauseId, historyRefreshNonce])

  function handleSelectClause(clause) {
    setSelectedClause(clause)
    setDecisionError('')
    setDecisionSuccess('')
    setHistory([])
    setHistoryError('')
    setHistoryLoading(Boolean(clause?.clause_id))
  }

  function handleCloseClause() {
    historySeqRef.current += 1
    setSelectedClause(null)
    setHistory([])
    setHistoryError('')
    setHistoryLoading(false)
  }

  function handleSearchChange(val) {
    setSearchInput(val)
  }

  function handleClauseNumberChange(val) {
    setClauseNumberInput(val)
  }

  function handleCategoryChange(val) {
    setClausesError('')
    setPrimaryCategory(val)
    setPage(1)
  }

  function handleStatusChange(val) {
    setClausesError('')
    setReviewStatus(val)
    setPage(1)
  }

  function handleClearFilters() {
    setClausesError('')
    setSearchInput('')
    setDebouncedSearch('')
    setClauseNumberInput('')
    setDebouncedClauseNumber('')
    setPrimaryCategory('')
    setReviewStatus('')
    setPage(1)
  }

  function handlePageChange(nextPage) {
    setClausesError('')
    setPage(nextPage)
  }

  function handleRefresh() {
    setDocLoading(true)
    setDocError('')
    setClausesError('')
    setDocRefreshNonce((n) => n + 1)
    setQueueRefreshNonce((n) => n + 1)
    if (selectedClauseId) {
      setHistoryLoading(true)
      setHistoryError('')
      setHistoryRefreshNonce((n) => n + 1)
    }
  }

  async function handleSubmitDecision({ candidateId, status, reason }) {
    setSubmitting(true)
    setDecisionError('')
    setDecisionSuccess('')
    try {
      const result = await submitClauseDecision(documentId, {
        candidateId,
        status,
        reason,
      })
      if (!mountedRef.current) return false
      setDecisionSuccess(`Clause ${candidateId} updated to ${result?.status || status}.`)
      setSelectedClause((prev) =>
        prev && prev.clause_id === candidateId
          ? { ...prev, review_status: result?.status || status }
          : prev,
      )
      setDocLoading(true)
      setHistoryLoading(true)
      setDocRefreshNonce((n) => n + 1)
      setQueueRefreshNonce((n) => n + 1)
      setHistoryRefreshNonce((n) => n + 1)
      return true
    } catch (err) {
      if (!mountedRef.current) return false
      if (err?.statusCode === 403) {
        setDecisionError(
          err.message ||
            'You are not allowlisted to approve or reject policy clauses. Only allowlisted administrators may record clause decisions.',
        )
      } else {
        setDecisionError(err?.message || 'Unable to submit clause decision.')
      }
      return false
    } finally {
      if (mountedRef.current) {
        setSubmitting(false)
      }
    }
  }

  const counts = documentInfo?.clause_counts || {}

  return (
    <section className="page space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link
          to="/reviewer/policies"
          className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#0c2340] hover:underline no-underline"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to Policy Overview
        </Link>

        <button
          type="button"
          onClick={handleRefresh}
          disabled={docLoading || isQueueLoading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
        >
          <RefreshCw
            className={`h-4 w-4 ${docLoading || isQueueLoading ? 'animate-spin' : ''}`}
            aria-hidden="true"
          />
          Refresh
        </button>
      </div>

      {docError ? (
        <div
          className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-semibold text-rose-800"
          role="alert"
        >
          {docError}
        </div>
      ) : null}

      <article className="card space-y-4">
        {docLoading ? (
          <div className="h-20 animate-pulse rounded-lg bg-slate-100" role="status" aria-label="Loading policy metadata" />
        ) : (
          <>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  {formatMetadataValue(documentInfo?.insurer_name)}
                </p>
                <h2 className="text-lg font-bold text-slate-900">
                  {formatMetadataValue(documentInfo?.product_name)}
                </h2>
                <p className="font-mono text-xs text-slate-600 mt-0.5">
                  {formatMetadataValue(documentInfo?.original_filename)}
                </p>
              </div>
              <StatusBadge status={documentInfo?.status || 'UNKNOWN'} />
            </div>

            <dl className="grid grid-cols-2 gap-3 border-t border-slate-200 pt-3 text-xs sm:grid-cols-4">
              <div>
                <dt className="font-semibold text-slate-500">Policy Version</dt>
                <dd className="mt-0.5 font-semibold text-slate-900">
                  {formatMetadataValue(documentInfo?.policy_version)}
                </dd>
              </div>
              <div>
                <dt className="font-semibold text-slate-500">Effective Dates</dt>
                <dd className="mt-0.5 font-semibold text-slate-900">
                  {formatEffectiveWindow(
                    documentInfo?.effective_from,
                    documentInfo?.effective_to,
                  )}
                </dd>
              </div>
              <div>
                <dt className="font-semibold text-slate-500">Pages</dt>
                <dd className="mt-0.5 font-semibold text-slate-900">
                  {documentInfo?.page_count !== null &&
                  documentInfo?.page_count !== undefined
                    ? `${documentInfo.page_count} pp.`
                    : 'Not provided'}
                </dd>
              </div>
              <div>
                <dt className="font-semibold text-slate-500">Clause Summary</dt>
                <dd className="mt-0.5 font-semibold text-slate-900">
                  NR: {counts.NEEDS_REVIEW ?? 0} · P: {counts.PENDING ?? 0} · A:{' '}
                  {counts.APPROVED ?? 0} · R: {counts.REJECTED ?? 0}
                </dd>
              </div>
            </dl>
          </>
        )}
      </article>

      {clausesError ? (
        <div
          className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-semibold text-rose-800"
          role="alert"
        >
          {clausesError}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12 items-start">
        <article className="card space-y-4 xl:col-span-7">
          <div className="card-header-row">
            <h2 id="clause-queue-heading">Clause Review Queue</h2>
            <div className="flex items-center gap-2">
              {isQueueLoading && clauses.length > 0 ? (
                <span className="text-xs font-semibold text-slate-500" role="status">
                  Updating…
                </span>
              ) : null}
              <span className="meta-pill">{count} matching clause(s)</span>
            </div>
          </div>

          <ClauseFilterBar
            search={searchInput}
            clauseNumber={clauseNumberInput}
            primaryCategory={primaryCategory}
            reviewStatus={reviewStatus}
            onSearchChange={handleSearchChange}
            onClauseNumberChange={handleClauseNumberChange}
            onPrimaryCategoryChange={handleCategoryChange}
            onReviewStatusChange={handleStatusChange}
            onClearFilters={handleClearFilters}
          />

          <ClauseReviewTable
            clauses={clauses}
            selectedClauseId={selectedClauseId}
            onSelectClause={handleSelectClause}
            loading={isQueueLoading}
            error={clausesError}
          />

          <PolicyPagination
            page={page}
            pages={pages}
            count={count}
            pageSize={DEFAULT_PAGE_SIZE}
            onPageChange={handlePageChange}
            disabled={isQueueLoading}
            itemLabel="clauses"
          />
        </article>

        <div className="xl:col-span-5">
          <ClauseDetailPanel
            key={selectedClauseId || 'none'}
            clause={selectedClause}
            isAdmin={isAdmin}
            history={history}
            historyLoading={historyLoading}
            historyError={historyError}
            submitting={submitting}
            decisionError={decisionError}
            decisionSuccess={decisionSuccess}
            onSubmitDecision={handleSubmitDecision}
            onClose={selectedClause ? handleCloseClause : undefined}
          />
        </div>
      </div>
    </section>
  )
}

export default function PolicyClauseReviewPage() {
  const { documentId } = useParams()
  return <PolicyClauseReviewContent key={documentId || 'none'} documentId={documentId} />
}
