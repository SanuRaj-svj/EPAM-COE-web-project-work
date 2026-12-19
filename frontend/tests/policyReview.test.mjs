import test, { after, before } from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { createServer } from 'vite'

let cookieStore = 'csrftoken=test-csrf-token'
globalThis.document = {
  get cookie() {
    return cookieStore
  },
  set cookie(v) {
    cookieStore = v
  },
}

const {
  ALL_REVIEW_STATUSES_PARAM,
  fetchClauseReviewHistory,
  fetchPolicyClauses,
  fetchPolicyDocumentDetail,
  fetchPolicyDocuments,
  formatMetadataValue,
  submitClauseDecision,
} = await import('../src/services/policyReviewService.js')

let viteServer
let PolicyDocumentTable
let PolicyPagination
let ClauseFilterBar
let ClauseReviewTable
let ClauseDetailPanel
let PolicyClauseReviewPage
let SEARCH_DEBOUNCE_MS
let runGuardedClauseHistory
let runGuardedClauseQueue
let runGuardedPolicyDocuments
let AuthContext

before(async () => {
  viteServer = await createServer({
    server: { middlewareMode: true },
    appType: 'custom',
    logLevel: 'silent',
  })
  ;({ default: PolicyDocumentTable } = await viteServer.ssrLoadModule(
    '/src/components/policy/PolicyDocumentTable.jsx',
  ))
  ;({ default: PolicyPagination } = await viteServer.ssrLoadModule(
    '/src/components/policy/PolicyPagination.jsx',
  ))
  ;({ default: ClauseFilterBar } = await viteServer.ssrLoadModule(
    '/src/components/policy/ClauseFilterBar.jsx',
  ))
  ;({ default: ClauseReviewTable } = await viteServer.ssrLoadModule(
    '/src/components/policy/ClauseReviewTable.jsx',
  ))
  ;({ default: ClauseDetailPanel } = await viteServer.ssrLoadModule(
    '/src/components/policy/ClauseDetailPanel.jsx',
  ))
  ;({
    default: PolicyClauseReviewPage,
    SEARCH_DEBOUNCE_MS,
    runGuardedClauseHistory,
    runGuardedClauseQueue,
  } = await viteServer.ssrLoadModule(
    '/src/pages/reviewer/PolicyClauseReviewPage.jsx',
  ))
  ;({ runGuardedPolicyDocuments } = await viteServer.ssrLoadModule(
    '/src/pages/reviewer/PolicyReviewDashboard.jsx',
  ))
  ;({ AuthContext } = await viteServer.ssrLoadModule(
    '/src/context/authContextObject.js',
  ))
})

after(async () => {
  await viteServer?.close()
})

test('fetchPolicyDocuments sends pagination query and cookie credentials', async () => {
  const calls = []
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url, init })
    return new Response(
      JSON.stringify({
        success: true,
        count: 1,
        page: 2,
        page_size: 20,
        pages: 3,
        results: [{ document_id: 'doc-123', insurer_name: 'Acme Health' }],
      }),
      { status: 200, headers: { 'Content-Type': 'application/json' } },
    )
  }

  const res = await fetchPolicyDocuments({ page: 2, pageSize: 20 })
  assert.equal(calls.length, 1)
  assert.match(calls[0].url, /\/api\/policy\/v1\/reviewer\/documents\/\?page=2&page_size=20$/)
  assert.equal(calls[0].init.credentials, 'include')
  assert.equal(res.results[0].document_id, 'doc-123')
})

test('fetchPolicyClauses sends server-side search and filter query params', async () => {
  const calls = []
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url, init })
    return new Response(
      JSON.stringify({ success: true, count: 0, page: 1, page_size: 20, pages: 1, results: [] }),
      { status: 200, headers: { 'Content-Type': 'application/json' } },
    )
  }

  await fetchPolicyClauses('doc-99', {
    page: 3,
    pageSize: 20,
    search: 'waiting period',
    clauseNumber: '4.1',
    primaryCategory: 'WAITING_PERIOD',
    reviewStatus: ALL_REVIEW_STATUSES_PARAM,
  })

  const calledUrl = new URL(calls[0].url, 'http://localhost')
  assert.equal(calledUrl.pathname, '/api/policy/v1/documents/doc-99/review/')
  assert.equal(calledUrl.searchParams.get('page'), '3')
  assert.equal(calledUrl.searchParams.get('page_size'), '20')
  assert.equal(calledUrl.searchParams.get('search'), 'waiting period')
  assert.equal(calledUrl.searchParams.get('clause_number'), '4.1')
  assert.equal(calledUrl.searchParams.get('primary_category'), 'WAITING_PERIOD')
  assert.equal(calledUrl.searchParams.get('review_status'), 'PENDING,NEEDS_REVIEW,APPROVED,REJECTED')
})

