const SUPPORTED_SCHEMA_VERSIONS = new Set(['1.0'])

const SEMANTIC_DOC_CATEGORIES = new Set([
  'PRESCRIPTION',
  'LAB_REPORT',
  'DISCHARGE_SUMMARY',
  'CLINICAL_NOTE',
  'CLINICAL_NOTES',
  'CONSENT',
  'OT_NOTES',
  'INVESTIGATION',
])

function isNonEmptyString(value) {
  return typeof value === 'string' && value.trim().length > 0
}

function toPositiveNumber(value) {
  const num = Number(value)
  return Number.isFinite(num) && num > 0 ? num : null
}

function toFiniteNumber(value) {
  const num = Number(value)
  return Number.isFinite(num) ? num : null
}

function inferDocumentTypeFromMeta(fileName, fileType, rawDocType) {
  const lowerName = String(fileName || '').trim().toLowerCase()
  const lowerMime = String(fileType || '').trim().toLowerCase()
  const upperRawType = String(rawDocType || '').trim().toUpperCase()

  if (lowerName.endsWith('.pdf') || lowerMime === 'application/pdf') {
    return { documentType: 'PDF', fileType: 'application/pdf' }
  }
  if (lowerName.endsWith('.png') || lowerMime === 'image/png') {
    return { documentType: 'IMAGE', fileType: 'image/png' }
  }
  if (upperRawType === 'PDF') {
    return { documentType: 'PDF', fileType: lowerMime || 'application/pdf' }
  }
  if (upperRawType === 'IMAGE') {
    return { documentType: 'IMAGE', fileType: lowerMime || 'image/png' }
  }
  return {
    documentType: 'UNKNOWN',
    fileType: isNonEmptyString(fileType) ? String(fileType).trim() : 'application/octet-stream',
  }
}

export function buildViewerRoute({ documentId, caseNumber, pageNumber, citationId }) {
  if (!isNonEmptyString(documentId)) return null
  const params = new URLSearchParams()
  if (isNonEmptyString(caseNumber)) {
    params.set('case', caseNumber.trim())
  }
  if (Number.isInteger(pageNumber) && pageNumber >= 1) {
    params.set('page', String(pageNumber))
  }
  if (isNonEmptyString(citationId)) {
    params.set('citation', citationId.trim())
  }
  const qs = params.toString()
  return `/masked-documents/${encodeURIComponent(documentId.trim())}${qs ? `?${qs}` : ''}`
}

function validateCoordinateSystem(rawCoord) {
  if (!rawCoord || typeof rawCoord !== 'object') {
    return {
      valid: false,
      mode: 'missing',
      geometry: 'bounding_box_and_polygon',
      error: 'Coordinate system metadata is missing; citation highlights cannot be rendered safely.',
    }
  }

  const type = String(rawCoord.type || '').trim().toLowerCase()
  const origin = String(rawCoord.origin || '').trim().toLowerCase()
  const units = String(rawCoord.units || '').trim().toLowerCase()
  const geometry = String(rawCoord.geometry || 'bounding_box_and_polygon').trim().toLowerCase()

  if (origin && origin !== 'top_left') {
    return {
      valid: false,
      mode: 'unsupported',
      geometry,
      error: `Unsupported coordinate origin "${rawCoord.origin}"; expected "top_left".`,
    }
  }

  if (type === 'normalized' && units === 'ratio_0_to_1') {
    return {
      valid: true,
      mode: 'normalized',
      geometry,
      error: null,
    }
  }

  if ((type === 'pixel' || type === 'pixels') && (units === 'px' || units === 'pixel' || units === 'pixels')) {
    return {
      valid: true,
      mode: 'pixels',
      geometry,
      error: null,
    }
  }

  return {
    valid: false,
    mode: 'unsupported',
    geometry,
    error: `Unsupported coordinate system (${rawCoord.type || 'unknown'} / ${rawCoord.units || 'unknown'}).`,
  }
}

function normalizePolygon(rawPolygon, coordMode, pageWidth, pageHeight) {
  if (!Array.isArray(rawPolygon) || rawPolygon.length < 3) {
    return null
  }
  const points = []
  for (const pt of rawPolygon) {
    if (!Array.isArray(pt) || pt.length < 2) return null
    const px = toFiniteNumber(pt[0])
    const py = toFiniteNumber(pt[1])
    if (px === null || py === null) return null

    if (coordMode === 'pixels') {
      if (!pageWidth || !pageHeight) return null
      points.push([px / pageWidth, py / pageHeight])
    } else {
      points.push([px, py])
    }
  }
  return points.length >= 3 ? points : null
}

