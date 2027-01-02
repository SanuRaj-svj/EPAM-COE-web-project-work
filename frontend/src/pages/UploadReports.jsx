import { useId, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import FileUpload from '../components/FileUpload'
import PatientPhotoUpload from '../components/PatientPhotoUpload'
import { useAuth } from '../context/authContextObject'
import { isAllowedReportFile, validatePatientPhotoFile } from '../services/uploadService'
import { uploadCaseDocuments } from '../services/uploaderService'

const EMPTY_ERRORS = { caseNumber: '', patientPhoto: '', files: '' }

const SUPPORTED_MEDICAL_DOC_TYPES = [
  'Discharge Summary',
  'Investigation Reports',
  'Laboratory Reports',
  'Prescriptions',
  'Operative Notes',
  'Surgical Consent',
  'Other supporting medical documents',
]

export default function UploadReports() {
  const navigate = useNavigate()
  const { reviewer } = useAuth()
  const formTitleId = useId()
  const progressId = useId()

  const [caseNumber, setCaseNumber] = useState('')
  const [patientPseudoId, setPatientPseudoId] = useState('')
  const [patientGender, setPatientGender] = useState('')
  const [patientPhoto, setPatientPhoto] = useState(null)
  const [files, setFiles] = useState([])
  const [errors, setErrors] = useState(EMPTY_ERRORS)
  const [submitError, setSubmitError] = useState('')
  const [uploadProgress, setUploadProgress] = useState(0)
  const [submitting, setSubmitting] = useState(false)

  const caseInputRef = useRef(null)
  const photoInputRef = useRef(null)
  const fileInputRef = useRef(null)

  function _sameFile(a, b) {
    return a && b && a.name === b.name && a.size === b.size && a.lastModified === b.lastModified
  }

  function handlePhotoSelected(file) {
    const validationError = validatePatientPhotoFile(file)
    if (validationError) {
      setErrors((current) => ({ ...current, patientPhoto: validationError }))
      return
    }
    if (files.some((f) => _sameFile(f, file) || f.name.toLowerCase() === file.name.toLowerCase())) {
      setErrors((current) => ({
        ...current,
        patientPhoto: `${file.name} is already attached under Other Medical Documents. Choose the patient's photograph only once.`,
      }))
      return
    }
    setPatientPhoto(file)
    setSubmitError('')
    setErrors((current) => ({ ...current, patientPhoto: '', files: '' }))
  }

  function handleRemovePhoto() {
    setPatientPhoto(null)
    setErrors((current) => ({ ...current, patientPhoto: '' }))
  }

  function handleFilesSelected(fileList) {
    const incoming = Array.from(fileList || [])
    const rejected = incoming
      .filter((file) => !isAllowedReportFile(file))
      .map((file) => file.name)
    const duplicateOfPhoto = incoming
      .filter(
        (file) =>
          patientPhoto &&
          (_sameFile(file, patientPhoto) || file.name.toLowerCase() === patientPhoto.name.toLowerCase()),
      )
      .map((file) => file.name)
    const accepted = incoming.filter(
      (file) => isAllowedReportFile(file) && !duplicateOfPhoto.includes(file.name),
    )

    setFiles((current) => {
      const next = [...current]
      accepted.forEach((file) => {
        const alreadySelected = next.some((item) => _sameFile(item, file))
        if (!alreadySelected) {
          next.push(file)
        }
      })
      return next
    })

    const messages = []
    if (rejected.length > 0) {
      messages.push(`Only PDF, PNG, JPG, and JPEG files are allowed. Skipped: ${rejected.join(', ')}.`)
    }
    if (duplicateOfPhoto.length > 0) {
      messages.push(
        `${duplicateOfPhoto.join(', ')} is already selected as the Patient Photograph and was not duplicated.`,
      )
    }

    setErrors((current) => ({
      ...current,
      files: messages.length > 0 ? messages.join(' ') : accepted.length > 0 ? '' : current.files,
    }))
  }

  function handleRemoveFile(fileToRemove) {
    setFiles((current) => current.filter((file) => !_sameFile(file, fileToRemove)))
  }

  async function handleSubmit(event) {
    event.preventDefault()
    if (submitting) return
    setSubmitError('')

    const resolvedCaseNumber = caseNumber.trim()
    const fields = new FormData(event.currentTarget)
    const policy = {}
    for (const name of ['insurer_name', 'product_name', 'policy_version', 'applicable_date', 'policy_start_date']) {
      const value = String(fields.get(name) || '').trim()
      if (value) policy[name] = value
    }
    if (Object.keys(policy).length && !(policy.insurer_name && policy.product_name && policy.policy_version && policy.applicable_date)) {
      setSubmitError('Enter insurer, product, version and applicable date together or leave policy details blank.')
      return
    }
    const photoErr = patientPhoto ? validatePatientPhotoFile(patientPhoto) : ''
    const hasAnyDoc = files.length > 0 || Boolean(patientPhoto)

    const nextErrors = {
      caseNumber: resolvedCaseNumber ? '' : 'Case number (e.g., GH-07-1010) is required.',
      patientPhoto: photoErr,
      files: hasAnyDoc ? '' : 'Select at least one medical document or a patient photograph.',
    }

    if (nextErrors.caseNumber || nextErrors.patientPhoto || nextErrors.files) {
      setErrors(nextErrors)
      if (nextErrors.caseNumber && caseInputRef.current) {
        caseInputRef.current.focus()
      } else if (nextErrors.patientPhoto && photoInputRef.current) {
        photoInputRef.current.focus()
      } else if (nextErrors.files && fileInputRef.current) {
        fileInputRef.current.focus()
      }
      return
    }

    setErrors(EMPTY_ERRORS)
    setUploadProgress(0)
    setSubmitting(true)
    try {
      const result = await uploadCaseDocuments({
        caseNumber: resolvedCaseNumber,
        patientPseudoId,
        patientGender,
        policy,
        patientPhoto,
        files,
        onUploadProgress: (pct) => setUploadProgress(pct),
      })
      const targetCaseId = result?.case?.case_id
      if (targetCaseId) {
        navigate(`/cases/${targetCaseId}?tab=ocr`)
      } else {
        navigate('/cases')
      }
    } catch (err) {
      setSubmitError(err.message || 'Upload failed. Please verify the files and try again.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <section className="page">
      <p className="page-intro">
        Submit the patient photograph and supporting medical documents together for a patient case. Uploads are attributed to{' '}
        <strong>{reviewer?.full_name || 'your account'}</strong>{' '}
        ({reviewer?.organization_name || 'Organization'}) and queued for independent processing.
      </p>

      {submitError ? (
        <p className="auth-notice auth-notice--error mb-4" role="alert">
          {submitError}
        </p>
      ) : null}

      <form
        className="card upload-form space-y-6"
        onSubmit={handleSubmit}
        aria-labelledby={formTitleId}
        noValidate
      >
        <div>
          <h2 id={formTitleId}>Case Information</h2>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="case-number">
                Case Number <span aria-hidden="true">*</span>
              </label>
              <input
                ref={caseInputRef}
                id="case-number"
                type="text"
                name="caseNumber"
                value={caseNumber}
                onChange={(event) => {
                  setCaseNumber(event.target.value)
                  if (errors.caseNumber) {
                    setErrors((current) => ({ ...current, caseNumber: '' }))
                  }
                }}
                aria-invalid={errors.caseNumber ? 'true' : 'false'}
                aria-describedby={errors.caseNumber ? 'case-error' : undefined}
                autoComplete="off"
                spellCheck={false}
                placeholder="e.g. GH-07-1010"
                required
              />
              {errors.caseNumber ? (
                <p className="field-error" id="case-error" role="alert">
                  {errors.caseNumber}
                </p>
              ) : null}
            </div>

            <div className="field">
              <label htmlFor="patient-pseudo-id">
                Patient Pseudo ID <span className="field-hint">(Optional)</span>
              </label>
              <input
                id="patient-pseudo-id"
                type="text"
                name="patientPseudoId"
                value={patientPseudoId}
                onChange={(event) => setPatientPseudoId(event.target.value)}
                autoComplete="off"
                spellCheck={false}
                placeholder="Optional reference ID"
              />
            </div>

            <div className="field">
              <label htmlFor="patient-gender">
                Patient Gender <span className="field-hint">(Optional)</span>
              </label>
              <select
                id="patient-gender"
                name="patientGender"
                value={patientGender}
                onChange={(event) => setPatientGender(event.target.value)}
              >
                <option value="">Not specified</option>
                <option value="Male">Male</option>
                <option value="Female">Female</option>
                <option value="Other">Other</option>
              </select>
            </div>
          </div>
        </div>

        {/* Section A: Dedicated Patient Photograph Upload */}
        <fieldset className="space-y-3">
          <legend>Policy for review (optional for intake only)</legend>
          <div className="form-grid">
            {Object.entries({ insurer_name: 'Insurer', product_name: 'Policy product', policy_version: 'Version',
              applicable_date: 'Applicable date', policy_start_date: 'Inception date (if known)' }).map(([key, label]) => (
              <div className="field" key={key}>
                <label htmlFor={key}>{label}</label>
                <input id={key} name={key} type={key.endsWith('_date') ? 'date' : 'text'} disabled={submitting} />
              </div>
            ))}
          </div>
        </fieldset>

        <section className="space-y-3 border-t border-slate-200 pt-5" aria-labelledby="section-photo-heading">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 id="section-photo-heading" className="mb-0">
                Section A: Patient Photograph
              </h2>
              <p className="text-xs text-slate-600 mt-0.5">
                Upload the patient&apos;s photograph here alongside medical reports so it is immediately available for package verification.
              </p>
            </div>
          </div>

          <PatientPhotoUpload
            ref={photoInputRef}
            photo={patientPhoto}
            onPhotoSelected={handlePhotoSelected}
            onRemovePhoto={handleRemovePhoto}
            error={errors.patientPhoto}
            disabled={submitting}
          />
        </section>

        {/* Section B: Other Medical Documents */}
        <section className="space-y-3 border-t border-slate-200 pt-5" aria-labelledby="section-docs-heading">
          <div>
            <h2 id="section-docs-heading" className="mb-0">
              Section B: Other Medical Documents
            </h2>
            <p className="text-xs text-slate-600 mt-1">
              Supported clinical documents:{' '}
              <span className="font-medium text-slate-700">
                {SUPPORTED_MEDICAL_DOC_TYPES.join(' · ')}
              </span>
            </p>
          </div>

          <FileUpload
            ref={fileInputRef}
            files={files}
            onFilesSelected={handleFilesSelected}
            onRemoveFile={handleRemoveFile}
            error={errors.files}
          />

          {!patientPhoto && files.length > 0 ? (
            <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-900">
              No patient photograph selected. If the matched procedure package requires a patient photograph, an RFI will be raised for it after processing.
            </p>
          ) : null}
        </section>

        {submitting ? (
          <div className="space-y-1.5 rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="flex items-center justify-between text-xs font-semibold text-slate-700">
              <label htmlFor={progressId}>Uploading case documents &amp; queuing jobs…</label>
              <span>{uploadProgress}%</span>
            </div>
            <progress
              id={progressId}
              max={100}
              value={uploadProgress}
              className="h-2 w-full overflow-hidden rounded-full accent-teal-700"
            />
          </div>
        ) : null}

        <div className="form-actions">
          <button type="submit" className="primary-button" disabled={submitting}>
            {submitting
              ? 'Uploading & Queuing Processing…'
              : patientPhoto && files.length > 0
                ? 'Submit Patient Photo & Medical Documents'
                : 'Upload & Start Independent Processing'}
          </button>
        </div>
      </form>
    </section>
  )
}
