import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { ArrowLeft, FileText, RefreshCw } from 'lucide-react'
import CitationWindowSection from '../../components/reviewer/CitationWindowSection'
import ConfidenceScoreCard from '../../components/reviewer/ConfidenceScoreCard'
import EvidenceFindingsSection from '../../components/reviewer/EvidenceFindingsSection'
import ReviewerDecisionSection from '../../components/reviewer/ReviewerDecisionSection'
import StatusBadge from '../../components/uploader/StatusBadge'
import { getSampleReviewerCaseDetail } from '../../mocks/reviewerSampleData'
import { fetchReviewerCaseDetail } from '../../services/reviewerService'

const IS_DEV_SAMPLE_MODE =
  Boolean(import.meta.env?.DEV) &&
  String(import.meta.env?.VITE_REVIEWER_SAMPLE_MODE || '').toLowerCase() === 'true'

const POLL_INTERVAL_MS = 5000

const VALID_SECTIONS = new Set([
  'case',
  'policy',
  'hospital',
  'findings',
  'confidence',
  'decision',
  'citations',
])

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

function displayText(value) {
  if (value === null || value === undefined) return 'Not available'
  const str = String(value).trim()
  return str || 'Not available'
}

function formatList(items, fallbackSingle) {
  if (Array.isArray(items) && items.length > 0) {
    return items.join(', ')
  }
  return displayText(fallbackSingle)
}

