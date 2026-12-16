/**
 * Prepares medical report uploads and case summary payloads for a future
 * Django REST Framework API. Nothing in this file sends data to a server.
 */

const ALLOWED_EXTENSION = /\.(pdf|png|jpg|jpeg)$/i
const ALLOWED_PHOTO_EXTENSION = /\.(png|jpg|jpeg)$/i
const MAX_UPLOAD_BYTES = 25 * 1024 * 1024
const CASE_SESSION_STORAGE_KEY = 'claimreview.activeCaseData'

export function isAllowedReportFile(file) {
  return ALLOWED_EXTENSION.test(file?.name || '')
}

export function isAllowedPatientPhotoFile(file) {
  const name = String(file?.name || '')
  const type = String(file?.type || '').toLowerCase()
  if (!ALLOWED_PHOTO_EXTENSION.test(name)) {
    return false
  }
  return !type || type === 'image/jpeg' || type === 'image/jpg' || type === 'image/png'
}

export function validatePatientPhotoFile(file) {
  if (!file) {
    return ''
  }
  if (!isAllowedPatientPhotoFile(file)) {
    return 'Patient photograph must be a JPG, JPEG, or PNG image.'
  }
  if (Number(file.size || 0) <= 0) {
    return `${file.name || 'Selected image'} is empty.`
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return `${file.name} exceeds the 25 MB upload limit.`
  }
  return ''
}

export function getFileFormat(file) {
  const name = String(file?.name || '')
  const match = name.match(/\.([A-Za-z0-9]+)$/)
  if (match) {
    return match[1].toUpperCase()
  }

  const mime = String(file?.type || '')
  if (mime.includes('/')) {
    return mime.split('/').pop().toUpperCase()
  }

  return 'UNKNOWN'
}

