import axios from 'axios'
import {
  attemptTokenRefresh,
  ensureCsrfCookie,
  getCookie,
  isCredentialAuthFailure,
} from './apiClient.js'

const API_BASE_URL = (import.meta.env?.VITE_API_BASE_URL || '').replace(/\/+$/, '')

const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS', 'TRACE'])

export const uploaderAxios = axios.create({
  baseURL: API_BASE_URL || undefined,
  withCredentials: true,
})

uploaderAxios.interceptors.request.use(async (config) => {
  const method = (config.method || 'get').toUpperCase()
  if (!SAFE_METHODS.has(method)) {
    const token = getCookie('csrftoken') || (await ensureCsrfCookie())
    if (token) {
      if (typeof config.headers?.set === 'function') {
        config.headers.set('X-CSRFToken', token)
      } else {
        config.headers = config.headers || {}
        config.headers['X-CSRFToken'] = token
      }
    }
  }
  return config
})

uploaderAxios.interceptors.response.use(
  (response) => response,
  async (error) => {
    const original = error.config
    const statusCode = error.response?.status
    const payload = error.response?.data

    if (
      original &&
      !original._retried &&
      !String(original.url || '').includes('/api/auth/') &&
      isCredentialAuthFailure(statusCode, payload)
    ) {
      original._retried = true
      const ok = await attemptTokenRefresh()
      if (ok) {
        return uploaderAxios(original)
      }
    }
    const message =
      payload?.message ||
      payload?.detail ||
      (payload?.errors && Object.values(payload.errors).flat()[0]) ||
      error.message ||
      'Request failed.'
    const err = new Error(String(message))
    err.statusCode = statusCode
    err.payload = payload
    throw err
  },
)

export async function fetchDashboardSummary() {
  const { data } = await uploaderAxios.get('/api/uploader/dashboard/')
  return data
}

export async function fetchCases(statusFilter = '') {
  const params = statusFilter ? { status: statusFilter } : undefined
  const { data } = await uploaderAxios.get('/api/uploader/cases/', { params })
  return data.cases || []
}

export async function fetchCaseDetail(caseId) {
  const { data } = await uploaderAxios.get(`/api/uploader/cases/${caseId}/`)
  return data
}

function _uploadProgressConfig(onUploadProgress) {
  if (typeof onUploadProgress !== 'function') {
    return undefined
  }
  return {
    onUploadProgress: (event) => {
      if (event.total) {
        const pct = Math.min(100, Math.round((event.loaded * 100) / event.total))
        onUploadProgress(pct)
      }
    },
  }
}

export async function uploadCaseDocuments({
  policy = {},
  caseNumber,
  patientPseudoId = '',
  patientGender = '',
  files = [],
  patientPhoto = null,
  replace = false,
  onUploadProgress = null,
}) {
  const formData = new FormData()
  for (const key of ['insurer_name', 'product_name', 'policy_version', 'applicable_date', 'policy_start_date']) {
    if (policy[key]) formData.append(key, policy[key])
  }
  formData.append('case_number', String(caseNumber || '').trim())
  if (patientPseudoId) formData.append('patient_pseudo_id', patientPseudoId.trim())
  if (patientGender) formData.append('patient_gender', patientGender.trim())
  formData.append('replace', replace ? 'true' : 'false')
  if (patientPhoto) {
    formData.append('patient_photo', patientPhoto, patientPhoto.name)
  }
  files.forEach((f) => formData.append('files', f, f.name))
  const { data } = await uploaderAxios.post(
    '/api/uploader/cases/upload/',
    formData,
    _uploadProgressConfig(onUploadProgress),
  )
  return data
}

export async function uploadDocumentsToCase(
  caseId,
  files = [],
  { patientPhoto = null, onUploadProgress = null } = {},
) {
  const formData = new FormData()
  if (patientPhoto) {
    formData.append('patient_photo', patientPhoto, patientPhoto.name)
  }
  files.forEach((f) => formData.append('files', f, f.name))
  const { data } = await uploaderAxios.post(
    `/api/uploader/cases/${caseId}/documents/`,
    formData,
    _uploadProgressConfig(onUploadProgress),
  )
  return data
}

export async function evaluateCase(caseId) {
  const { data } = await uploaderAxios.post(`/api/uploader/cases/${caseId}/evaluate/`, {})
  return data
}

export async function fetchDocumentStatus(docId) {
  const { data } = await uploaderAxios.get(`/api/uploader/documents/${docId}/status/`)
  return data
}

export async function fetchUncertainBlocks({ caseId = '', docId = '', includeUnreadable = false } = {}) {
  const params = {}
  if (caseId) params.case_id = caseId
  if (docId) params.doc_id = docId
  if (includeUnreadable) params.include_unreadable = 'true'
  const { data } = await uploaderAxios.get('/api/uploader/ocr-blocks/', { params })
  return data.blocks || []
}

export async function submitOcrBlockCorrection(blockId, payload) {
  const { data } = await uploaderAxios.post(`/api/uploader/ocr-blocks/${blockId}/correction/`, payload)
  return data
}

export async function fetchRescanRequests({ caseId = '', status = '' } = {}) {
  const params = {}
  if (caseId) params.case_id = caseId
  if (status) params.status = status
  const { data } = await uploaderAxios.get('/api/uploader/rescan-requests/', { params })
  return data.rescan_requests || []
}

export async function submitPageReplacement(docId, pageNumber, file, reason = '') {
  const formData = new FormData()
  formData.append('file', file, file.name)
  if (reason) formData.append('reason', reason)
  const { data } = await uploaderAxios.post(
    `/api/uploader/documents/${docId}/pages/${pageNumber}/replacement/`,
    formData,
  )
  return data
}

export async function submitDocumentReplacement(docId, file, reason = '') {
  const formData = new FormData()
  formData.append('file', file, file.name)
  if (reason) formData.append('reason', reason)
  const { data } = await uploaderAxios.post(
    `/api/uploader/documents/${docId}/replacement/`,
    formData,
  )
  return data
}

export async function fetchRfis(caseId = '') {
  const params = caseId ? { case_id: caseId } : undefined
  const { data } = await uploaderAxios.get('/api/uploader/rfis/', { params })
  return data.rfis || []
}

export async function uploadMissingRfiDocument(rfiId, itemId, file) {
  const formData = new FormData()
  formData.append('file', file, file.name)
  const { data } = await uploaderAxios.post(
    `/api/uploader/rfis/${rfiId}/items/${itemId}/upload/`,
    formData,
  )
  return data
}

export async function fetchProcessingJobs(caseId = '') {
  const params = caseId ? { case_id: caseId } : undefined
  const { data } = await uploaderAxios.get('/api/uploader/jobs/', { params })
  return data.jobs || []
}

export async function processJobsNow(caseId = null) {
  const { data } = await uploaderAxios.post('/api/uploader/jobs/process/', caseId ? { case_id: caseId } : {})
  return data
}

export async function fetchNotifications() {
  const { data } = await uploaderAxios.get('/api/uploader/notifications/')
  return data.notifications || []
}
