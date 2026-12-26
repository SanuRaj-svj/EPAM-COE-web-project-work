import { useCallback, useEffect, useId, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { ArrowLeft, RefreshCw, Upload } from 'lucide-react'
import MissingDocumentItemCard from '../../components/uploader/MissingDocumentItemCard'
import PatientPhotoUpload from '../../components/PatientPhotoUpload'
import PageReplacementCard from '../../components/uploader/PageReplacementCard'
import StatusBadge from '../../components/uploader/StatusBadge'
import TextCorrectionCard from '../../components/uploader/TextCorrectionCard'
import { validatePatientPhotoFile } from '../../services/uploadService'
import {
  evaluateCase,
  fetchCaseDetail,
  processJobsNow,
  submitDocumentReplacement,
  submitOcrBlockCorrection,
  submitPageReplacement,
  uploadDocumentsToCase,
  uploadMissingRfiDocument,
} from '../../services/uploaderService'

const TABS = [
  { id: 'overview', label: 'Overview' },
  { id: 'documents', label: 'Uploaded Documents' },
  { id: 'ocr', label: 'OCR Status' },
  { id: 'corrections', label: 'Text Corrections' },
  { id: 'rescans', label: 'Page Rescan Requests' },
  { id: 'rfis', label: 'Missing Documents / RFIs' },
  { id: 'history', label: 'Processing History' },
]

export default function CaseWorkspacePage() {
  const { caseId } = useParams()
  const [searchParams, setSearchParams] = useSearchParams()
  const initialTab = searchParams.get('tab') || 'overview'
  const [activeTab, setActiveTab] = useState(
    TABS.some((t) => t.id === initialTab) ? initialTab : 'overview',
  )

  const [detail, setDetail] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const addDocsInputId = useId()
  const [newFiles, setNewFiles] = useState([])
  const [newPhoto, setNewPhoto] = useState(null)
  const [photoFieldError, setPhotoFieldError] = useState('')
  const [uploadingDocs, setUploadingDocs] = useState(false)

  const [replacingDocId, setReplacingDocId] = useState('')
  const [replaceFile, setReplaceFile] = useState(null)
  const [replaceReason, setReplaceReason] = useState('')
  const [replacingDoc, setReplacingDoc] = useState(false)

  const load = useCallback(async () => {
    setError('')
    try {
      const data = await fetchCaseDetail(caseId)
      setDetail(data)
    } catch (err) {
      setError(err.message || 'Unable to load case details.')
    } finally {
      setLoading(false)
    }
  }, [caseId])

  const hasActiveCaseWork =
    ['PROCESSING', 'PACKAGE_MATCHING'].includes(String(detail?.case?.uploader_status || '').toUpperCase()) ||
    (detail?.jobs || []).some((j) => ['QUEUED', 'RUNNING'].includes(String(j.status || '').toUpperCase()))

  useEffect(() => {
    let active = true
    async function init() {
      try {
        const data = await fetchCaseDetail(caseId)
        if (active) {
          setDetail(data)
          setError('')
        }
      } catch (err) {
        if (active) setError(err.message || 'Unable to load case details.')
      } finally {
        if (active) setLoading(false)
      }
    }
    init()
    return () => {
      active = false
    }
  }, [caseId])

  useEffect(() => {
    if (!caseId || !hasActiveCaseWork) return undefined
    const timer = setInterval(() => {
      if (typeof document === 'undefined' || !document.hidden) {
        load()
      }
    }, 15000)
    return () => clearInterval(timer)
  }, [caseId, hasActiveCaseWork, load])

  function handleSelectTab(tabId) {
    setActiveTab(tabId)
    setSearchParams({ tab: tabId }, { replace: true })
  }

  function handleSelectNewPhoto(file) {
    const errMsg = validatePatientPhotoFile(file)
    if (errMsg) {
      setPhotoFieldError(errMsg)
      return
    }
    setPhotoFieldError('')
    setNewPhoto(file)
  }

  async function handleAddDocuments(e) {
    e.preventDefault()
    if (uploadingDocs || (!newFiles.length && !newPhoto)) return
    setUploadingDocs(true)
    setNotice('')
    setError('')
    setPhotoFieldError('')
    try {
      await uploadDocumentsToCase(caseId, newFiles, { patientPhoto: newPhoto })
      setNewFiles([])
      setNewPhoto(null)
      setNotice('Document(s) uploaded and queued for independent processing.')
      await load()
    } catch (err) {
      setError(err.message || 'Document upload failed.')
    } finally {
      setUploadingDocs(false)
    }
  }

  async function handleSubmitCorrection(block, action, correctedText) {
    setNotice('')
    await submitOcrBlockCorrection(block.task_id || block.block_id, {
      task_id: block.task_id,
      case_id: caseId,
      doc_id: block.doc_id,
      page_number: block.page_number,
      block_id: block.block_id,
      action,
      corrected_text: action === 'EDIT' ? correctedText : '',
    })
    setNotice(
      action === 'UNREADABLE'
        ? `Block #${block.block_id} on page ${block.page_number} marked unreadable for reviewer exception.`
        : `Saved OCR correction for page ${block.page_number} block #${block.block_id}.`,
    )
    await load()
  }

  async function handleSubmitPageReplacement(request, file, reason) {
    setNotice('')
    await submitPageReplacement(request.doc_id, request.page_number, file, reason)
    setNotice(
      `Page ${request.page_number} of ${request.file_name} queued for single-page reprocessing.`,
    )
    await load()
  }

  async function handleReplaceWholeDocument(e) {
    e.preventDefault()
    if (!replacingDocId || !replaceFile) return
    setReplacingDoc(true)
    setError('')
    setNotice('')
    try {
      await submitDocumentReplacement(replacingDocId, replaceFile, replaceReason)
      setReplacingDocId('')
      setReplaceFile(null)
      setReplaceReason('')
      setNotice('Document replacement queued. Unrelated documents were not reprocessed.')
      await load()
    } catch (err) {
      setError(err.message || 'Document replacement failed.')
    } finally {
      setReplacingDoc(false)
    }
  }

  async function handleUploadRfiItem(rfiId, itemId, file) {
    setNotice('')
    await uploadMissingRfiDocument(rfiId, itemId, file)
    setNotice('Missing RFI document uploaded and queued for targeted processing.')
    await load()
  }

  async function handleRunJobsNow() {
    setNotice('')
    setError('')
    try {
      const res = await processJobsNow(caseId)
      setNotice(`Processed ${res.processed?.length || 0} queued job(s) for this case.`)
      await load()
    } catch (err) {
      setError(err.message || 'Failed to process jobs.')
    }
  }

  async function handleReevaluate() {
    setNotice('')
    setError('')
    try {
      await evaluateCase(caseId)
      setNotice('Case completeness and package matching evaluation queued.')
      await load()
    } catch (err) {
      setError(err.message || 'Could not queue evaluation.')
    }
  }

  if (loading) {
    return (
      <section className="page">
        <article className="card">
          <p className="text-sm text-slate-600">Loading case workspace…</p>
        </article>
      </section>
    )
  }

  if (!detail?.case) {
    return (
      <section className="page">
        <article className="card space-y-3">
          <h2>Case Unavailable</h2>
          <p className="text-sm text-rose-700">{error || 'Case not found.'}</p>
          <Link to="/cases" className="secondary-button button-link">
            Back to My Cases
          </Link>
        </article>
      </section>
    )
  }

  const {
    case: caseInfo,
    documents = [],
    uncertain_blocks: uncertainBlocks = [],
    text_corrections: corrections = [],
    rescan_requests: rescanRequests = [],
    rfis = [],
    rfi_items: rfiItems = [],
    jobs = [],
    audit_logs: auditLogs = [],
  } = detail

  const pendingCorrections = uncertainBlocks.filter(
    (b) => (b.task_status || b.verified_status) === 'OPEN',
  )
  const openRescans = rescanRequests.filter((r) =>
    ['OPEN', 'UPLOADED', 'REPROCESSING'].includes(r.status),
  )
  const pendingRfiItems = rfiItems.filter(
    (it) => it.requirement_type === 'MANDATORY' && (it.fulfilment_status || it.status) !== 'VERIFIED',
  )
  const activeRfi = rfis[0] || null
  const activeJobs = jobs.filter((j) => ['QUEUED', 'RUNNING'].includes(j.status))
  const existingPhotoDoc = documents.find(
    (d) => (d.document_kind || d.detected_doc_category) === 'PATIENT_PHOTO',
  ) || null
  const replacingDocItem = documents.find((d) => d.doc_id === replacingDocId) || null
  const canAttachPhotoToCase =
    !existingPhotoDoc ||
    ['FAILED', 'RFI_RESCAN_REQUIRED', 'RFI_BLURRY_SCAN'].includes(
      String(existingPhotoDoc.uploader_status || existingPhotoDoc.processing_status || '').toUpperCase(),
    )

  return (
    <section className="page space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link
          to="/cases"
          className="inline-flex items-center gap-1.5 text-sm font-semibold text-slate-600 hover:text-slate-900 no-underline"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to My Cases
        </Link>

        <div className="flex flex-wrap items-center gap-2">
          {activeJobs.length > 0 ? (
            <button
              type="button"
              onClick={handleRunJobsNow}
              className="secondary-button text-xs"
            >
              Run {activeJobs.length} Queued Job(s) Now
            </button>
          ) : null}
          <button type="button" onClick={handleReevaluate} className="secondary-button text-xs">
            Re-check Completeness
          </button>
          <button
            type="button"
            onClick={load}
            className="inline-flex items-center gap-1.5 secondary-button text-xs"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </button>
        </div>
      </div>

      <article className="card">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-teal-700">
              Case Workspace
            </p>
            <h2 className="text-xl font-bold text-slate-900 mb-1">
              {caseInfo.case_number}
            </h2>
            <p className="text-sm text-slate-600">
              Hospital / Org: <strong>{caseInfo.hospital_reg_no || '—'}</strong> · Patient Ref:{' '}
              <strong>{caseInfo.patient_pseudo_id || '—'}</strong> · Documents:{' '}
              <strong>{documents.length}</strong>
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={caseInfo.uploader_status} />
            <span className="meta-pill">Stage: {caseInfo.pipeline_stage}</span>
          </div>
        </div>

        {notice ? (
          <p className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm font-medium text-emerald-900" role="status">
            {notice}
          </p>
        ) : null}
        {error ? (
          <p className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm font-semibold text-rose-800" role="alert">
            {error}
          </p>
        ) : null}

        <div className="workspace-tablist mt-4" role="tablist" aria-label="Case workspace sections">
          {TABS.map((tab) => {
            const count =
              tab.id === 'corrections'
                ? pendingCorrections.length
                : tab.id === 'rescans'
                  ? openRescans.length
                  : tab.id === 'rfis'
                    ? pendingRfiItems.length
                    : tab.id === 'documents'
                      ? documents.length
                      : 0
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                id={`tab-${tab.id}`}
                aria-selected={activeTab === tab.id}
                className="workspace-tab"
                onClick={() => handleSelectTab(tab.id)}
              >
                {tab.label}
                {count > 0 ? (
                  <span className="ml-1.5 rounded-full bg-slate-100 px-2 py-0.5 text-xs font-bold text-slate-700">
                    {count}
                  </span>
                ) : null}
              </button>
            )
          })}
        </div>
      </article>

      {/* Tab 1: Overview */}
      <div role="tabpanel" aria-labelledby="tab-overview" hidden={activeTab !== 'overview'}>
        <div className="space-y-4">
          <article className="card">
            <h2>Case Summary</h2>
            <dl className="detail-grid">
              <div className="detail-item">
                <dt>Case Number</dt>
                <dd>{caseInfo.case_number}</dd>
              </div>
              <div className="detail-item">
                <dt>Hospital / Organization</dt>
                <dd>{caseInfo.hospital_reg_no || 'Not provided'}</dd>
              </div>
              <div className="detail-item">
                <dt>Patient Pseudo ID</dt>
                <dd>{caseInfo.patient_pseudo_id || 'Not assigned'}</dd>
              </div>
              <div className="detail-item">
                <dt>Matched Package</dt>
                <dd>{caseInfo.package_code || 'Pending evaluation'}</dd>
              </div>
              <div className="detail-item">
                <dt>Primary Diagnosis</dt>
                <dd>{caseInfo.primary_diagnosis || 'Pending extraction'}</dd>
              </div>
              <div className="detail-item">
                <dt>Requested Procedure</dt>
                <dd>{caseInfo.requested_procedure || 'Pending extraction'}</dd>
              </div>
              <div className="detail-item">
                <dt>Patient Photograph</dt>
                <dd>
                  {existingPhotoDoc
                    ? `${existingPhotoDoc.file_name} (${existingPhotoDoc.uploader_status || existingPhotoDoc.processing_status})`
                    : 'Not uploaded'}
                </dd>
              </div>
            </dl>
          </article>

          <article className="card space-y-4">
            <h2>Add Additional Documents to Case</h2>
            <form onSubmit={handleAddDocuments} className="space-y-4">
              {canAttachPhotoToCase ? (
                <PatientPhotoUpload
                  photo={newPhoto}
                  onPhotoSelected={handleSelectNewPhoto}
                  onRemovePhoto={() => {
                    setNewPhoto(null)
                    setPhotoFieldError('')
                  }}
                  error={photoFieldError}
                  existingPhotoDoc={existingPhotoDoc}
                  disabled={uploadingDocs}
                  title="Section A: Patient Photograph"
                />
              ) : (
                <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-900">
                  Patient Photograph already attached (<strong>{existingPhotoDoc.file_name}</strong> ·{' '}
                  {existingPhotoDoc.uploader_status}). To update it, use <strong>Replace Entire Doc</strong> in the Uploaded Documents tab.
                </div>
              )}

              <div className="flex flex-wrap items-end gap-3 border-t border-slate-100 pt-3">
                <div className="min-w-64 flex-1">
                  <label htmlFor={addDocsInputId} className="block text-xs font-semibold text-slate-700 mb-1">
                    Section B: Other Medical Documents (PDF, PNG, JPG, JPEG)
                  </label>
                  <input
                    id={addDocsInputId}
                    type="file"
                    multiple
                    accept=".pdf,.png,.jpg,.jpeg"
                    onChange={(e) => setNewFiles(Array.from(e.target.files || []))}
                    className="block w-full text-sm text-slate-700 file:mr-3 file:rounded-md file:border file:border-slate-300 file:bg-slate-50 file:px-3 file:py-1.5 file:text-xs file:font-semibold"
                  />
                </div>
                <button
                  type="submit"
                  disabled={uploadingDocs || (newFiles.length === 0 && !newPhoto)}
                  className="inline-flex items-center gap-1.5 primary-button"
                >
                  <Upload className="h-4 w-4" aria-hidden="true" />
                  {uploadingDocs ? 'Uploading…' : 'Upload to Case'}
                </button>
              </div>
            </form>
          </article>
        </div>
      </div>

      {/* Tab 2: Uploaded Documents */}
      <div role="tabpanel" aria-labelledby="tab-documents" hidden={activeTab !== 'documents'}>
        <div className="space-y-4">
          <article className="card">
            <div className="card-header-row">
              <h2 id="case-docs-heading">Uploaded Documents</h2>
              <span className="meta-pill">{documents.length} document(s)</span>
            </div>

            {documents.length === 0 ? (
              <p className="text-sm text-slate-500">No documents uploaded yet.</p>
            ) : (
              <div className="table-wrapper" tabIndex={0} role="region" aria-labelledby="case-docs-heading">
                <table className="docs-table">
                  <caption>Documents in case {caseInfo.case_number}</caption>
                  <thead>
                    <tr>
                      <th scope="col">Document Name</th>
                      <th scope="col">Category</th>
                      <th scope="col">Pages</th>
                      <th scope="col">Source</th>
                      <th scope="col">Status</th>
                      <th scope="col">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {documents.map((doc) => (
                      <tr key={doc.doc_id}>
                        <th scope="row">{doc.file_name}</th>
                        <td>
                          {(doc.document_kind || doc.detected_doc_category) === 'PATIENT_PHOTO' ? (
                            <span className="inline-flex items-center rounded-full border border-teal-200 bg-teal-50 px-2.5 py-0.5 text-xs font-bold text-teal-800">
                              Patient Photograph
                            </span>
                          ) : (
                            doc.detected_doc_category || doc.document_type || '—'
                          )}
                        </td>
                        <td>{doc.total_pages || '—'}</td>
                        <td>{doc.has_active_processed_file ? 'Processed Active' : 'Original'}</td>
                        <td><StatusBadge status={doc.uploader_status} /></td>
                        <td>
                          <button
                            type="button"
                            className="secondary-button text-xs"
                            onClick={() => setReplacingDocId(doc.doc_id)}
                          >
                            Replace Entire Doc
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </article>

          {replacingDocId ? (
            <article className="card border-orange-200 bg-orange-50/40">
              <h2>Replace Entire Document</h2>
              <p className="text-xs text-slate-600 mb-3">
                Only the selected document will be replaced and reprocessed. Sibling documents remain untouched.
              </p>
              <form onSubmit={handleReplaceWholeDocument} className="space-y-3">
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label htmlFor="replace-doc-file" className="block text-xs font-semibold text-slate-700 mb-1">
                      New Document File
                    </label>
                    <input
                      id="replace-doc-file"
                      type="file"
                      accept={
                        (replacingDocItem?.document_kind || replacingDocItem?.detected_doc_category) === 'PATIENT_PHOTO'
                          ? '.jpg,.jpeg,.png,image/jpeg,image/png'
                          : '.pdf,.png,.jpg,.jpeg'
                      }
                      onChange={(e) => setReplaceFile(e.target.files?.[0] || null)}
                      className="block w-full text-sm text-slate-700"
                    />
                  </div>
                  <div>
                    <label htmlFor="replace-doc-reason" className="block text-xs font-semibold text-slate-700 mb-1">
                      Reason for Replacement
                    </label>
                    <input
                      id="replace-doc-reason"
                      type="text"
                      value={replaceReason}
                      onChange={(e) => setReplaceReason(e.target.value)}
                      placeholder="e.g. Corrupted scan / wrong document uploaded"
                      className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
                    />
                  </div>
                </div>
                <div className="flex gap-2">
                  <button
                    type="submit"
                    disabled={replacingDoc || !replaceFile}
                    className="primary-button text-sm"
                  >
                    {replacingDoc ? 'Replacing…' : 'Confirm Document Replacement'}
                  </button>
                  <button
                    type="button"
                    className="secondary-button text-sm"
                    onClick={() => setReplacingDocId('')}
                  >
                    Cancel
                  </button>
                </div>
              </form>
            </article>
          ) : null}
        </div>
      </div>

      {/* Tab 3: OCR Status */}
      <div role="tabpanel" aria-labelledby="tab-ocr" hidden={activeTab !== 'ocr'}>
        <div className="space-y-4">
          {documents.map((doc) => (
            <article key={doc.doc_id} className="card">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                <div>
                  <h3 className="text-base font-bold text-slate-900">{doc.file_name}</h3>
                  <p className="text-xs text-slate-500">
                    Avg Confidence: {doc.avg_ocr_confidence != null ? Number(doc.avg_ocr_confidence).toFixed(2) : '—'} ·{' '}
                    Uncertain Blocks: {doc.pending_uncertain_count || 0}
                  </p>
                </div>
                <StatusBadge status={doc.uploader_status} />
              </div>

              {doc.pages?.length ? (
                <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                  {doc.pages.map((pg) => (
                    <div
                      key={pg.page_id || pg.page_number}
                      className={`rounded-lg border p-3 text-xs ${
                        pg.page_action === 'TRIGGER_PAGE_RFI_RESCAN'
                          ? 'border-orange-300 bg-orange-50'
                          : 'border-slate-200 bg-slate-50'
                      }`}
                    >
                      <div className="flex items-center justify-between mb-1">
                        <span className="font-bold text-slate-900">
                          Page {pg.page_number}
                        </span>
                        <StatusBadge status={pg.page_status} />
                      </div>
                      <p className="text-slate-600">
                        Sharpness: {pg.quality_metrics?.sharpness ?? '—'} · Contrast: {pg.quality_metrics?.contrast ?? '—'}
                      </p>
                      <p className="text-slate-600 mt-0.5">
                        Blocks: {pg.block_count ?? 0} ({pg.uncertain_block_count ?? 0} uncertain)
                      </p>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-slate-500">Page-level OCR metrics will appear once OCR completes.</p>
              )}
            </article>
          ))}
        </div>
      </div>

      {/* Tab 4: Text Corrections */}
      <div role="tabpanel" aria-labelledby="tab-corrections" hidden={activeTab !== 'corrections'}>
        <div className="space-y-4">
          {uncertainBlocks.length === 0 ? (
            <article className="card">
              <p className="text-sm text-slate-600">
                No uncertain OCR text blocks currently require correction for this case.
              </p>
            </article>
          ) : (
            uncertainBlocks.map((block) => (
              <TextCorrectionCard
                key={`${block.doc_id}:${block.page_number}:${block.block_id}`}
                block={block}
                onSubmitCorrection={handleSubmitCorrection}
              />
            ))
          )}

          {corrections.length > 0 ? (
            <article className="card">
              <h2>Saved OCR Correction History</h2>
              <div className="table-wrapper mt-2" tabIndex={0} role="region" aria-label="Correction history">
                <table className="docs-table">
                  <caption>Audit history of OCR text corrections</caption>
                  <thead>
                    <tr>
                      <th scope="col">Page / Block</th>
                      <th scope="col">Original OCR</th>
                      <th scope="col">Status</th>
                      <th scope="col">Corrected Value</th>
                      <th scope="col">Resolved At</th>
                    </tr>
                  </thead>
                  <tbody>
                    {corrections.map((c) => (
                      <tr key={c.task_id}>
                        <th scope="row">p{c.page_number} #{c.block_id}</th>
                        <td><code>{c.original_text}</code></td>
                        <td><StatusBadge status={c.task_status} /></td>
                        <td>{c.corrected_text || <span className="italic text-slate-400">Unreadable</span>}</td>
                        <td>{c.resolved_at ? new Date(c.resolved_at).toLocaleString() : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </article>
          ) : null}
        </div>
      </div>

      {/* Tab 5: Page Rescan Requests */}
      <div role="tabpanel" aria-labelledby="tab-rescans" hidden={activeTab !== 'rescans'}>
        <div className="space-y-4">
          {rescanRequests.length === 0 ? (
            <article className="card">
              <p className="text-sm text-slate-600">
                No poor-quality page rescan requests for this case.
              </p>
            </article>
          ) : (
            rescanRequests.map((req) => (
              <PageReplacementCard
                key={req.rescan_id}
                request={req}
                onSubmitReplacement={handleSubmitPageReplacement}
              />
            ))
          )}
        </div>
      </div>

      {/* Tab 6: Missing Documents / RFIs */}
      <div role="tabpanel" aria-labelledby="tab-rfis" hidden={activeTab !== 'rfis'}>
        <div className="space-y-4">
          {activeRfi ? (
            <article className="card">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="mb-0">Active RFI Summary</h2>
                  <p className="text-sm text-slate-600 mt-1">
                    Package: <strong>{activeRfi.matched_package_code || 'Unmatched'}</strong> ·{' '}
                    {activeRfi.rfi_message || 'Document verification status'}
                  </p>
                </div>
                <StatusBadge status={activeRfi.rfi_status} />
              </div>
            </article>
          ) : null}

          {rfiItems.length === 0 ? (
            <article className="card">
              <p className="text-sm text-slate-600">
                No missing-document RFI requirements are currently open for this case.
              </p>
            </article>
          ) : (
            <div className="space-y-3">
              {rfiItems.map((item) => (
                <MissingDocumentItemCard
                  key={item.item_id}
                  item={item}
                  rfiId={item.rfi_id}
                  onUploadItem={handleUploadRfiItem}
                />
              ))}
            </div>
          )}

        </div>
      </div>

      {/* Tab 7: Processing History */}
      <div role="tabpanel" aria-labelledby="tab-history" hidden={activeTab !== 'history'}>
        <div className="space-y-4">
          <article className="card">
            <h2 id="jobs-table-heading">Background Processing Jobs</h2>
            {jobs.length === 0 ? (
              <p className="text-sm text-slate-500">No jobs recorded yet.</p>
            ) : (
              <div className="table-wrapper" tabIndex={0} role="region" aria-labelledby="jobs-table-heading">
                <table className="docs-table">
                  <caption>Processing job queue history</caption>
                  <thead>
                    <tr>
                      <th scope="col">Job Type</th>
                      <th scope="col">Target</th>
                      <th scope="col">Status</th>
                      <th scope="col">Retries</th>
                      <th scope="col">Error</th>
                    </tr>
                  </thead>
                  <tbody>
                    {jobs.map((j) => (
                      <tr key={j.job_id}>
                        <th scope="row">{j.job_type}</th>
                        <td>
                          {j.page_number ? `Page ${j.page_number}` : j.doc_id ? `Doc ${j.doc_id.slice(0, 8)}…` : 'Case'}
                        </td>
                        <td><StatusBadge status={j.status} /></td>
                        <td>{j.retry_count}</td>
                        <td className="text-xs text-rose-700">{j.error_message || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </article>

          <article className="card">
            <h2>Uploader Audit Trail</h2>
            {auditLogs.length === 0 ? (
              <p className="text-sm text-slate-500">No audit events recorded yet.</p>
            ) : (
              <ul className="result-list">
                {auditLogs.map((a) => (
                  <li key={a.audit_id}>
                    <div>
                      <strong>{a.action}</strong> · {a.actor_id || 'SYSTEM'}
                      {a.doc_id ? ` · Doc ${String(a.doc_id).slice(0, 8)}…` : ''}
                    </div>
                    <span>{a.created_at ? new Date(a.created_at).toLocaleString() : ''}</span>
                  </li>
                ))}
              </ul>
            )}
          </article>
        </div>
      </div>
    </section>
  )
}
