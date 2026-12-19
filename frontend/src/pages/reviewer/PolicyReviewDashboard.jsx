import { useEffect, useRef, useState } from 'react'
import { RefreshCw, ShieldCheck } from 'lucide-react'
import PolicyDocumentTable from '../../components/policy/PolicyDocumentTable'
import PolicyPagination from '../../components/policy/PolicyPagination'
import { fetchPolicyDocuments } from '../../services/policyReviewService'

const DEFAULT_PAGE_SIZE = 20

// eslint-disable-next-line react-refresh/only-export-components
export async function runGuardedPolicyDocuments({
  page,
  pageSize = DEFAULT_PAGE_SIZE,
  seqRef,
  mountedRef,
  isActive = () => true,
  fetcher = fetchPolicyDocuments,
  setDocuments,
  setPage,
  setPages,
  setCount,
  setError,
  setLoading,
}) {
  const seq = ++seqRef.current
  try {
    const data = await fetcher({
      page,
      pageSize,
    })
    if (!isActive() || !mountedRef.current || seq !== seqRef.current) return
    setDocuments(Array.isArray(data?.results) ? data.results : [])
    setPage(Number(data?.page) || page)
    setPages(Number(data?.pages) || 1)
    setCount(Number(data?.count) || 0)
    setError('')
  } catch (err) {
    if (!isActive() || !mountedRef.current || seq !== seqRef.current) return
    setDocuments([])
    if (err?.statusCode === 403) {
      setError(
        err.message ||
          'Access denied. Active reviewer or administrator privileges are required.',
      )
    } else {
      setError(err?.message || 'Unable to load registered policy documents.')
    }
  } finally {
    if (isActive() && mountedRef.current && seq === seqRef.current) {
      setLoading(false)
    }
  }
}

export default function PolicyReviewDashboard() {
  const [documents, setDocuments] = useState([])
  const [page, setPage] = useState(1)
  const [pages, setPages] = useState(1)
  const [count, setCount] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [refreshNonce, setRefreshNonce] = useState(0)

  const mountedRef = useRef(true)
  const requestSeqRef = useRef(0)

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])

  useEffect(() => {
    let active = true
    runGuardedPolicyDocuments({
      page,
      pageSize: DEFAULT_PAGE_SIZE,
      seqRef: requestSeqRef,
      mountedRef,
      isActive: () => active,
      setDocuments,
      setPage,
      setPages,
      setCount,
      setError,
      setLoading,
    })
    return () => {
      active = false
    }
  }, [page, refreshNonce])

  function handlePageChange(nextPage) {
    setLoading(true)
    setError('')
    setPage(nextPage)
  }

  function handleRefresh() {
    setLoading(true)
    setError('')
    setRefreshNonce((n) => n + 1)
  }

  return (
    <section className="page space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <p className="text-sm text-slate-600">
            Inspect registered insurer policy documents, extraction status, and clause review queues.
          </p>
        </div>

        <button
          type="button"
          onClick={handleRefresh}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
          Refresh
        </button>
      </div>

      {error ? (
        <div
          className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-semibold text-rose-800"
          role="alert"
        >
          {error}
        </div>
      ) : null}

      <article className="card space-y-4">
        <div className="card-header-row">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-[#0c2340]" aria-hidden="true" />
            <h2 id="policy-documents-heading">Registered Policy Documents</h2>
          </div>
          <span className="meta-pill">{count} document(s)</span>
        </div>

        <PolicyDocumentTable
          documents={documents}
          loading={loading}
          error={error}
        />

        <PolicyPagination
          page={page}
          pages={pages}
          count={count}
          pageSize={DEFAULT_PAGE_SIZE}
          onPageChange={handlePageChange}
          disabled={loading}
          itemLabel="documents"
        />
      </article>
    </section>
  )
}