test('submitClauseDecision sends CSRF header and handles 403 allowlist denial without refresh', async () => {
  cookieStore = 'csrftoken=csrf-policy-test'
  let refreshCount = 0

  globalThis.fetch = async (url, init = {}) => {
    if (url.endsWith('/api/auth/refresh/')) {
      refreshCount += 1
      return new Response(JSON.stringify({ success: true }), { status: 200 })
    }
    assert.equal(init.method, 'POST')
    assert.equal(init.credentials, 'include')
    assert.equal(init.headers['X-CSRFToken'], 'csrf-policy-test')
    return new Response(
      JSON.stringify({
        success: false,
        detail: 'Administrator is not allowlisted for policy approval.',
      }),
      { status: 403, headers: { 'Content-Type': 'application/json' } },
    )
  }

  await assert.rejects(
    () =>
      submitClauseDecision('doc-1', {
        candidateId: 'CLAUSE-001',
        status: 'APPROVED',
        reason: 'Verified against policy wording.',
      }),
    (err) => err.statusCode === 403 && /allowlisted/i.test(err.message),
  )
  assert.equal(refreshCount, 0)
})

test('fetchPolicyDocumentDetail and fetchClauseReviewHistory surface API errors cleanly', async () => {
  globalThis.fetch = async () =>
    new Response(
      JSON.stringify({ success: false, message: 'No policy document matches the supplied ID.' }),
      { status: 404, headers: { 'Content-Type': 'application/json' } },
    )

  await assert.rejects(
    () => fetchPolicyDocumentDetail('missing-doc'),
    (err) => err.statusCode === 404 && /matches the supplied ID/.test(err.message),
  )

  await assert.rejects(
    () => fetchClauseReviewHistory('missing-doc', 'CLAUSE-1'),
    (err) => err.statusCode === 404,
  )
})

test('PolicyDocumentTable renders metadata, clause counts, missing metadata fallback, and review link', () => {
  const html = renderToStaticMarkup(
    React.createElement(
      MemoryRouter,
      null,
      React.createElement(PolicyDocumentTable, {
        documents: [
          {
            document_id: '11111111-1111-1111-1111-111111111111',
            insurer_name: 'National Health Insurance',
            product_name: 'Comprehensive Care',
            policy_version: '',
            effective_from: null,
            effective_to: null,
            original_filename: 'comprehensive-care.pdf',
            status: 'EXTRACTED',
            page_count: 42,
            clause_counts: {
              NEEDS_REVIEW: 5,
              PENDING: 12,
              APPROVED: 30,
              REJECTED: 2,
            },
          },
        ],
      }),
    ),
  )

  assert.match(html, /National Health Insurance/)
  assert.match(html, /Comprehensive Care/)
  assert.match(html, /comprehensive-care\.pdf/)
  assert.match(html, /Version: Not provided/)
  assert.match(html, /42 pp\./)
  assert.match(html, /Needs Review: 5/)
  assert.match(html, /Pending: 12/)
  assert.match(html, /Approved: 30/)
  assert.match(html, /Rejected: 2/)
  assert.match(html, /href="\/reviewer\/policies\/11111111-1111-1111-1111-111111111111"/)
  assert.equal(formatMetadataValue(null), 'Not provided')
  assert.equal(formatMetadataValue('   '), 'Not provided')
})

test('PolicyDocumentTable and ClauseReviewTable render no-data states cleanly', () => {
  const emptyDocsHtml = renderToStaticMarkup(
    React.createElement(
      MemoryRouter,
      null,
      React.createElement(PolicyDocumentTable, { documents: [] }),
    ),
  )
  assert.match(emptyDocsHtml, /No registered policy documents found\./)

  const emptyClausesHtml = renderToStaticMarkup(
    React.createElement(ClauseReviewTable, { clauses: [] }),
  )
  assert.match(emptyClausesHtml, /No clauses match the current filters\./)
})

