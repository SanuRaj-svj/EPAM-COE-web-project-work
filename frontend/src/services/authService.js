import { apiRequest, ensureCsrfCookie } from './apiClient'

export async function initializeCsrf() {
  return ensureCsrfCookie()
}

export async function fetchCurrentReviewer() {
  const data = await apiRequest('/api/auth/me/', { skipRefresh: false })
  return data?.reviewer || null
}

export async function verifyInvitation(token) {
  const encoded = encodeURIComponent(String(token || '').trim())
  return apiRequest(`/api/auth/invitations/verify/?token=${encoded}`)
}

export async function registerReviewer(payload) {
  return apiRequest('/api/auth/register/', {
    method: 'POST',
    body: payload,
  })
}

export async function loginReviewer({ officialEmail, password }) {
  const data = await apiRequest('/api/auth/login/', {
    method: 'POST',
    body: {
      official_email: officialEmail,
      password,
    },
  })
  return data?.reviewer || null
}

export async function logoutReviewer() {
  return apiRequest('/api/auth/logout/', {
    method: 'POST',
    body: {},
  })
}

export async function listInvitations() {
  const data = await apiRequest('/api/auth/admin/invitations/')
  return data?.invitations || []
}

export async function createInvitation(payload) {
  return apiRequest('/api/auth/admin/invitations/', {
    method: 'POST',
    body: payload,
  })
}

export async function revokeInvitation(invitationId) {
  return apiRequest(`/api/auth/admin/invitations/${invitationId}/revoke/`, {
    method: 'POST',
    body: {},
  })
}

export async function listReviewers() {
  const data = await apiRequest('/api/auth/admin/reviewers/')
  return data?.reviewers || []
}

export async function updateReviewerStatus(reviewerId, accountStatus) {
  return apiRequest(`/api/auth/admin/reviewers/${reviewerId}/status/`, {
    method: 'PATCH',
    body: { account_status: accountStatus },
  })
}
