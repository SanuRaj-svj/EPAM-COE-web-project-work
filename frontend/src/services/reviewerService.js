import { apiRequest } from './apiClient'

export async function fetchReviewerCases() {
  const data = await apiRequest('/api/reviewer/cases/')
  return data?.cases || []
}

export async function fetchReviewerCaseDetail(caseId) {
  return apiRequest(`/api/reviewer/cases/${encodeURIComponent(String(caseId))}/`)
}

export async function submitReviewerDecision(caseId, payload) {
  return apiRequest(`/api/reviewer/cases/${encodeURIComponent(String(caseId))}/decision/`, {
    method: 'POST',
    body: payload,
  })
}
