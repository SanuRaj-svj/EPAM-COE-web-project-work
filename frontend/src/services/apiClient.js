const API_BASE_URL = (import.meta.env?.VITE_API_BASE_URL || '').replace(/\/+$/, '')

const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS', 'TRACE'])
const NO_REFRESH_PATHS = new Set([
  '/api/auth/login/',
  '/api/auth/register/',
  '/api/auth/refresh/',
  '/api/auth/logout/',
  '/api/auth/invitations/verify/',
])

const CREDENTIAL_FAILURE_RE =
  /authentication credentials were not provided|token has expired|invalid authentication token|invalid token type/i

function buildUrl(path) {
  if (/^https?:\/\//i.test(path)) {
    return path
  }
  return `${API_BASE_URL}${path}`
}

export function getCookie(name) {
  if (typeof document === 'undefined' || !document.cookie) {
    return ''
  }
  const cookies = document.cookie.split(';')
  for (const raw of cookies) {
    const [key, ...rest] = raw.trim().split('=')
    if (key === name) {
      return decodeURIComponent(rest.join('='))
    }
  }
  return ''
}

export async function ensureCsrfCookie() {
  let token = getCookie('csrftoken')
  if (token) {
    return token
  }
  const response = await fetch(buildUrl('/api/auth/csrf/'), {
    method: 'GET',
    credentials: 'include',
  })
  if (response.ok) {
    const data = await response.json().catch(() => null)
    token = getCookie('csrftoken') || data?.csrfToken || ''
  }
  return token
}

export class ApiError extends Error {
  constructor(message, statusCode, payload = null) {
    super(message)
    this.name = 'ApiError'
    this.statusCode = statusCode
    this.payload = payload
  }
}

function extractErrorMessage(payload, fallback) {
  if (!payload || typeof payload !== 'object') {
    return fallback
  }
  if (typeof payload.message === 'string' && payload.message.trim()) {
    return payload.message
  }
  if (typeof payload.detail === 'string' && payload.detail.trim()) {
    return payload.detail
  }
  if (payload.errors && typeof payload.errors === 'object') {
    const firstKey = Object.keys(payload.errors)[0]
    const firstVal = payload.errors[firstKey]
    if (Array.isArray(firstVal) && firstVal[0]) {
      return String(firstVal[0])
    }
    if (typeof firstVal === 'string') {
      return firstVal
    }
  }
  return fallback
}

export function isCredentialAuthFailure(statusCode, payload) {
  if (statusCode === 401) {
    return true
  }
  if (statusCode === 403 && payload && typeof payload === 'object') {
    const rawDetail = `${payload.detail || ''} ${payload.message || ''}`
    return CREDENTIAL_FAILURE_RE.test(rawDetail)
  }
  return false
}

const authSubscribers = new Set()

export function subscribeAuthEvents(handlers) {
  authSubscribers.add(handlers)
  return () => {
    authSubscribers.delete(handlers)
  }
}

function emitAuthRefreshed(reviewer) {
  for (const sub of authSubscribers) {
    sub?.onRefreshed?.(reviewer)
  }
}

export function notifySessionExpired() {
  for (const sub of authSubscribers) {
    sub?.onSessionExpired?.()
  }
}

let refreshPromise = null

export async function attemptTokenRefresh() {
  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        const csrfToken = await ensureCsrfCookie()
        const response = await fetch(buildUrl('/api/auth/refresh/'), {
          method: 'POST',
          credentials: 'include',
          headers: {
            'Content-Type': 'application/json',
            ...(csrfToken ? { 'X-CSRFToken': csrfToken } : {}),
          },
          body: JSON.stringify({}),
        })
        if (response.ok) {
          const data = await response.json().catch(() => null)
          if (data?.reviewer) {
            emitAuthRefreshed(data.reviewer)
          }
          return true
        }
        notifySessionExpired()
        return false
      } catch {
        notifySessionExpired()
        return false
      }
    })().finally(() => {
      refreshPromise = null
    })
  }
  return refreshPromise
}

export async function apiRequest(path, options = {}) {
  const {
    method = 'GET',
    body,
    headers = {},
    skipRefresh = false,
  } = options

  const upperMethod = method.toUpperCase()
  const requestHeaders = { ...headers }

  let requestBody = body
  if (body !== undefined && !(body instanceof FormData) && typeof body !== 'string') {
    requestHeaders['Content-Type'] = 'application/json'
    requestBody = JSON.stringify(body)
  }

  if (!SAFE_METHODS.has(upperMethod)) {
    const csrfToken = await ensureCsrfCookie()
    if (csrfToken) {
      requestHeaders['X-CSRFToken'] = csrfToken
    }
  }

  const response = await fetch(buildUrl(path), {
    method: upperMethod,
    credentials: 'include',
    headers: requestHeaders,
    body: requestBody,
  })

  const payload = await response.json().catch(() => null)
  const normalizedPath = String(path).split('?')[0]
  if (
    (response.status === 401 || response.status === 403) &&
    !skipRefresh &&
    !NO_REFRESH_PATHS.has(normalizedPath) &&
    isCredentialAuthFailure(response.status, payload)
  ) {
    const refreshed = await attemptTokenRefresh()
    if (refreshed) {
      return apiRequest(path, { ...options, skipRefresh: true })
    }
    throw new ApiError(
      extractErrorMessage(payload, 'Session expired. Please sign in again.'),
      401,
      payload,
    )
  }

  if (!response.ok) {
    const message = extractErrorMessage(
      payload,
      `Request failed with status ${response.status}.`,
    )
    throw new ApiError(message, response.status, payload)
  }

  return payload
}
