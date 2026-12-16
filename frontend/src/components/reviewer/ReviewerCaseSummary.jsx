import StatusBadge from '../uploader/StatusBadge'

function formatTimestamp(isoString) {
  if (!isoString) return 'Not available'
  const date = new Date(isoString)
  if (Number.isNaN(date.getTime())) return String(isoString)
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export default function ReviewerCaseSummary({ caseInfo }) {
  if (!caseInfo) return null

  return (
    <article className="card space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-teal-700">
            Case Information
          </p>
          <h2 className="mb-0 text-xl font-bold text-slate-900">
            {caseInfo.case_number || caseInfo.case_id}
          </h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge status={caseInfo.case_status || caseInfo.pipeline_stage || 'UNKNOWN'} />
          {caseInfo.package_code ? (
            <span className="meta-pill">Package: {caseInfo.package_code}</span>
          ) : null}
        </div>
      </div>

      <dl className="detail-grid">
        <div className="detail-item">
          <dt>Case Number / ID</dt>
          <dd>{caseInfo.case_number || caseInfo.case_id || 'Not available'}</dd>
        </div>
        <div className="detail-item">
          <dt>Patient Reference</dt>
          <dd>{caseInfo.patient_pseudo_id || 'Not provided'}</dd>
        </div>
        <div className="detail-item">
          <dt>Hospital Name</dt>
          <dd>{caseInfo.hospital_reg_no || 'Not provided'}</dd>
        </div>
        <div className="detail-item">
          <dt>Submission Date</dt>
          <dd>{formatTimestamp(caseInfo.created_at)}</dd>
        </div>
        <div className="detail-item">
          <dt>Uploaded Documents</dt>
          <dd>{caseInfo.total_documents ?? 0}</dd>
        </div>
        <div className="detail-item">
          <dt>Stay Dates</dt>
          <dd>
            {caseInfo.admission_date || caseInfo.discharge_date
              ? `${caseInfo.admission_date || '—'} to ${caseInfo.discharge_date || '—'}`
              : 'Not available'}
          </dd>
        </div>
      </dl>
    </article>
  )
}
