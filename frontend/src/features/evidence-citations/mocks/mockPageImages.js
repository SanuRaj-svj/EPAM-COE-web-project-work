function escapeXml(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;')
}

/**
 * Generates a clearly marked synthetic masked page SVG data URL for mock/demo mode only.
 * Places citation quotes at their exact normalized coordinates so SVG highlight alignment can be verified.
 */
export function createSyntheticMaskedPageUrl({
  fileName,
  pageNumber,
  pageCount,
  widthPx = 1241,
  heightPx = 1754,
  caseNumber,
  hospital,
  highlights = [],
}) {
  const w = widthPx
  const h = heightPx
  const scale = w / 1241

  const quoteBlocks = highlights
    .map((item) => {
      const rx = Math.round((item.x ?? 0.12) * w)
      const ry = Math.round((item.y ?? 0.34) * h)
      const rw = Math.round((item.width ?? 0.65) * w)
      const rh = Math.round((item.height ?? 0.04) * h)
      const fontSize = Math.max(18, Math.round(rh * 0.52))
      const textY = ry + Math.round(rh * 0.7)
      return `
        <g>
          <rect x="${rx}" y="${ry}" width="${rw}" height="${rh}" rx="${Math.round(4 * scale)}" fill="#f8fafc" stroke="#cbd5e1" stroke-width="${Math.max(1, Math.round(scale))}" />
          <text x="${rx + Math.round(10 * scale)}" y="${textY}" font-family="Segoe UI, system-ui, sans-serif" font-size="${fontSize}" font-weight="600" fill="#0f172a">${escapeXml(item.quote)}</text>
        </g>`
    })
    .join('\n')

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">
  <rect width="${w}" height="${h}" fill="#ffffff" />
  <rect x="${Math.round(40 * scale)}" y="${Math.round(40 * scale)}" width="${w - Math.round(80 * scale)}" height="${h - Math.round(80 * scale)}" fill="none" stroke="#cbd5e1" stroke-width="${Math.round(2 * scale)}" />
  <rect x="${Math.round(40 * scale)}" y="${Math.round(40 * scale)}" width="${w - Math.round(80 * scale)}" height="${Math.round(120 * scale)}" fill="#f1f5f9" />
  <text x="${Math.round(72 * scale)}" y="${Math.round(92 * scale)}" font-family="Segoe UI, system-ui, sans-serif" font-size="${Math.round(28 * scale)}" font-weight="700" fill="#0c2340">${escapeXml(hospital || 'Synthetic Hospital')}</text>
  <text x="${Math.round(72 * scale)}" y="${Math.round(130 * scale)}" font-family="Segoe UI, system-ui, sans-serif" font-size="${Math.round(18 * scale)}" fill="#475569">Document: ${escapeXml(fileName)} · Page ${pageNumber} of ${pageCount} · Case: ${escapeXml(caseNumber)}</text>
  <rect x="${w - Math.round(420 * scale)}" y="${Math.round(68 * scale)}" width="${Math.round(350 * scale)}" height="${Math.round(40 * scale)}" rx="${Math.round(6 * scale)}" fill="#fef3c7" stroke="#f59e0b" stroke-width="${Math.round(1.5 * scale)}" />
  <text x="${w - Math.round(402 * scale)}" y="${Math.round(94 * scale)}" font-family="Segoe UI, system-ui, sans-serif" font-size="${Math.round(16 * scale)}" font-weight="700" fill="#92400e">SYNTHETIC MOCK MASKED PAGE</text>

  <text x="${Math.round(72 * scale)}" y="${Math.round(220 * scale)}" font-family="Segoe UI, system-ui, sans-serif" font-size="${Math.round(20 * scale)}" fill="#334155">Patient Name: </text>
  <rect x="${Math.round(225 * scale)}" y="${Math.round(196 * scale)}" width="${Math.round(220 * scale)}" height="${Math.round(30 * scale)}" fill="#0f172a" />
  <text x="${Math.round(238 * scale)}" y="${Math.round(218 * scale)}" font-family="monospace" font-size="${Math.round(16 * scale)}" fill="#ffffff">[REDACTED_NAME]</text>

  <text x="${Math.round(520 * scale)}" y="${Math.round(220 * scale)}" font-family="Segoe UI, system-ui, sans-serif" font-size="${Math.round(20 * scale)}" fill="#334155">MRN: </text>
  <rect x="${Math.round(585 * scale)}" y="${Math.round(196 * scale)}" width="${Math.round(190 * scale)}" height="${Math.round(30 * scale)}" fill="#0f172a" />
  <text x="${Math.round(598 * scale)}" y="${Math.round(218 * scale)}" font-family="monospace" font-size="${Math.round(16 * scale)}" fill="#ffffff">[REDACTED_ID]</text>

  <line x1="${Math.round(72 * scale)}" y1="${Math.round(260 * scale)}" x2="${w - Math.round(72 * scale)}" y2="${Math.round(260 * scale)}" stroke="#e2e8f0" stroke-width="${Math.round(2 * scale)}" />
  <text x="${Math.round(72 * scale)}" y="${Math.round(310 * scale)}" font-family="Segoe UI, system-ui, sans-serif" font-size="${Math.round(22 * scale)}" font-weight="700" fill="#0f766e">Clinical Observations (De-identified Demo Content)</text>

  ${quoteBlocks}

  <text x="${Math.round(72 * scale)}" y="${h - Math.round(75 * scale)}" font-family="Segoe UI, system-ui, sans-serif" font-size="${Math.round(16 * scale)}" fill="#64748b">Synthetic demo fixture for Team 3 SVG highlight alignment testing · Not real patient evidence</text>
</svg>`

  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`
}

export function hydrateMockPayloadWithSyntheticImages(payload) {
  if (!payload || typeof payload !== 'object') return payload
  const cloned = structuredClone(payload)
  const facts = Array.isArray(cloned.clinical_facts) ? cloned.clinical_facts : []
  const docs = Array.isArray(cloned.documents) ? cloned.documents : []

  for (const doc of docs) {
    const pages = Array.isArray(doc.pages) ? doc.pages : []
    for (const page of pages) {
      if (doc.masked_available === false || page.image_url === null) {
        continue
      }
      const highlights = []
      for (const fact of facts) {
        for (const cit of fact.citations || []) {
          if (cit.document_id === doc.document_id && Number(cit.page_number) === Number(page.page_number)) {
            for (const reg of cit.regions || []) {
              highlights.push({
                x: reg.x,
                y: reg.y,
                width: reg.width,
                height: reg.height,
                quote: cit.quote || fact.name,
              })
            }
          }
        }
      }
      page.image_url = createSyntheticMaskedPageUrl({
        fileName: doc.file_name,
        pageNumber: page.page_number,
        pageCount: doc.page_count || pages.length,
        widthPx: page.width_px || 1241,
        heightPx: page.height_px || 1754,
        caseNumber: cloned.case_number,
        hospital: cloned.hospital,
        highlights,
      })
    }
    if (doc.download?.status?.toLowerCase() === 'available' && pages[0]?.image_url) {
      doc.download.download_url = pages[0].image_url
    }
  }
  return cloned
}
