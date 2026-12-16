import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { RefreshCw } from 'lucide-react'
import TextCorrectionCard from '../../components/uploader/TextCorrectionCard'
import { fetchUncertainBlocks, submitOcrBlockCorrection } from '../../services/uploaderService'

export default function TextCorrectionsQueuePage() {
  const [blocks, setBlocks] = useState([])
  const [loading, setLoading] = useState(true)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setError('')
    try {
      const data = await fetchUncertainBlocks()
      setBlocks(data)
    } catch (err) {
      setError(err.message || 'Unable to load uncertain OCR blocks.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    async function init() {
      try {
        const data = await fetchUncertainBlocks()
        if (active) {
          setBlocks(data)
          setError('')
        }
      } catch (err) {
        if (active) setError(err.message || 'Unable to load uncertain OCR blocks.')
      } finally {
        if (active) setLoading(false)
      }
    }
    init()
    return () => {
      active = false
    }
  }, [])

  async function handleSubmitCorrection(block, action, correctedText) {
    setNotice('')
    await submitOcrBlockCorrection(block.task_id || block.block_id, {
      task_id: block.task_id,
      case_id: block.case_id,
      doc_id: block.doc_id,
      page_number: block.page_number,
      block_id: block.block_id,
      action,
      corrected_text: action === 'EDIT' ? correctedText : '',
    })
    setNotice(
      action === 'UNREADABLE'
        ? `Block #${block.block_id} marked unreadable and routed for reviewer exception.`
        : `Saved OCR correction for ${block.file_name} (page ${block.page_number}, block #${block.block_id}).`,
    )
    await load()
  }

  return (
    <section className="page space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-600">
          Review only uncertain OCR words/blocks requiring confirmation or correction. Original OCR text is preserved for audit.
        </p>
        <button type="button" onClick={load} className="inline-flex items-center gap-1.5 secondary-button text-sm">
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          Refresh
        </button>
      </div>

      {notice ? (
        <p className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm font-medium text-emerald-900" role="status">
          {notice}
        </p>
      ) : null}
      {error ? (
        <p className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm font-semibold text-rose-800" role="alert">
          {error}
        </p>
      ) : null}

      {loading ? (
        <article className="card">
          <p className="text-sm text-slate-500">Loading uncertain OCR blocks…</p>
        </article>
      ) : blocks.length === 0 ? (
        <article className="card">
          <p className="text-sm font-semibold text-slate-700">No uncertain text blocks pending correction.</p>
          <p className="mt-1 text-xs text-slate-500">
            All uploaded documents either passed confidence thresholds or have already been verified.
          </p>
        </article>
      ) : (
        <div className="space-y-3">
          {blocks.map((block) => (
            <div key={`${block.doc_id}:${block.page_number}:${block.block_id}`} className="space-y-1">
              <div className="flex justify-end">
                <Link to={`/cases/${block.case_id}?tab=corrections`} className="text-xs font-semibold text-teal-700 hover:underline">
                  Open Case {block.case_number} Workspace
                </Link>
              </div>
              <TextCorrectionCard block={block} onSubmitCorrection={handleSubmitCorrection} />
            </div>
          ))}
        </div>
      )}
    </section>
  )
}
