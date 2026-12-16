import { useEffect } from 'react'
import { Link, useLocation } from 'react-router-dom'
import {
  deriveCaseStatus,
  formatFileSize,
  loadSessionCaseData,
  normalizeRfiResponse,
  saveSessionCaseData,
} from '../services/uploadService'

function formatTimestamp(isoString) {
  if (!isoString) {
    return 'Current session'
  }

  const date = new Date(isoString)
  if (Number.isNaN(date.getTime())) {
    return String(isoString)
  }

  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function getStatusBadgeClass(status) {
  if (status === 'RFI Generated' || status === 'Additional Information Required') {
    return 'status-badge status-badge--rfi'
  }
  if (status === 'Awaiting Verification') {
    return 'status-badge status-badge--awaiting'
  }
  return 'status-badge status-badge--uploaded'
}

export default function CaseSummary() {
  const location = useLocation()
  const routedCaseData = location.state?.caseData || null
  const caseData = routedCaseData || loadSessionCaseData()

  useEffect(() => {
    if (routedCaseData) {
      saveSessionCaseData(routedCaseData)
    }
  }, [routedCaseData])

  if (!caseData) {
    return (
      <section className="page">
        <article className="card empty-summary-card" role="status">
          <h2>No Case Information Available</h2>
          <p>
            No medical report submission was found for this session. Please enter
            the patient and policy details and select your medical reports to
            view the case summary.
          </p>
          <Link to="/upload" className="primary-button button-link">
            Return to Upload Medical Reports
          </Link>
        </article>
      </section>
    )
  }

  const documents = Array.isArray(caseData.documents) ? caseData.documents : []
  const rfi = normalizeRfiResponse(caseData.rfiResponse)
  const caseStatus = deriveCaseStatus(caseData)
  const totalSize =
    caseData.uploadInfo?.totalSize ??
    documents.reduce((sum, doc) => sum + (Number(doc.size) || 0), 0)

  return (
    <section className="page">
      <article className="card">
        <div className="summary-header-card">
          <div className="summary-header-meta">
            <p className="summary-kicker">Claim Review Case Overview</p>
            <h2 className="summary-title">Policy {caseData.policyNumber}</h2>
            <p className="summary-subtitle">
              Submitted {formatTimestamp(caseData.uploadInfo?.submittedAt)}
            </p>
          </div>

          <div className="summary-header-actions">
            <span className={getStatusBadgeClass(caseStatus)}>{caseStatus}</span>
            {!rfi && caseStatus === 'Documents Uploaded' ? (
              <span className="status-badge status-badge--awaiting">
                Awaiting Verification
              </span>
            ) : null}
            <Link to="/upload" className="secondary-button button-link">
              Back to Upload
            </Link>
          </div>
        </div>

        {!caseData.uploadInfo?.persistedOnServer ? (
          <p className="status-note">
            Documents are recorded in this browser session for policy{' '}
            <strong>{caseData.policyNumber}</strong> and have not yet been
            permanently stored on the backend server.
          </p>
        ) : null}
      </article>

      <article className="card">
        <h2>Patient Information</h2>
        <dl className="detail-grid">
          <div className="detail-item">
            <dt>Patient Name</dt>
            <dd>{caseData.patientName || 'Not provided'}</dd>
          </div>
          <div className="detail-item">
            <dt>Patient ID</dt>
            <dd>{caseData.patientId || 'Not provided'}</dd>
          </div>
          <div className="detail-item">
            <dt>Policy Number</dt>
            <dd>{caseData.policyNumber}</dd>
          </div>
          <div className="detail-item">
            <dt>Submitted Package</dt>
            <dd>
              {documents.length} file{documents.length === 1 ? '' : 's'} (
              {formatFileSize(totalSize)})
            </dd>
          </div>
          {caseData.uploadInfo?.uploadedByReviewerName ? (
            <div className="detail-item">
              <dt>Submitted By Reviewer</dt>
              <dd>{caseData.uploadInfo.uploadedByReviewerName}</dd>
            </div>
          ) : null}
        </dl>
      </article>

      <article className="card">
        <div className="card-header-row">
          <h2 id="uploaded-docs-heading">Uploaded Medical Documents</h2>
          <span className="meta-pill">
            {documents.length} document{documents.length === 1 ? '' : 's'}
          </span>
        </div>

        {documents.length > 0 ? (
          <div
            className="table-wrapper"
            tabIndex={0}
            role="region"
            aria-labelledby="uploaded-docs-heading"
          >
            <table className="docs-table">
              <caption>
                Submitted medical documents associated with policy{' '}
                {caseData.policyNumber}
              </caption>
              <thead>
                <tr>
                  <th scope="col">Document Name</th>
                  <th scope="col">File Format</th>
                  <th scope="col">File Size</th>
                  <th scope="col">Upload Status</th>
                  <th scope="col">Policy Number</th>
                </tr>
              </thead>
              <tbody>
                {documents.map((doc, index) => (
                  <tr key={`${doc.name}-${doc.size}-${index}`}>
                    <th scope="row">{doc.name}</th>
                    <td>
                      <span className="format-badge">
                        {doc.format || 'UNKNOWN'}
                      </span>
                    </td>
                    <td>{formatFileSize(doc.size)}</td>
                    <td className="doc-status-text">
                      {doc.uploadStatus ||
                        'Recorded in Session (Pending Server Upload)'}
                    </td>
                    <td>{doc.policyNumber || caseData.policyNumber}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="empty-files">No documents recorded for this case.</p>
        )}
      </article>

      <article className="card">
        <div className="card-header-row">
          <h2>Request for Information (RFI) Details</h2>
          {rfi?.rfiStatus ? (
            <span className="status-badge status-badge--rfi">
              {rfi.rfiStatus}
            </span>
          ) : null}
        </div>

        {rfi ? (
          <>
            <dl className="detail-grid">
              <div className="detail-item">
                <dt>RFI Reference ID</dt>
                <dd>{rfi.rfiReferenceId || 'Not provided'}</dd>
              </div>
              <div className="detail-item">
                <dt>Case ID</dt>
                <dd>{rfi.caseId || 'Not provided'}</dd>
              </div>
              <div className="detail-item">
                <dt>Policy Number</dt>
                <dd>{rfi.policyNumber || caseData.policyNumber}</dd>
              </div>
              <div className="detail-item">
                <dt>RFI Status</dt>
                <dd>{rfi.rfiStatus || 'RFI Generated'}</dd>
              </div>
              <div className="detail-item">
                <dt>Date of RFI Generation</dt>
                <dd>
                  {rfi.generatedAt
                    ? formatTimestamp(rfi.generatedAt)
                    : 'Not provided'}
                </dd>
              </div>
            </dl>

            <div className="rfi-block">
              <h3>Missing Medical Documents</h3>
              {rfi.missingDocuments.length > 0 ? (
                <ul className="rfi-missing-list">
                  {rfi.missingDocuments.map((item, idx) => (
                    <li key={`${item}-${idx}`}>{item}</li>
                  ))}
                </ul>
              ) : (
                <p>None specified.</p>
              )}
            </div>

            <div className="rfi-block">
              <h3>Reason for Requesting Additional Documents</h3>
              <p>{rfi.reason || 'Not provided.'}</p>
            </div>

            <div className="rfi-block">
              <h3>RFI Request Description</h3>
              <p>{rfi.description || 'Not provided.'}</p>
            </div>
          </>
        ) : (
          <div className="rfi-fallback" role="status">
            <p className="rfi-fallback-title">
              RFI details are not available yet. Awaiting backend verification.
            </p>
            <p className="rfi-fallback-sub">
              Once the claim documents are verified by the backend service, any
              generated Request for Information details will appear here.
            </p>
          </div>
        )}
      </article>
    </section>
  )
}
