import { apiRequest } from './apiClient.js'

export const POLICY_CLAUSE_CATEGORIES = [
  'COVERAGE',
  'EXCLUSION',
  'WAITING_PERIOD',
  'PRE_EXISTING_DISEASE',
  'SUB_LIMIT',
  'CO_PAYMENT',
  'DEDUCTIBLE',
  'ELIGIBILITY',
  'PREAUTHORIZATION',
  'DOCUMENT_REQUIREMENT',
  'CLAIM_PROCESS',
  'RENEWAL',
  'DEFINITION',
  'EXCEPTION',
  'OTHER',
  'NEEDS_REVIEW',
]

export const POLICY_REVIEW_STATUSES = [
  'NEEDS_REVIEW',
  'PENDING',
  'APPROVED',
  'REJECTED',
]

export const ALL_REVIEW_STATUSES_PARAM = 'PENDING,NEEDS_REVIEW,APPROVED,REJECTED'

export function formatMetadataValue(value, fallback = 'Not provided') {
  if (value === null || value === undefined) return fallback
  const trimmed = String(value).trim()
  return trimmed || fallback
}

export async function fetchPolicyDocuments({ page = 1, pageSize = 20 } = {}) {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  })
  return apiRequest(`/api/policy/v1/reviewer/documents/?${params.toString()}`)
}

export async function fetchPolicyDocumentDetail(documentId) {
  const data = await apiRequest(
    `/api/policy/v1/reviewer/documents/${encodeURIComponent(String(documentId))}/`,
  )
  return data?.document || null
}

export async function fetchPolicyClauses(
  documentId,
  {
    page = 1,
    pageSize = 20,
    search = '',
    clauseNumber = '',
    primaryCategory = '',
    reviewStatus = '',
  } = {},
) {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  })

  const trimmedSearch = String(search || '').trim()
  const trimmedClauseNumber = String(clauseNumber || '').trim()
  const trimmedCategory = String(primaryCategory || '').trim()
  const trimmedStatus = String(reviewStatus || '').trim()

  if (trimmedSearch) params.set('search', trimmedSearch)
  if (trimmedClauseNumber) params.set('clause_number', trimmedClauseNumber)
  if (trimmedCategory) params.set('primary_category', trimmedCategory)
  if (trimmedStatus) params.set('review_status', trimmedStatus)

  return apiRequest(
    `/api/policy/v1/documents/${encodeURIComponent(String(documentId))}/review/?${params.toString()}`,
  )
}

export async function submitClauseDecision(documentId, { candidateId, status, reason }) {
  return apiRequest(
    `/api/policy/v1/documents/${encodeURIComponent(String(documentId))}/clauses/review/`,
    {
      method: 'POST',
      body: {
        candidate_id: candidateId,
        status,
        reason,
      },
    },
  )
}

export async function fetchClauseReviewHistory(documentId, candidateId) {
  return apiRequest(
    `/api/policy/v1/documents/${encodeURIComponent(String(documentId))}/clauses/${encodeURIComponent(String(candidateId))}/history/`,
  )
}
