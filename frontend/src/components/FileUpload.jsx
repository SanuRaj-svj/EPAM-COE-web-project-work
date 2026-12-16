import { forwardRef } from 'react'
import { formatFileSize } from '../services/uploadService'

const FileUpload = forwardRef(function FileUpload(
  { files, onFilesSelected, onRemoveFile, error },
  inputRef,
) {
  return (
    <div className="upload-field">
      <label className="upload-drop" htmlFor="medical-reports">
        <span className="upload-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24">
            <path
              d="M8 4.5h5.5L18 9v10.5H8V4.5Z"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinejoin="round"
            />
            <path
              d="M13 4.5V9h5M12 16V11m0 0 2.2 2.2M12 11 9.8 13.2"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </span>
        <span className="upload-title">Choose medical reports</span>
        <span className="upload-hint">
          PDF, PNG, JPG, or JPEG. You can select more than one file.
        </span>
        <input
          ref={inputRef}
          id="medical-reports"
          className="file-input"
          type="file"
          accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
          multiple
          aria-invalid={error ? 'true' : 'false'}
          aria-describedby={error ? 'file-error' : undefined}
          onChange={(event) => {
            onFilesSelected(event.target.files)
            event.target.value = ''
          }}
        />
      </label>

      {error ? (
        <p className="field-error" id="file-error" role="alert">
          {error}
        </p>
      ) : null}

      {files.length > 0 ? (
        <ul className="file-list">
          {files.map((file) => (
            <li key={`${file.name}-${file.size}-${file.lastModified}`}>
              <div>
                <p className="file-name">{file.name}</p>
                <p className="file-size">{formatFileSize(file.size)}</p>
              </div>
              <button
                type="button"
                aria-label={`Remove ${file.name}`}
                onClick={() => onRemoveFile(file)}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="empty-files">No documents selected yet.</p>
      )}
    </div>
  )
})

export default FileUpload