function normalizeRegion(rawRegion, index, citationId, documentId, pageNumber, coordInfo, pageMeta) {
  if (!rawRegion || typeof rawRegion !== 'object') {
    return null
  }
  if (!coordInfo.valid) {
    return null
  }

  const pageWidth = pageMeta?.width_px || null
  const pageHeight = pageMeta?.height_px || null

  let x = toFiniteNumber(rawRegion.x)
  let y = toFiniteNumber(rawRegion.y)
  let width = toFiniteNumber(rawRegion.width)
  let height = toFiniteNumber(rawRegion.height)

  if (coordInfo.mode === 'pixels') {
    if (!pageWidth || !pageHeight) {
      return null
    }
    if (x !== null) x = x / pageWidth
    if (y !== null) y = y / pageHeight
    if (width !== null) width = width / pageWidth
    if (height !== null) height = height / pageHeight
  }

  const allowPolygon = coordInfo.geometry.includes('polygon')
  const polygon = allowPolygon
    ? normalizePolygon(rawRegion.polygon, coordInfo.mode, pageWidth, pageHeight)
    : null

  const hasValidRect =
    x !== null && y !== null && width !== null && height !== null && width > 0 && height > 0

  if (!polygon && !hasValidRect) {
    return null
  }

  const blockId = rawRegion.block_id ?? null
  const evidenceId = isNonEmptyString(rawRegion.evidence_id)
    ? rawRegion.evidence_id.trim()
    : `${documentId || 'doc'}:p${pageNumber || 0}:b${blockId ?? index}`

  return {
    evidence_id: evidenceId,
    block_id: blockId,
    x: hasValidRect ? x : null,
    y: hasValidRect ? y : null,
    width: hasValidRect ? width : null,
    height: hasValidRect ? height : null,
    polygon,
  }
}

function pickSafeMaskedPageUrl(rawPage) {
  if (!rawPage || typeof rawPage !== 'object') return null
  if (isNonEmptyString(rawPage.masked_image_url)) {
    return rawPage.masked_image_url.trim()
  }
  // Never fall back to preview_url unless explicitly proven masked; treat preview_url as unsafe.
  if (isNonEmptyString(rawPage.image_url)) {
    const status = String(rawPage.image_status || rawPage.verification_status || '').toUpperCase()
    const isExplicitlyUnmasked =
      status === 'UNMASKED' || status === 'RAW' || rawPage.masked_available === false
    if (!isExplicitlyUnmasked) {
      return rawPage.image_url.trim()
    }
  }
  return null
}

function normalizeDocument(rawDoc, caseNumber, warnings) {
  if (!rawDoc || typeof rawDoc !== 'object') return null

  const documentId = isNonEmptyString(rawDoc.document_id)
    ? rawDoc.document_id.trim()
    : isNonEmptyString(rawDoc.doc_id)
      ? rawDoc.doc_id.trim()
      : null

  if (!documentId) {
    warnings.push('Skipped a document entry missing a document_id.')
    return null
  }

  const fileName = isNonEmptyString(rawDoc.file_name) ? rawDoc.file_name.trim() : 'Untitled document'
  const rawDocType = isNonEmptyString(rawDoc.document_type) ? rawDoc.document_type.trim() : ''
  const { documentType, fileType } = inferDocumentTypeFromMeta(
    fileName,
    rawDoc.file_type,
    rawDocType,
  )

  let docCategory = isNonEmptyString(rawDoc.doc_category) ? rawDoc.doc_category.trim() : null
  if (!docCategory && SEMANTIC_DOC_CATEGORIES.has(rawDocType.toUpperCase())) {
    docCategory = rawDocType.toUpperCase()
  }

  const rawPages = Array.isArray(rawDoc.pages) ? rawDoc.pages : []
  const pages = rawPages
    .map((rawPage, idx) => {
      if (!rawPage || typeof rawPage !== 'object') return null
      const pageNumber = Number.isInteger(Number(rawPage.page_number))
        ? Number(rawPage.page_number)
        : idx + 1
      return {
        page_number: pageNumber,
        image_url: pickSafeMaskedPageUrl(rawPage),
        width_px: toPositiveNumber(rawPage.width_px),
        height_px: toPositiveNumber(rawPage.height_px),
      }
    })
    .filter(Boolean)

  const hasUsableMaskedPage = pages.some((p) => isNonEmptyString(p.image_url))
  let maskedAvailable
  if (typeof rawDoc.masked_available === 'boolean') {
    maskedAvailable = rawDoc.masked_available
  } else {
    maskedAvailable = hasUsableMaskedPage
    if (hasUsableMaskedPage) {
      warnings.push(`Inferred masked availability from masked page artifacts for ${fileName}.`)
    }
  }

  const pageCount = toPositiveNumber(rawDoc.page_count) ?? pages.length

  const rawDownload = rawDoc.download && typeof rawDoc.download === 'object' ? rawDoc.download : null
  const rawDownloadStatus = String(rawDownload?.status || '').trim().toLowerCase()
  const hasDownloadUrl = isNonEmptyString(rawDownload?.download_url)
  const downloadAvailable =
    maskedAvailable && hasDownloadUrl && (rawDownloadStatus === 'available' || rawDownloadStatus === '')

  const download = {
    format: isNonEmptyString(rawDownload?.format) ? rawDownload.format.trim() : null,
    file_name: isNonEmptyString(rawDownload?.file_name) ? rawDownload.file_name.trim() : null,
    download_url: downloadAvailable ? rawDownload.download_url.trim() : null,
    status: downloadAvailable ? 'available' : 'unavailable',
  }

  const viewer = {
    viewer_type: isNonEmptyString(rawDoc.viewer?.viewer_type)
      ? rawDoc.viewer.viewer_type.trim()
      : 'paginated',
    open_url: buildViewerRoute({ documentId, caseNumber, pageNumber: 1 }),
  }

  return {
    document_id: documentId,
    file_name: fileName,
    file_type: fileType,
    document_type: documentType,
    ...(docCategory ? { doc_category: docCategory } : {}),
    page_count: pageCount,
    masked_available: maskedAvailable,
    viewer,
    download,
    pages,
  }
}