test('PolicyPagination and ClauseFilterBar render pagination and filter controls', () => {
  const paginationHtml = renderToStaticMarkup(
    React.createElement(PolicyPagination, {
      page: 1,
      pages: 4,
      count: 75,
      pageSize: 20,
      onPageChange: () => {},
      itemLabel: 'clauses',
    }),
  )
  assert.match(paginationHtml, /Showing 1–20 of 75 clauses/)
  assert.match(paginationHtml, /Page 1 of 4/)
  assert.match(paginationHtml, /disabled=""/)

  const filterHtml = renderToStaticMarkup(
    React.createElement(ClauseFilterBar, {
      search: 'waiting',
      clauseNumber: '4.1',
      primaryCategory: 'WAITING_PERIOD',
      reviewStatus: 'NEEDS_REVIEW',
      onSearchChange: () => {},
      onClauseNumberChange: () => {},
      onPrimaryCategoryChange: () => {},
      onReviewStatusChange: () => {},
      onClearFilters: () => {},
    }),
  )
  assert.match(filterHtml, /Search Clause Text or ID/)
  assert.match(filterHtml, /Clause Number/)
  assert.match(filterHtml, /Primary Category/)
  assert.match(filterHtml, /Review Status/)
  assert.match(filterHtml, /Clear Filters/)
})

test('ClauseDetailPanel enforces REVIEWER vs ADMIN action visibility and displays evidence excerpts', () => {
  const sampleClause = {
    clause_id: 'CLAUSE-007',
    clause_number: '4.2',
    primary_category: 'EXCLUSION',
    classification_confidence: 0.91,
    review_status: 'NEEDS_REVIEW',
    exact_text: 'Cosmetic surgery is excluded unless medically necessary.',
    normalized_text: 'Cosmetic surgery is excluded unless medically necessary.',
    page_start: 14,
    page_end: 14,
    attributes: { waiting_period_days: 0 },
    evidence: [
      {
        page_number: 14,
        source_kind: 'PDF_TEXT',
        start_offset: 120,
        end_offset: 176,
        excerpt: 'Cosmetic surgery is excluded unless medically necessary.',
      },
    ],
  }

  const reviewerHtml = renderToStaticMarkup(
    React.createElement(ClauseDetailPanel, {
      clause: sampleClause,
      isAdmin: false,
      history: [],
    }),
  )
  assert.match(reviewerHtml, /data-testid="reviewer-readonly-notice"/)
  assert.doesNotMatch(reviewerHtml, /data-testid="admin-decision-controls"/)
  assert.doesNotMatch(reviewerHtml, /Approve Clause/)
  assert.match(reviewerHtml, /Offsets:.*120–176/)
  assert.match(reviewerHtml, /Full policy PDF preview is not enabled in this phase/)

  const adminHtml = renderToStaticMarkup(
    React.createElement(ClauseDetailPanel, {
      clause: sampleClause,
      isAdmin: true,
      history: [],
    }),
  )
  assert.match(adminHtml, /data-testid="admin-decision-controls"/)
  assert.match(adminHtml, /Approve Clause/)
  assert.match(adminHtml, /Reject Clause/)
  assert.doesNotMatch(adminHtml, /data-testid="reviewer-readonly-notice"/)
})