export function formatFileSize(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) {
    return '0 B'
  }

  if (bytes < 1024) {
    return `${bytes} B`
  }

  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`
  }

  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function validatePolicyNumber(policyNumber) {
  const value = String(policyNumber ?? '').trim()

  if (!value) {
    return 'Policy number is required.'
  }

  if (value.length < 4 || value.length > 40) {
    return 'Policy number must be between 4 and 40 characters.'
  }

  if (!/^[A-Za-z0-9][A-Za-z0-9\-_ ]*$/.test(value)) {
    return 'Policy number can include letters, numbers, spaces, hyphens, and underscores.'
  }

  return ''
}

/**
 * Normalizes a future Django REST Framework RFI payload into camelCase fields.
 * Returns null when no backend RFI payload is present.
 */
export function normalizeRfiResponse(rfiPayload) {
  if (!rfiPayload || typeof rfiPayload !== 'object') {
    return null
  }

  const rawMissing =
    rfiPayload.missing_medical_documents ??
    rfiPayload.missing_documents ??
    rfiPayload.missingDocuments

  const missingDocuments = Array.isArray(rawMissing)
    ? rawMissing.filter(Boolean).map((item) => String(item))
    : typeof rawMissing === 'string' && rawMissing.trim()
      ? [rawMissing.trim()]
      : []

  return {
    rfiReferenceId:
      rfiPayload.rfi_reference_id ?? rfiPayload.rfiReferenceId ?? '',
    caseId: rfiPayload.case_id ?? rfiPayload.caseId ?? '',
    policyNumber: rfiPayload.policy_number ?? rfiPayload.policyNumber ?? '',
    rfiStatus:
      rfiPayload.rfi_status ?? rfiPayload.status ?? rfiPayload.rfiStatus ?? '',
    missingDocuments,
    reason: rfiPayload.reason ?? rfiPayload.request_reason ?? '',
    description:
      rfiPayload.rfi_request_description ??
      rfiPayload.description ??
      rfiPayload.rfiDescription ??
      '',
    generatedAt:
      rfiPayload.generated_at ??
      rfiPayload.created_at ??
      rfiPayload.date_of_generation ??
      rfiPayload.generatedAt ??
      '',
  }
}

export function deriveCaseStatus(caseData) {
  if (!caseData) {
    return 'Awaiting Verification'
  }

  if (caseData.rfiResponse) {
    const rfiStatus = String(caseData.rfiResponse.rfiStatus || '').trim()
    if (rfiStatus === 'Additional Information Required') {
      return 'Additional Information Required'
    }
    return 'RFI Generated'
  }

  const allowedStatuses = new Set([
    'Documents Uploaded',
    'Awaiting Verification',
    'Additional Information Required',
    'RFI Generated',
  ])

  if (allowedStatuses.has(caseData.caseStatus)) {
    return caseData.caseStatus
  }

  if (Array.isArray(caseData.documents) && caseData.documents.length > 0) {
    return 'Documents Uploaded'
  }

  return 'Awaiting Verification'
}

/**
 * Packages patient details, policy number, and report files as FormData.
 * Field names are ready for a later Django endpoint. No URL is called here.
 */
export function buildMedicalReportFormData({
  patientName,
  patientId,
  policyNumber,
  files,
}) {
  const formData = new FormData()

  formData.append('patient_name', String(patientName ?? '').trim())
  const trimmedPatientId = String(patientId ?? '').trim()
  if (trimmedPatientId) {
    formData.append('patient_id', trimmedPatientId)
  }
  formData.append('policy_number', String(policyNumber ?? '').trim())

  files.forEach((file) => {
    formData.append('medical_reports', file, file.name)
  })

  return formData
}

export function prepareMedicalReportUpload({
  patientName,
  patientId,
  policyNumber,
  files,
  rfiResponse = null,
  reviewer = null,
}) {
  const selected = Array.from(files ?? [])
  const errors = {
    policyNumber: validatePolicyNumber(policyNumber),
    files: '',
  }

  if (selected.length === 0) {
    errors.files = 'Select at least one medical report.'
  } else {
    const invalidNames = selected
      .filter((file) => !isAllowedReportFile(file))
      .map((file) => file.name)

    if (invalidNames.length > 0) {
      errors.files = `Only PDF, PNG, JPG, and JPEG files are allowed. Unsupported: ${invalidNames.join(', ')}.`
    }
  }

  if (errors.policyNumber || errors.files) {
    return { ok: false, errors }
  }

  const trimmedPatientName = String(patientName ?? '').trim()
  const trimmedPatientId = String(patientId ?? '').trim()
  const trimmedPolicyNumber = String(policyNumber ?? '').trim()
  const normalizedRfi = normalizeRfiResponse(rfiResponse)

  const caseData = {
    patientName: trimmedPatientName,
    patientId: trimmedPatientId,
    policyNumber: trimmedPolicyNumber,
    caseStatus: normalizedRfi ? 'RFI Generated' : 'Documents Uploaded',
    documents: selected.map((file) => ({
      name: file.name,
      format: getFileFormat(file),
      mimeType: file.type || 'unknown',
      size: file.size,
      uploadStatus: 'Recorded in Session (Pending Server Upload)',
      policyNumber: trimmedPolicyNumber,
      uploadedByReviewerId: reviewer?.reviewer_id || null,
    })),
    uploadInfo: {
      submittedAt: new Date().toISOString(),
      documentCount: selected.length,
      totalSize: selected.reduce((sum, file) => sum + file.size, 0),
      persistedOnServer: false,
      uploadedByReviewerId: reviewer?.reviewer_id || null,
      uploadedByReviewerName: reviewer?.full_name || null,
    },
    rfiResponse: normalizedRfi,
  }

  return {
    ok: true,
    errors,
    caseData,
    formData: buildMedicalReportFormData({
      patientName: trimmedPatientName,
      patientId: trimmedPatientId,
      policyNumber: trimmedPolicyNumber,
      files: selected,
      reviewer,
    }),
  }
}

export function saveSessionCaseData(caseData) {
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      window.sessionStorage.setItem(
        CASE_SESSION_STORAGE_KEY,
        JSON.stringify(caseData),
      )
    }
  } catch {
    // Ignore storage quota or restricted-mode errors cleanly.
  }
}

export function loadSessionCaseData() {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) {
      return null
    }
    const raw = window.sessionStorage.getItem(CASE_SESSION_STORAGE_KEY)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

export function clearSessionCaseData() {
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      window.sessionStorage.removeItem(CASE_SESSION_STORAGE_KEY)
    }
  } catch {
    // Ignore storage errors cleanly.
  }
}