function normalizeCitation(rawCit, factKey, citIdx, docById, caseNumber, coordInfo) {
  const citationId = isNonEmptyString(rawCit?.citation_id)
    ? rawCit.citation_id.trim()
    : `local-cit-${factKey}-${citIdx + 1}`

  const documentId = isNonEmptyString(rawCit?.document_id)
    ? rawCit.document_id.trim()
    : isNonEmptyString(rawCit?.doc_id)
      ? rawCit.doc_id.trim()
      : null

  const matchedDoc = documentId ? docById.get(documentId) || null : null
  const pageNumber = Number.isInteger(Number(rawCit?.page_number)) && Number(rawCit?.page_number) >= 1
    ? Number(rawCit.page_number)
    : null

  const matchedPage =
    matchedDoc && pageNumber
      ? matchedDoc.pages.find((p) => p.page_number === pageNumber) || null
      : null

  const fileName = isNonEmptyString(rawCit?.file_name)
    ? rawCit.file_name.trim()
    : matchedDoc?.file_name || 'Unknown document'

  const quote = isNonEmptyString(rawCit?.quote) ? rawCit.quote.trim() : null

  let pageUrl = null
  if (isNonEmptyString(rawCit?.masked_image_url)) {
    pageUrl = rawCit.masked_image_url.trim()
  } else if (matchedPage?.image_url) {
    pageUrl = matchedPage.image_url
  } else if (isNonEmptyString(rawCit?.page_url) && !rawCit.page_url.includes('preview')) {
    pageUrl = rawCit.page_url.trim()
  }

  const rawRegions = Array.isArray(rawCit?.regions) ? rawCit.regions : []
  const regions = rawRegions
    .map((reg, idx) =>
      normalizeRegion(reg, idx, citationId, documentId, pageNumber, coordInfo, matchedPage),
    )
    .filter(Boolean)

  let disabledReason = null
  if (!documentId || !matchedDoc) {
    disabledReason = 'Referenced document is not available in this case.'
  } else if (!matchedDoc.masked_available) {
    disabledReason = 'Masked version of this document is unavailable.'
  } else if (!pageNumber) {
    disabledReason = 'Cited page number is missing or invalid.'
  } else if (!matchedPage) {
    disabledReason = `Page ${pageNumber} does not exist in ${fileName}.`
  } else if (!isNonEmptyString(matchedPage.image_url) && !isNonEmptyString(pageUrl)) {
    disabledReason = 'Masked page image URL is unavailable.'
  }

  let highlightError = null
  if (!coordInfo.valid) {
    highlightError = coordInfo.error
  } else if (rawRegions.length === 0) {
    highlightError = 'Source highlight coordinates are missing for this citation.'
  } else if (regions.length === 0) {
    highlightError = 'Source highlight geometry is invalid or missing page dimensions.'
  }

  return {
    citation_id: citationId,
    document_id: documentId,
    file_name: fileName,
    page_number: pageNumber,
    page_url: pageUrl,
    quote,
    regions,
    navigable: disabledReason === null,
    disabled_reason: disabledReason,
    highlight_error: highlightError,
    viewer_route:
      disabledReason === null
        ? buildViewerRoute({ documentId, caseNumber, pageNumber, citationId })
        : null,
  }
}