export default function CaseReviewDetailPage() {
  const { caseId } = useParams()
  const [searchParams] = useSearchParams()
  const [detail, setDetail] = useState(null)
  const [loading, setLoading] = useState(!IS_DEV_SAMPLE_MODE)
  const [error, setError] = useState('')

  const requestedSection = searchParams.get('section')
  const activeSection = VALID_SECTIONS.has(requestedSection) ? requestedSection : 'case'

  const request = useRef(0)
  const loadDetail = useCallback(
    async ({ silent = false } = {}) => {
      if (!caseId || IS_DEV_SAMPLE_MODE) return
      const ticket = ++request.current
      if (!silent) {
        setError('')
        setLoading(true)
      }
      try {
        const data = await fetchReviewerCaseDetail(caseId)
        if (ticket !== request.current) return
        setDetail(data)
        setError('')
      } catch (err) {
        if (ticket !== request.current) return
        setDetail(null)
        setError(err.message || 'Unable to load case details.')
      } finally {
        if (ticket === request.current) setLoading(false)
      }
    },
    [caseId],
  )

  useEffect(() => {
    if (IS_DEV_SAMPLE_MODE || !caseId) {
      return undefined
    }
    const timer = setTimeout(() => loadDetail(), 0)
    const refresh = () => {
      if (!document.hidden) loadDetail({ silent: true })
    }
    window.addEventListener('focus', refresh)
    return () => {
      request.current++
      clearTimeout(timer)
      window.removeEventListener('focus', refresh)
    }
  }, [caseId, loadDetail])

  const liveStatus = detail?.case?.case_status
  useEffect(() => {
    if (IS_DEV_SAMPLE_MODE || !caseId || !liveStatus) return undefined
    const timer = setInterval(() => {
      if (!document.hidden) loadDetail({ silent: true })
    }, liveStatus === 'PROCESSING' ? POLL_INTERVAL_MS : 30000)
    return () => clearInterval(timer)
  }, [caseId, liveStatus, loadDetail])

  const activeDetail = IS_DEV_SAMPLE_MODE ? getSampleReviewerCaseDetail(caseId) :
    detail?.case?.case_id === caseId ? detail : null

  if (loading) {
    return (
      <section className="page">
        <article className="card">
          <p className="text-sm text-slate-600">Loading case review details…</p>
        </article>
      </section>
    )
  }

  if (!activeDetail?.case) {
    return (
      <section className="page">
        <article className="card space-y-3">
          <h2>Case Unavailable</h2>
          <p className="text-sm text-rose-700">{error || 'Case not found.'}</p>
          <Link to="/reviewer" className="secondary-button button-link">
            Back to Cases
          </Link>
        </article>
      </section>
    )
  }

  const caseInfo = activeDetail.case
  const policy = activeDetail.policy || {}
  const policyMissing = !policy.available || Number(policy.approved_clauses_count || 0) === 0
  const citationsHref = `/reviewer/cases/${encodeURIComponent(caseInfo.case_id || caseId)}?section=citations`

  const scoreDisplay =
    caseInfo.admissibility_score !== null && caseInfo.admissibility_score !== undefined
      ? `${caseInfo.admissibility_score} / 100`
      : caseInfo.case_status === 'PROCESSING'
        ? 'Pending processing'
        : 'Not available'

  const policyPackageInfo = caseInfo.package_code
    ? caseInfo.package_name
      ? `${caseInfo.package_code} — ${caseInfo.package_name}`
      : caseInfo.package_code
    : 'Not available'

  return (
    <section className="page space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link
          to="/reviewer"
          className="inline-flex items-center gap-1.5 text-sm font-semibold text-slate-600 hover:text-slate-900 no-underline"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to Cases
        </Link>

        <div className="flex flex-wrap items-center gap-2">
          {!IS_DEV_SAMPLE_MODE ? (
            <button
              type="button"
              onClick={() => loadDetail({ silent: false })}
              className="inline-flex items-center gap-1.5 secondary-button text-xs"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Refresh
            </button>
          ) : null}
          <Link
            to={citationsHref}
            className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 no-underline"
          >
            <FileText className="h-4 w-4" aria-hidden="true" />
            View Evidence &amp; Citations
          </Link>
        </div>
      </div>

      <article className="card">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-teal-700">
              Case Review Details
            </p>
            <h2 className="mb-0.5 text-xl font-bold text-slate-900">
              {displayText(caseInfo.case_number)}
            </h2>
            <p className="text-xs text-slate-600">
              Package: <strong>{displayText(caseInfo.package_code)}</strong> · Confidence:{' '}
              <strong>{scoreDisplay}</strong>
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={caseInfo.case_status || caseInfo.pipeline_stage || 'UNKNOWN'} />
            {activeDetail.reviewer_decision?.decision ? (
              <StatusBadge
                status={activeDetail.reviewer_decision.decision}
                label={activeDetail.reviewer_decision.decision_label}
              />
            ) : null}
          </div>
        </div>

        {error ? (
          <p
            className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm font-semibold text-rose-800"
            role="alert"
          >
            {error}
          </p>
        ) : null}
      </article>

      {activeSection === 'case' ? (
        <article className="card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
            <h2 className="mb-0">Case Information</h2>
            <StatusBadge status={caseInfo.case_status || caseInfo.pipeline_stage || 'UNKNOWN'} />
          </div>
          <dl className="detail-grid">
            <div className="detail-item">
              <dt>Case Number</dt>
              <dd>{displayText(caseInfo.case_number)}</dd>
            </div>
            <div className="detail-item">
              <dt>Package Code</dt>
              <dd>{displayText(caseInfo.package_code)}</dd>
            </div>
            <div className="detail-item">
              <dt>Submission Date</dt>
              <dd>{formatTimestamp(caseInfo.created_at)}</dd>
            </div>
            <div className="detail-item">
              <dt>Current Case Status</dt>
              <dd>
                <StatusBadge status={caseInfo.case_status || caseInfo.pipeline_stage || 'UNKNOWN'} />
              </dd>
            </div>
            <div className="detail-item sm:col-span-2">
              <dt>Admissibility Confidence Score</dt>
              <dd className="font-bold">{scoreDisplay}</dd>
            </div>
          </dl>
        </article>
      ) : null}

      {activeSection === 'policy' ? (
        <article className="card space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-3">
            <h2 className="mb-0">Policy Information</h2>
            <StatusBadge
              status={policyMissing ? 'MISSING_DOCUMENTS' : 'APPROVED'}
              label={
                policyMissing
                  ? 'Policy Information Incomplete'
                  : `${policy.approved_clauses_count} Approved Clause(s)`
              }
            />
          </div>

          <dl className="detail-grid">
            <div className="detail-item">
              <dt>Insurance Company</dt>
              <dd>{displayText(policy.insurer || caseInfo.insurer_name)}</dd>
            </div>
            <div className="detail-item">
              <dt>Policy Name / Product</dt>
              <dd>{displayText(policy.product)}</dd>
            </div>
            <div className="detail-item">
              <dt>Policy Number</dt>
              <dd>{displayText(caseInfo.policy_number)}</dd>
            </div>
            <div className="detail-item">
              <dt>Policy Version</dt>
              <dd>{displayText(policy.version)}</dd>
            </div>
            <div className="detail-item">
              <dt>Policy Effective Date</dt>
              <dd>{displayText(policy.effective_from)}</dd>
            </div>
            <div className="detail-item">
              <dt>Policy Expiry Date</dt>
              <dd>{displayText(policy.effective_to)}</dd>
            </div>
            <div className="detail-item">
              <dt>Sum Insured</dt>
              <dd>{displayText(caseInfo.sum_insured)}</dd>
            </div>
            <div className="detail-item">
              <dt>Monetary limits</dt>
              <dd>Not assessed by this review</dd>
            </div>
            <div className="detail-item">
              <dt>Package / Benefit Information</dt>
              <dd>{policyPackageInfo}</dd>
            </div>
            <div className="detail-item sm:col-span-2">
              <dt>Relevant Policy Categories</dt>
              <dd>{formatList(policy.categories, null)}</dd>
            </div>
          </dl>
        </article>
      ) : null}

      {activeSection === 'hospital' ? (
        <article className="card space-y-4">
          <div className="border-b border-slate-100 pb-3">
            <h2 className="mb-0">Hospital &amp; Admission Information</h2>
          </div>
          <dl className="detail-grid">
            <div className="detail-item">
              <dt>Hospital Name</dt>
              <dd>{displayText(caseInfo.hospital_name)}</dd>
            </div>
            <div className="detail-item">
              <dt>Hospital Registration Number</dt>
              <dd>{displayText(caseInfo.hospital_reg_no)}</dd>
            </div>
            <div className="detail-item">
              <dt>Admission Date</dt>
              <dd>{displayText(caseInfo.admission_date)}</dd>
            </div>
            <div className="detail-item">
              <dt>Discharge Date</dt>
              <dd>{displayText(caseInfo.discharge_date)}</dd>
            </div>
            <div className="detail-item sm:col-span-2">
              <dt>Diagnosis</dt>
              <dd>{formatList(caseInfo.diagnoses, caseInfo.primary_diagnosis)}</dd>
            </div>
            <div className="detail-item sm:col-span-2">
              <dt>Procedure / Treatment Information</dt>
              <dd>{formatList(caseInfo.procedures, caseInfo.requested_procedure)}</dd>
            </div>
          </dl>
        </article>
      ) : null}

      {activeSection === 'findings' ? (
        <div className="space-y-4">
          <EvidenceFindingsSection
            team2Matching={activeDetail.team2_matching}
            caseStatus={caseInfo.case_status}
            evaluationNote={activeDetail.evaluation_note}
          />
          <article className="card flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-bold text-slate-900 mb-0.5">
                Source Documents &amp; Evidence Citations
              </h3>
              <p className="text-xs text-slate-600">
                Inspect evidence citations in the Citation Window section for this case.
              </p>
            </div>
            <Link
              to={citationsHref}
              className="inline-flex items-center gap-1.5 secondary-button button-link text-sm"
            >
              <FileText className="h-4 w-4" aria-hidden="true" />
              View Evidence &amp; Citations
            </Link>
          </article>
        </div>
      ) : null}

      {activeSection === 'confidence' ? (
        <ConfidenceScoreCard
          confidence={activeDetail.team4_confidence}
          evaluationNote={activeDetail.evaluation_note}
          caseStatus={caseInfo.case_status}
        />
      ) : null}

      <div hidden={activeSection !== 'decision'}>
        <ReviewerDecisionSection
          key={`${caseId}:${activeDetail.evaluation_id}`}
          caseId={caseInfo.case_id || caseId}
          evaluationId={activeDetail.evaluation_id}
          ready={caseInfo.case_status === 'READY_FOR_REVIEW'}
          mayApprove={caseInfo.policy_verification_status === 'SUPPORTS_COVERAGE' &&
            !activeDetail.team4_confidence?.flags?.length && !activeDetail.team2_matching?.policy_verification?.missing_evidence?.length}
          note={activeDetail.evaluation_note}
          decisionRecord={activeDetail.reviewer_decision}
          readOnlyDemo={IS_DEV_SAMPLE_MODE}
          onDecisionSaved={(record) => {
            setDetail((prev) => (prev?.case?.case_id === caseId && prev?.evaluation_id === record.evaluation_id ? { ...prev, reviewer_decision: record } : prev))
          }}
        />
      </div>

      {activeSection === 'citations' ? (
        IS_DEV_SAMPLE_MODE || activeDetail.evaluation_id ? (
          <CitationWindowSection caseNumber={caseInfo.case_number} caseId={IS_DEV_SAMPLE_MODE ? null : caseInfo.case_id}
            evaluationId={activeDetail.evaluation_id} />
        ) : <p role="status">{activeDetail.evaluation_note || 'Waiting for evidence publication.'}</p>
      ) : null}
    </section>
  )
}
