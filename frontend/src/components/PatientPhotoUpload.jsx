import { forwardRef, useEffect, useId, useState } from 'react'
import { Camera, CheckCircle2, RefreshCw, Trash2 } from 'lucide-react'
import { formatFileSize, getFileFormat } from '../services/uploadService'

const PatientPhotoUpload = forwardRef(function PatientPhotoUpload(
  {
    photo = null,
    onPhotoSelected,
    onRemovePhoto,
    error = '',
    existingPhotoDoc = null,
    disabled = false,
    title = 'Patient Photograph',
  },
  inputRef,
) {
  const generatedId = useId()
  const inputId = `${generatedId}-patient-photo`
  const hintId = `${generatedId}-photo-hint`
  const errorId = `${generatedId}-photo-error`

  const [previewUrl, setPreviewUrl] = useState('')

  useEffect(() => {
    if (!photo) {
      setPreviewUrl('')
      return undefined
    }
    const url = URL.createObjectURL(photo)
    setPreviewUrl(url)
    return () => {
      URL.revokeObjectURL(url)
    }
  }, [photo])

  const isExistingUploaded = Boolean(existingPhotoDoc)
  const statusLabel = photo
    ? 'Selected for upload'
    : isExistingUploaded
      ? `Uploaded (${existingPhotoDoc.uploader_status || existingPhotoDoc.processing_status || 'Active'})`
      : 'Not uploaded'

  const statusTone = photo || isExistingUploaded
    ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
    : 'border-amber-200 bg-amber-50 text-amber-800'

  const describedBy = error ? `${hintId} ${errorId}` : hintId

  return (
    <div className="rounded-xl border border-teal-200/80 bg-teal-50/35 p-4 space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-teal-100 text-teal-800">
              <Camera className="h-4 w-4" aria-hidden="true" />
            </span>
            <h3 className="text-base font-bold text-slate-900">{title}</h3>
            <span className="rounded-full border border-sky-200 bg-sky-50 px-2.5 py-0.5 text-xs font-semibold text-sky-800">
              Required when specified by package / policy
            </span>
          </div>
          <p id={hintId} className="mt-1 text-xs text-slate-600">
            Accepted image formats: JPG, JPEG, or PNG (max 25 MB). Uploaded and tracked separately from text-based medical reports.
          </p>
        </div>

        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-bold ${statusTone}`}
          role="status"
        >
          {photo || isExistingUploaded ? (
            <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
          ) : null}
          {statusLabel}
        </span>
      </div>

      {isExistingUploaded && !photo ? (
        <div className="rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-xs text-slate-700 flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="font-semibold text-slate-900">
              Current case photograph: {existingPhotoDoc.file_name}
            </p>
            <p className="text-slate-500">
              Category: PATIENT_PHOTO · Status: {existingPhotoDoc.uploader_status || existingPhotoDoc.processing_status}
            </p>
          </div>
        </div>
      ) : null}

      {photo ? (
        <div className="rounded-xl border border-slate-200 bg-white p-3 flex flex-wrap items-center gap-4">
          {previewUrl ? (
            <div className="h-24 w-24 shrink-0 overflow-hidden rounded-lg border border-slate-200 bg-slate-100">
              <img
                src={previewUrl}
                alt={`Preview of selected patient photograph ${photo.name}`}
                className="h-full w-full object-cover"
              />
            </div>
          ) : null}

          <div className="min-w-44 flex-1 space-y-1">
            <p className="text-sm font-bold text-slate-900 break-all">{photo.name}</p>
            <p className="text-xs text-slate-600">
              {getFileFormat(photo)} · {formatFileSize(photo.size)}
            </p>
            <p className="text-xs font-medium text-teal-700">
              Tagged as PATIENT_PHOTO for visual verification and package matching.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <label
              htmlFor={inputId}
              className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 cursor-pointer"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Replace Photo
              <input
                ref={inputRef}
                id={inputId}
                name="patient_photo"
                type="file"
                accept=".jpg,.jpeg,.png,image/jpeg,image/png"
                className="file-input"
                disabled={disabled}
                aria-invalid={error ? 'true' : 'false'}
                aria-describedby={describedBy}
                onChange={(event) => {
                  const chosen = event.target.files?.[0] || null
                  if (chosen) {
                    onPhotoSelected(chosen)
                  }
                  event.target.value = ''
                }}
              />
            </label>
            <button
              type="button"
              disabled={disabled}
              onClick={onRemovePhoto}
              className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-800 hover:bg-rose-100 cursor-pointer disabled:opacity-50"
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              Remove
            </button>
          </div>
        </div>
      ) : (
        <label className="upload-drop bg-white" htmlFor={inputId}>
          <span className="upload-icon" aria-hidden="true">
            <Camera className="h-6 w-6" />
          </span>
          <span className="upload-title">
            {isExistingUploaded ? 'Select replacement patient photograph (optional)' : 'Choose patient photograph'}
          </span>
          <span className="upload-hint">
            JPG, JPEG, or PNG image of the patient. Preview appears immediately after selection.
          </span>
          <input
            ref={inputRef}
            id={inputId}
            name="patient_photo"
            className="file-input"
            type="file"
            accept=".jpg,.jpeg,.png,image/jpeg,image/png"
            disabled={disabled}
            aria-invalid={error ? 'true' : 'false'}
            aria-describedby={describedBy}
            onChange={(event) => {
              const chosen = event.target.files?.[0] || null
              if (chosen) {
                onPhotoSelected(chosen)
              }
              event.target.value = ''
            }}
          />
        </label>
      )}

      {error ? (
        <p className="field-error" id={errorId} role="alert">
          {error}
        </p>
      ) : null}
    </div>
  )
})

export default PatientPhotoUpload