export function adaptEvidencePayload(rawPayload, { authoritativeCaseNumber } = {}) {
  if (!rawPayload || typeof rawPayload !== 'object' || Array.isArray(rawPayload)) {
    throw new Error('Evidence payload is empty or invalid.')
  }

  const warnings = []
  const schemaVersion = isNonEmptyString(rawPayload.schema_version)
    ? rawPayload.schema_version.trim()
    : null

  if (!schemaVersion) {
    warnings.push('Schema version is missing; attempting safe rendering using v1.0 defaults.')
  } else if (!SUPPORTED_SCHEMA_VERSIONS.has(schemaVersion)) {
    warnings.push(
      `Unsupported schema_version "${schemaVersion}"; attempting safe rendering with v1.0 compatibility.`,
    )
  }

  const caseNumber = isNonEmptyString(authoritativeCaseNumber)
    ? authoritativeCaseNumber.trim()
    : isNonEmptyString(rawPayload.case_number)
      ? rawPayload.case_number.trim()
      : ''

  const hospital = isNonEmptyString(rawPayload.hospital) ? rawPayload.hospital.trim() : null

  const coordInfo = validateCoordinateSystem(rawPayload.coordinate_system)
  if (!coordInfo.valid && coordInfo.error) {
    warnings.push(coordInfo.error)
  }

  const rawDocs = Array.isArray(rawPayload.documents)
    ? rawPayload.documents
    : Array.isArray(rawPayload.documents_index)
      ? rawPayload.documents_index
      : []

  const documents = rawDocs
    .map((doc) => normalizeDocument(doc, caseNumber, warnings))
    .filter(Boolean)

  const docById = new Map()
  for (const doc of documents) {
    docById.set(doc.document_id, doc)
  }

  const rawFacts = Array.isArray(rawPayload.clinical_facts)
    ? rawPayload.clinical_facts
    : Array.isArray(rawPayload.findings)
      ? rawPayload.findings
      : []

  let missingFactIdCount = 0
  const clinicalFacts = rawFacts
    .map((rawFact, index) => {
      if (!rawFact || typeof rawFact !== 'object') return null

      const hasPersistentFactId = isNonEmptyString(rawFact.fact_id)
      if (!hasPersistentFactId) {
        missingFactIdCount += 1
      }
      const factId = hasPersistentFactId
        ? rawFact.fact_id.trim()
        : `local-fact-${caseNumber || 'case'}-${index + 1}`

      const category = isNonEmptyString(rawFact.category)
        ? rawFact.category.trim()
        : isNonEmptyString(rawFact.type)
          ? rawFact.type.trim()
          : 'CLINICAL_FINDING'

      const name = isNonEmptyString(rawFact.name) ? rawFact.name.trim() : 'Unnamed clinical fact'
      const eventDate = isNonEmptyString(rawFact.event_date) ? rawFact.event_date.trim() : null
      const sourceText = isNonEmptyString(rawFact.source_text) ? rawFact.source_text.trim() : null

      const rawCitations = Array.isArray(rawFact.citations)
        ? rawFact.citations
        : Array.isArray(rawFact.evidence)
          ? rawFact.evidence
          : []

      const citations = rawCitations
        .filter((c) => c && typeof c === 'object')
        .map((cit, cIdx) => normalizeCitation(cit, factId, cIdx, docById, caseNumber, coordInfo))

      return {
        fact_id: factId,
        is_synthetic_fact_id: !hasPersistentFactId,
        category,
        name,
        event_date: eventDate,
        source_text: sourceText,
        is_illustrative: Boolean(rawFact.is_illustrative),
        citations,
      }
    })
    .filter(Boolean)

  if (missingFactIdCount > 0) {
    warnings.push(
      `${missingFactIdCount} clinical fact(s) are missing persistent fact_id values from Team 2; local display keys are used.`,
    )
  }

  return {
    schema_version: schemaVersion || '1.0',
    case_number: caseNumber,
    hospital,
    coordinate_system: rawPayload.coordinate_system
      ? {
          type: rawPayload.coordinate_system.type ?? null,
          origin: rawPayload.coordinate_system.origin ?? null,
          units: rawPayload.coordinate_system.units ?? null,
          reference_image: rawPayload.coordinate_system.reference_image ?? null,
          geometry: rawPayload.coordinate_system.geometry ?? null,
          valid: coordInfo.valid,
          error: coordInfo.error,
        }
      : {
          type: null,
          origin: null,
          units: null,
          reference_image: null,
          geometry: null,
          valid: false,
          error: coordInfo.error,
        },
    clinical_facts: clinicalFacts,
    documents,
    warnings: Array.from(new Set(warnings)),
  }
}
