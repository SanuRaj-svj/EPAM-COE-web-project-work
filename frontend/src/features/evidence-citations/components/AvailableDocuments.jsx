import { Download, ExternalLink, FileText, Image as ImageIcon, ShieldCheck } from 'lucide-react'
import { EvidenceEmptyState } from './EvidenceStates'

export default function AvailableDocuments({ documents = [] }) {
  return (
    <div className="ec-panel">
      <div className="ec-panel-header">
        <div className="flex items-center gap-2">
          <h3 className="text-sm font-bold text-slate-900">Available Documents</h3>
          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
            <ShieldCheck className="h-3 w-3" aria-hidden="true" />
            Masked Only
          </span>
        </div>
        <span className="text-xs font-medium text-slate-600">{documents.length} document(s)</span>
      </div>

      {documents.length === 0 ? (
        <div className="p-4">
          <EvidenceEmptyState
            title="No masked documents available"
            description="No masked source documents were returned for this case."
          />
        </div>
      ) : (
        <div className="divide-y divide-slate-100">
          {documents.map((doc) => {
            const isPdf = doc.document_type === 'PDF'
            const Icon = isPdf ? FileText : ImageIcon
            const pageMeta = isPdf
              ? `${doc.page_count} ${doc.page_count === 1 ? 'page' : 'pages'}`
              : doc.page_count > 1
                ? `${doc.page_count} pages`
                : 'PNG image'

            const canOpen = Boolean(doc.masked_available && doc.viewer?.open_url)
            const canDownload = Boolean(
              doc.masked_available &&
                doc.download?.status === 'available' &&
                doc.download?.download_url,
            )

            return (
              <div
                key={doc.document_id}
                className="flex flex-wrap items-center justify-between gap-3 px-4 py-3"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-slate-50 text-teal-700">
                    <Icon className="h-4 w-4" aria-hidden="true" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-slate-900 truncate">{doc.file_name}</p>
                    <p className="text-xs text-slate-500">
                      {pageMeta}
                      {doc.doc_category ? ` · ${doc.doc_category.replace(/_/g, ' ')}` : ''}
                      {!doc.masked_available ? ' · Masked version unavailable' : ''}
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {canOpen ? (
                    <a
                      href={doc.viewer.open_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="secondary-button button-link inline-flex items-center gap-1.5 text-xs"
                      aria-label={`Open ${doc.file_name} in new tab`}
                    >
                      <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                      Open
                    </a>
                  ) : (
                    <span
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-100 px-3 py-1.5 text-xs font-semibold text-slate-400 cursor-not-allowed"
                      title="Masked document viewer is unavailable"
                      aria-disabled="true"
                    >
                      <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                      Open unavailable
                    </span>
                  )}

                  {canDownload ? (
                    <a
                      href={doc.download.download_url}
                      download={doc.download.file_name || doc.file_name}
                      className="secondary-button button-link inline-flex items-center gap-1.5 text-xs"
                      aria-label={`Download masked version of ${doc.file_name}`}
                    >
                      <Download className="h-3.5 w-3.5" aria-hidden="true" />
                      Download masked version
                    </a>
                  ) : (
                    <span
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-100 px-3 py-1.5 text-xs font-semibold text-slate-400 cursor-not-allowed"
                      title="Masked download is unavailable for this document"
                      aria-disabled="true"
                    >
                      <Download className="h-3.5 w-3.5" aria-hidden="true" />
                      Download unavailable
                    </span>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
