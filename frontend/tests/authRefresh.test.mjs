import test from 'node:test'
import assert from 'node:assert/strict'

// Provide minimal browser cookie globals BEFORE importing apiClient / uploaderService
let cookieStore = 'csrftoken=test-csrf-token'
globalThis.document = {
  get cookie() {
    return cookieStore
  },
  set cookie(v) {
    cookieStore = v
  },
}

const { apiRequest, subscribeAuthEvents } = await import('../src/services/apiClient.js')
const { uploaderAxios, fetchDashboardSummary, fetchCases } = await import(
  '../src/services/uploaderService.js'
)

test('concurrent 401 across uploaderAxios and apiRequest triggers only ONE CSRF refresh and retries once', async () => {
  cookieStore = 'csrftoken=csrf-abc'
  let sessionValid = false
  let refreshCount = 0
  let authMeAttempts = 0
  let refreshedUser = null

  const unsub = subscribeAuthEvents({
    onRefreshed: (rev) => {
      refreshedUser = rev
    },
  })

  globalThis.fetch = async (url, init = {}) => {
    if (url.endsWith('/api/auth/refresh/')) {
      refreshCount += 1
      assert.equal(init.method, 'POST')
      assert.equal(init.credentials, 'include')
      assert.equal(init.headers['X-CSRFToken'], 'csrf-abc')
      // Hold refresh open briefly to ensure all concurrent 401s share this promise
      await new Promise((r) => setTimeout(r, 25))
      sessionValid = true
      return new Response(
        JSON.stringify({
          success: true,
          reviewer: { reviewer_id: 'u-1', role: 'UPLOADER', account_status: 'ACTIVE' },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      )
    }
    if (url.endsWith('/api/auth/me/')) {
      authMeAttempts += 1
      assert.equal(init.credentials, 'include')
      if (!sessionValid) {
        return new Response(
          JSON.stringify({ detail: 'Token has expired.' }),
          { status: 401, headers: { 'Content-Type': 'application/json' } },
        )
      }
      return new Response(
        JSON.stringify({ success: true, reviewer: { reviewer_id: 'u-1', role: 'UPLOADER' } }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      )
    }
    throw new Error(`Unexpected fetch URL: ${url}`)
  }

  const axiosCalls = []
  uploaderAxios.defaults.adapter = async (config) => {
    axiosCalls.push(config.url)
    assert.equal(config.withCredentials, true)
    if (!sessionValid) {
      const err = new Error('Request failed with status code 401')
      err.config = config
      err.response = {
        status: 401,
        data: { detail: 'Token has expired.' },
        headers: {},
        config,
      }
      throw err
    }
    return {
      status: 200,
      statusText: 'OK',
      headers: {},
      config,
      data:
        config.url === '/api/uploader/dashboard/'
          ? { success: true, summary: { total_assigned_cases: 2 } }
          : { success: true, cases: [{ case_id: 'c-1' }] },
    }
  }

  try {
    const [dash, cases, me] = await Promise.all([
      fetchDashboardSummary(),
      fetchCases(),
      apiRequest('/api/auth/me/'),
    ])
    assert.equal(refreshCount, 1)
    assert.equal(authMeAttempts, 2)
    assert.equal(dash.summary.total_assigned_cases, 2)
    assert.equal(cases.length, 1)
    assert.equal(me.reviewer.reviewer_id, 'u-1')
    assert.equal(refreshedUser.role, 'UPLOADER')
    assert.equal(axiosCalls.length, 4)
  } finally {
    unsub()
  }
})

test('403 with missing access credentials message triggers refresh and restores request', async () => {
  cookieStore = 'csrftoken=csrf-xyz'
  let sessionValid = false
  let refreshCount = 0

  globalThis.fetch = async (url) => {
    if (url.endsWith('/api/auth/refresh/')) {
      refreshCount += 1
      sessionValid = true
      return new Response(JSON.stringify({ success: true }), { status: 200 })
    }
    throw new Error(`Unexpected fetch URL: ${url}`)
  }

  uploaderAxios.defaults.adapter = async (config) => {
    if (!sessionValid) {
      const err = new Error('Forbidden')
      err.config = config
      err.response = {
        status: 403,
        data: { detail: 'Authentication credentials were not provided.' },
        headers: {},
        config,
      }
      throw err
    }
    return {
      status: 200,
      statusText: 'OK',
      headers: {},
      config,
      data: { success: true, summary: { total_assigned_cases: 5 } },
    }
  }

  const dash = await fetchDashboardSummary()
  assert.equal(refreshCount, 1)
  assert.equal(dash.summary.total_assigned_cases, 5)
})

test('true RBAC 403 Permission denied does NOT attempt refresh', async () => {
  cookieStore = 'csrftoken=csrf-rbac'
  let refreshCount = 0

  globalThis.fetch = async (url) => {
    if (url.endsWith('/api/auth/refresh/')) {
      refreshCount += 1
      return new Response(JSON.stringify({ success: true }), { status: 200 })
    }
    throw new Error(`Unexpected fetch URL: ${url}`)
  }

  uploaderAxios.defaults.adapter = async (config) => {
    const err = new Error('Forbidden')
    err.config = config
    err.response = {
      status: 403,
      data: { detail: 'Medical Coordinator or Administrator privileges are required.' },
      headers: {},
      config,
    }
    throw err
  }

  await assert.rejects(
    () => fetchDashboardSummary(),
    (err) => err.statusCode === 403 && /Medical Coordinator/.test(err.message),
  )
  assert.equal(refreshCount, 0)
})

test('expired refresh token triggers session-expired cleanup without infinite retry loops', async () => {
  cookieStore = 'csrftoken=csrf-exp'
  let refreshCount = 0
  let sessionExpiredFired = 0

  const unsub = subscribeAuthEvents({
    onSessionExpired: () => {
      sessionExpiredFired += 1
    },
  })

  globalThis.fetch = async (url) => {
    if (url.endsWith('/api/auth/refresh/')) {
      refreshCount += 1
      return new Response(
        JSON.stringify({ success: false, status: 'REFRESH_TOKEN_EXPIRED', message: 'Refresh token has expired.' }),
        { status: 401, headers: { 'Content-Type': 'application/json' } },
      )
    }
    if (url.endsWith('/api/auth/me/')) {
      return new Response(JSON.stringify({ detail: 'Token has expired.' }), { status: 401 })
    }
    throw new Error(`Unexpected fetch URL: ${url}`)
  }

  uploaderAxios.defaults.adapter = async (config) => {
    const err = new Error('Unauthorized')
    err.config = config
    err.response = {
      status: 401,
      data: { detail: 'Token has expired.' },
      headers: {},
      config,
    }
    throw err
  }

  try {
    await assert.rejects(() => fetchDashboardSummary(), (err) => err.statusCode === 401)
    assert.equal(refreshCount, 1)
    assert.equal(sessionExpiredFired, 1)

    await assert.rejects(() => apiRequest('/api/auth/me/'), (err) => err.statusCode === 401)
    assert.equal(refreshCount, 2)
    assert.equal(sessionExpiredFired, 2)
  } finally {
    unsub()
  }
})