function deferred() {
  let resolve
  let reject
  const promise = new Promise((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

test('rapidly switching clauses discards out-of-order history responses', async () => {
  const seqRef = { current: 0 }
  const mountedRef = { current: true }
  const pending = {
    'CLAUSE-A': deferred(),
    'CLAUSE-B': deferred(),
  }

  let history = []
  let historyError = 'stale-error'
  let historyLoading = true

  const reqA = runGuardedClauseHistory({
    documentId: 'doc-1',
    candidateId: 'CLAUSE-A',
    seqRef,
    mountedRef,
    fetcher: (_docId, candidateId) => pending[candidateId].promise,
    setHistory: (val) => {
      history = val
    },
    setHistoryError: (val) => {
      historyError = val
    },
    setHistoryLoading: (val) => {
      historyLoading = val
    },
  })

  const reqB = runGuardedClauseHistory({
    documentId: 'doc-1',
    candidateId: 'CLAUSE-B',
    seqRef,
    mountedRef,
    fetcher: (_docId, candidateId) => pending[candidateId].promise,
    setHistory: (val) => {
      history = val
    },
    setHistoryError: (val) => {
      historyError = val
    },
    setHistoryLoading: (val) => {
      historyLoading = val
    },
  })

  // CLAUSE-B resolves first
  pending['CLAUSE-B'].resolve({
    history: [{ clause_id: 'CLAUSE-B', new_status: 'APPROVED', reason: 'Latest' }],
  })
  await reqB

  assert.equal(history.length, 1)
  assert.equal(history[0].clause_id, 'CLAUSE-B')
  assert.equal(historyError, '')
  assert.equal(historyLoading, false)

  // CLAUSE-A resolves late (out of order) — must NOT overwrite CLAUSE-B
  pending['CLAUSE-A'].resolve({
    history: [{ clause_id: 'CLAUSE-A', new_status: 'REJECTED', reason: 'Stale' }],
  })
  await reqA

  assert.equal(history.length, 1)
  assert.equal(history[0].clause_id, 'CLAUSE-B')
  assert.equal(historyError, '')
})

test('unmounting prevents in-flight clause history from updating state', async () => {
  const seqRef = { current: 0 }
  const mountedRef = { current: true }
  const req = deferred()
  let updated = false

  const promise = runGuardedClauseHistory({
    documentId: 'doc-1',
    candidateId: 'CLAUSE-A',
    seqRef,
    mountedRef,
    fetcher: () => req.promise,
    setHistory: () => {
      updated = true
    },
    setHistoryError: () => {
      updated = true
    },
    setHistoryLoading: () => {
      updated = true
    },
  })

  mountedRef.current = false
  req.resolve({ history: [{ clause_id: 'CLAUSE-A', new_status: 'APPROVED' }] })
  await promise

  assert.equal(updated, false)
})

test('changing documentId resets PolicyClauseReviewPage loading and data state', () => {
  function renderForDoc(docId) {
    return renderToStaticMarkup(
      React.createElement(
        AuthContext.Provider,
        { value: { isAdmin: false, reviewer: { role: 'REVIEWER', account_status: 'ACTIVE' } } },
        React.createElement(
          MemoryRouter,
          { initialEntries: [`/reviewer/policies/${docId}`] },
          React.createElement(
            Routes,
            null,
            React.createElement(Route, {
              path: '/reviewer/policies/:documentId',
              element: React.createElement(PolicyClauseReviewPage),
            }),
          ),
        ),
      ),
    )
  }

  const html1 = renderForDoc('doc-111')
  const html2 = renderForDoc('doc-222')
  assert.match(html1, /aria-label="Loading policy metadata"/)
  assert.match(html1, /aria-label="Loading clause queue"/)
  assert.match(html2, /aria-label="Loading policy metadata"/)
  assert.match(html2, /aria-label="Loading clause queue"/)
})

test('stale queue requests cannot overwrite newer filter results', async () => {
  const seqRef = { current: 0 }
  const mountedRef = { current: true }
  const reqOld = deferred()
  const reqNew = deferred()

  let clauses = []
  let page = 1
  let pages = 1
  let count = 0
  let clausesError = ''
  let clausesLoading = true
  let selectedClause = null

  const oldPromise = runGuardedClauseQueue({
    documentId: 'doc-1',
    page: 2,
    search: 'old',
    seqRef,
    mountedRef,
    fetcher: () => reqOld.promise,
    setClauses: (val) => {
      clauses = val
    },
    setPage: (val) => {
      page = val
    },
    setPages: (val) => {
      pages = val
    },
    setCount: (val) => {
      count = val
    },
    setClausesError: (val) => {
      clausesError = val
    },
    setSelectedClause: (updater) => {
      selectedClause = typeof updater === 'function' ? updater(selectedClause) : updater
    },
    setClausesLoading: (val) => {
      clausesLoading = val
    },
  })

  const newPromise = runGuardedClauseQueue({
    documentId: 'doc-1',
    page: 1,
    search: 'new',
    seqRef,
    mountedRef,
    fetcher: () => reqNew.promise,
    setClauses: (val) => {
      clauses = val
    },
    setPage: (val) => {
      page = val
    },
    setPages: (val) => {
      pages = val
    },
    setCount: (val) => {
      count = val
    },
    setClausesError: (val) => {
      clausesError = val
    },
    setSelectedClause: (updater) => {
      selectedClause = typeof updater === 'function' ? updater(selectedClause) : updater
    },
    setClausesLoading: (val) => {
      clausesLoading = val
    },
  })

  reqNew.resolve({
    page: 1,
    pages: 1,
    count: 1,
    results: [{ clause_id: 'CLAUSE-NEW', clause_number: '2.1' }],
  })
  await newPromise

  assert.equal(clauses[0].clause_id, 'CLAUSE-NEW')
  assert.equal(page, 1)
  assert.equal(pages, 1)
  assert.equal(count, 1)
  assert.equal(clausesLoading, false)

  // Old filter response resolves late — must NOT overwrite newer filter results
  reqOld.resolve({
    page: 2,
    pages: 5,
    count: 99,
    results: [{ clause_id: 'CLAUSE-OLD', clause_number: '1.0' }],
  })
  await oldPromise

  assert.equal(clauses[0].clause_id, 'CLAUSE-NEW')
  assert.equal(page, 1)
  assert.equal(count, 1)
  assert.equal(clausesError, '')
})

test('manual refresh on PolicyReviewDashboard does not introduce stale results', async () => {
  const seqRef = { current: 0 }
  const mountedRef = { current: true }
  const reqPage1 = deferred()
  const reqRefresh = deferred()

  let documents = []
  let page = 1
  let pages = 1
  let count = 0
  let error = ''
  let loading = true

  const p1 = runGuardedPolicyDocuments({
    page: 1,
    seqRef,
    mountedRef,
    fetcher: () => reqPage1.promise,
    setDocuments: (val) => {
      documents = val
    },
    setPage: (val) => {
      page = val
    },
    setPages: (val) => {
      pages = val
    },
    setCount: (val) => {
      count = val
    },
    setError: (val) => {
      error = val
    },
    setLoading: (val) => {
      loading = val
    },
  })

  const p2 = runGuardedPolicyDocuments({
    page: 2,
    seqRef,
    mountedRef,
    fetcher: () => reqRefresh.promise,
    setDocuments: (val) => {
      documents = val
    },
    setPage: (val) => {
      page = val
    },
    setPages: (val) => {
      pages = val
    },
    setCount: (val) => {
      count = val
    },
    setError: (val) => {
      error = val
    },
    setLoading: (val) => {
      loading = val
    },
  })

  reqRefresh.resolve({
    page: 2,
    pages: 2,
    count: 25,
    results: [{ document_id: 'doc-fresh' }],
  })
  await p2

  assert.equal(documents[0].document_id, 'doc-fresh')
  assert.equal(page, 2)
  assert.equal(pages, 2)
  assert.equal(count, 25)
  assert.equal(loading, false)

  reqPage1.resolve({
    page: 1,
    pages: 1,
    count: 10,
    results: [{ document_id: 'doc-stale' }],
  })
  await p1

  assert.equal(documents[0].document_id, 'doc-fresh')
  assert.equal(page, 2)
  assert.equal(count, 25)
  assert.equal(error, '')
})

test('ClauseFilterBar never disables search, clause number, category, or status inputs during loading', () => {
  const html = renderToStaticMarkup(
    React.createElement(ClauseFilterBar, {
      search: 'co-pay',
      clauseNumber: '3.2',
      primaryCategory: 'CO_PAYMENT',
      reviewStatus: 'NEEDS_REVIEW',
      disabled: true,
      onSearchChange: () => {},
      onClauseNumberChange: () => {},
      onPrimaryCategoryChange: () => {},
      onReviewStatusChange: () => {},
      onClearFilters: () => {},
    }),
  )

  assert.doesNotMatch(html, /id="clause-search-input"[^>]*disabled/)
  assert.doesNotMatch(html, /id="clause-number-input"[^>]*disabled/)
  assert.doesNotMatch(html, /id="clause-category-select"[^>]*disabled/)
  assert.doesNotMatch(html, /id="clause-status-select"[^>]*disabled/)
  assert.doesNotMatch(html, /Clear Filters<\/button>.*disabled/)
})

test('SEARCH_DEBOUNCE_MS is 400-500ms and ClauseReviewTable keeps existing rows visible during background updates', () => {
  assert.ok(SEARCH_DEBOUNCE_MS >= 400 && SEARCH_DEBOUNCE_MS <= 500)

  const html = renderToStaticMarkup(
    React.createElement(ClauseReviewTable, {
      clauses: [
        {
          clause_id: 'CLAUSE-100',
          clause_number: '1.1',
          primary_category: 'COVERAGE',
          classification_confidence: 0.88,
          review_status: 'PENDING',
          exact_text: 'Hospitalization expenses are covered.',
          page_start: 1,
          page_end: 1,
        },
      ],
      loading: true,
    }),
  )

  assert.match(html, /aria-busy="true"/)
  assert.match(html, /CLAUSE-100/)
  assert.match(html, /Hospitalization expenses are covered\./)
})

test('rapid category and status filter changes combine latest values and ignore stale responses', async () => {
  const seqRef = { current: 0 }
  const mountedRef = { current: true }
  const req1 = deferred()
  const req2 = deferred()
  const calls = []

  let clauses = []
  let page = 3

  const p1 = runGuardedClauseQueue({
    documentId: 'doc-1',
    page: 1,
    search: 'hospital',
    clauseNumber: '2.1',
    primaryCategory: 'COVERAGE',
    reviewStatus: 'PENDING',
    seqRef,
    mountedRef,
    fetcher: (_docId, params) => {
      calls.push(params)
      return req1.promise
    },
    setClauses: (v) => {
      clauses = v
    },
    setPage: (v) => {
      page = v
    },
    setPages: () => {},
    setCount: () => {},
    setClausesError: () => {},
    setSelectedClause: () => {},
  })

  const p2 = runGuardedClauseQueue({
    documentId: 'doc-1',
    page: 1,
    search: 'hospital',
    clauseNumber: '2.1',
    primaryCategory: 'EXCLUSION',
    reviewStatus: 'APPROVED',
    seqRef,
    mountedRef,
    fetcher: (_docId, params) => {
      calls.push(params)
      return req2.promise
    },
    setClauses: (v) => {
      clauses = v
    },
    setPage: (v) => {
      page = v
    },
    setPages: () => {},
    setCount: () => {},
    setClausesError: () => {},
    setSelectedClause: () => {},
  })

  assert.equal(calls.length, 2)
  assert.equal(calls[1].primaryCategory, 'EXCLUSION')
  assert.equal(calls[1].reviewStatus, 'APPROVED')
  assert.equal(calls[1].search, 'hospital')
  assert.equal(calls[1].page, 1)

  req2.resolve({
    page: 1,
    pages: 1,
    count: 1,
    results: [{ clause_id: 'CLAUSE-EX-APPROVED' }],
  })
  await p2

  req1.resolve({
    page: 1,
    pages: 2,
    count: 12,
    results: [{ clause_id: 'CLAUSE-COV-PENDING' }],
  })
  await p1

  assert.equal(clauses[0].clause_id, 'CLAUSE-EX-APPROVED')
  assert.equal(page, 1)
})

test('ClauseDetailPanel separates evidence page, source_kind, and offsets cleanly', () => {
  const html = renderToStaticMarkup(
    React.createElement(ClauseDetailPanel, {
      clause: {
        clause_id: 'CLAUSE-545',
        clause_number: '1.0',
        primary_category: 'COVERAGE',
        review_status: 'PENDING',
        exact_text: 'Sample wording',
        evidence: [
          {
            page_number: 1,
            source_kind: 'PDF_TEXT',
            start_offset: 545,
            end_offset: 558,
            excerpt: 'Sample wording',
          },
        ],
      },
      isAdmin: false,
      history: [],
    }),
  )

  assert.doesNotMatch(html, /PDF_TEXTOffsets/)
  assert.match(html, /Page: 1/)
  assert.match(html, /Source:.*PDF_TEXT/)
  assert.match(html, /Offsets:.*545–558/)
})
