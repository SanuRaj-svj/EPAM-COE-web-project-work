import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { adaptEvidencePayload, buildViewerRoute } from '../services/evidenceAdapter.js'
import { hydrateMockPayloadWithSyntheticImages } from '../mocks/mockPageImages.js'

const __dirname = path.dirname(fileURLToPath(import.meta.url))

function loadJson(relativePath) {
  const fullPath = path.resolve(__dirname, relativePath)
  return JSON.parse(fs.readFileSync(fullPath, 'utf8'))
}

const CASE_UUID = '11111111-1111-4111-8111-111111111111'
const DOC_UUID = '22222222-2222-4222-8222-222222222222'
const OTHER_CASE_UUID = '33333333-3333-4333-8333-333333333333'
const OTHER_DOC_UUID = '44444444-4444-4444-8444-444444444444'

test('adapts clean Team 3 contract fixture P01-DEMO-001 without altering structure', () => {
  const raw = loadJson('../mocks/evidence/P01-DEMO-001.json')
  const adapted = adaptEvidencePayload(raw, { authoritativeCaseNumber: 'P01-DEMO-001', mode: 'mock' })

  assert.equal(adapted.schema_version, '1.0')
  assert.equal(adapted.case_number, 'P01-DEMO-001')
  assert.equal(adapted.coordinate_system.valid, true)
  assert.equal(adapted.clinical_facts.length, 4)
  assert.equal(adapted.documents.length, 5)
  assert.equal(adapted.warnings.length, 0)

  const multiCitFact = adapted.clinical_facts.find((f) => f.fact_id === 'F-002')
  assert.equal(multiCitFact.citations.length, 3)

  const multiRegionFact = adapted.clinical_facts.find((f) => f.fact_id === 'F-004')
  assert.equal(multiRegionFact.citations[0].regions.length, 2)
  assert.equal(multiRegionFact.citations[0].regions[0].polygon.length, 4)
})

test('adapts raw Team 2 legacy payload, preserves duplicate fact names, and whitelists fields', () => {
  const rawTeam2Legacy = {
    case_id: 'PSEUDO-999',
    hospital: 'City Care Hospital',
    coordinate_system: {
      type: 'normalized',
      origin: 'top_left',
      units: 'ratio_0_to_1',
      geometry: 'bounding_box_and_polygon',
    },
    findings: [
      {
        fact_id: null,
        type: 'DIAGNOSIS',
        name: 'Right Inguinal Hernia',
        evidence: [
          {
            citation_id: 'CIT-1',
            doc_id: '7d1f6f1a-1234-4abc-9def-000000000001',
            file_name: 'Rx.pdf',
            page_number: 1,
            quote: 'Right Inguinal Hernia',
            char_start: 10,
            char_end: 31,
            matched_snippet: 'Right Inguinal Hernia',
            verified: true,
          },
        ],
      },
      {
        fact_id: null,
        type: 'PROCEDURE',
        name: 'Right Inguinal Hernia',
        evidence: [],
      },
    ],
    documents_index: [
      {
        doc_id: '7d1f6f1a-1234-4abc-9def-000000000001',
        file_name: 'Rx.pdf',
        document_type: 'PRESCRIPTION',
        page_count: 1,
        pages: [
          {
            page_number: 1,
            preview_url: 'https://unsafe.example/preview.png',
            masked_image_url: 'https://signed.example/masked.png',
            masked_image_path: 'masked/rx_p1.png',
            masked_text: 'SENSITIVE TEXT',
            width_px: 2481,
            height_px: 3508,
          },
        ],
      },
    ],
    policy_document: { id: 'pol-1' },
    mismatches: ['should-be-stripped'],
  }

  const adapted = adaptEvidencePayload(rawTeam2Legacy, {
    authoritativeCaseNumber: 'LT-01-002',
  })

  // Authoritative case_number overrides pseudo case_id
  assert.equal(adapted.case_number, 'LT-01-002')
  // Duplicate fact names are never deduplicated
  assert.equal(adapted.clinical_facts.length, 2)
  assert.notEqual(adapted.clinical_facts[0].fact_id, adapted.clinical_facts[1].fact_id)
  assert.equal(adapted.clinical_facts[0].is_synthetic_fact_id, true)
  // Top-level sensitive/internal fields stripped
  assert.equal('policy_document' in adapted, false)
  assert.equal('mismatches' in adapted, false)
  assert.equal('findings' in adapted, false)
  assert.equal('documents_index' in adapted, false)

  // Document type derived from .pdf, semantic PRESCRIPTION preserved in doc_category
  const doc = adapted.documents[0]
  assert.equal(doc.document_id, '7d1f6f1a-1234-4abc-9def-000000000001')
  assert.equal(doc.document_type, 'PDF')
  assert.equal(doc.file_type, 'application/pdf')
  assert.equal(doc.doc_category, 'PRESCRIPTION')
  assert.equal(doc.masked_available, false)
  assert.equal(doc.download.status, 'unavailable')
  // Live/API mode must not trust arbitrary legacy image_url or non-Task-1 masked URLs.
  assert.equal(doc.pages[0].image_url, null)
  assert.equal('masked_text' in doc.pages[0], false)
  assert.equal('masked_image_path' in doc.pages[0], false)

  // char_start/char_end are stripped and NOT converted into fake regions
  const cit = adapted.clinical_facts[0].citations[0]
  assert.equal('char_start' in cit, false)
  assert.equal('char_end' in cit, false)
  assert.equal(cit.verified, true)
  assert.equal(cit.regions.length, 0)
  assert.match(cit.highlight_error, /coordinates are missing/i)
})

test('handles uppercase AVAILABLE download status, rectangle fallback, and pixel coordinates', () => {
  const payload = {
    schema_version: '2.0',
    case_number: 'CASE-PX-1',
    coordinate_system: {
      type: 'pixels',
      origin: 'top_left',
      units: 'px',
      geometry: 'bounding_box_and_polygon',
    },
    clinical_facts: [
      {
        fact_id: 'FACT-1',
        category: 'DIAGNOSIS',
        name: 'Pixel-based finding',
        citations: [
          {
            citation_id: 'CIT-PX', verified: true, quote_match: 'exact',
            document_id: 'DOC-PX',
            file_name: 'Scan.png',
            page_number: 1,
            quote: 'Sample quote',
            regions: [
              {
                evidence_id: 'DOC-PX:p1:b1',
                block_id: 1,
                x: 100,
                y: 200,
                width: 500,
                height: 50,
                polygon: [[100, 200]], // invalid (< 3 points) -> should fall back to rectangle
              },
            ],
          },
        ],
      },
    ],
    documents: [
      {
        document_id: 'DOC-PX',
        file_name: 'Scan.png',
        file_type: 'image/png',
        document_type: 'IMAGE',
        page_count: 1,
        masked_available: true,
        download: {
          format: 'PNG',
          file_name: 'Scan_masked.png',
          download_url: 'https://signed.example/scan.png',
          status: 'AVAILABLE',
        },
        pages: [
          {
            page_number: 1,
            image_url: 'https://signed.example/scan_p1.png',
            width_px: 1000,
            height_px: 2000,
          },
        ],
      },
    ],
  }

  const adapted = adaptEvidencePayload(payload, { authoritativeCaseNumber: 'CASE-PX-1' })
  assert.equal(adapted.documents[0].download.status, 'unavailable')
  assert.equal(adapted.documents[0].download.download_url, null)
  assert.ok(adapted.warnings.some((w) => /Unsupported schema_version/i.test(w)))

  const region = adapted.clinical_facts[0].citations[0].regions[0]
  assert.equal(region.polygon, null)
  assert.equal(region.x, 0.1)
  assert.equal(region.y, 0.1)
  assert.equal(region.width, 0.5)
  assert.equal(region.height, 0.025)
})

test('marks citations non-navigable when document, masked page, or page number is missing', () => {
  const payload = {
    schema_version: '1.0',
    case_number: 'CASE-ERR',
    coordinate_system: {
      type: 'normalized',
      origin: 'top_left',
      units: 'ratio_0_to_1',
    },
    clinical_facts: [
      {
        fact_id: 'F-1',
        category: 'DIAGNOSIS',
        name: 'Test',
        citations: [
          { citation_id: 'C-MISSING-DOC', document_id: 'NO-DOC', page_number: 1 },
          { citation_id: 'C-BAD-PAGE', document_id: 'DOC-1', page_number: 99 },
          { citation_id: 'C-UNMASKED', document_id: 'DOC-2', page_number: 1 },
        ],
      },
    ],
    documents: [
      {
        document_id: 'DOC-1',
        file_name: 'Report.pdf',
        page_count: 1,
        masked_available: true,
        pages: [{ page_number: 1, image_url: 'https://signed.example/p1.png' }],
      },
      {
        document_id: 'DOC-2',
        file_name: 'Unmasked.png',
        page_count: 1,
        masked_available: false,
        pages: [{ page_number: 1, image_url: null }],
      },
    ],
  }

  const adapted = adaptEvidencePayload(payload, { authoritativeCaseNumber: 'CASE-ERR' })
  const [c1, c2, c3] = adapted.clinical_facts[0].citations
  assert.equal(c1.navigable, false)
  assert.match(c1.disabled_reason, /not available/i)
  assert.equal(c2.navigable, false)
  assert.match(c2.disabled_reason, /Page 99 does not exist/i)
  assert.equal(c3.navigable, false)
  assert.match(c3.disabled_reason, /Masked version.*unavailable/i)
})

test('buildViewerRoute formats new-tab URL with encoded case, page, and citation', () => {
  const route = buildViewerRoute({
    documentId: 'DOC-101',
    caseNumber: 'P01-DEMO-001',
    pageNumber: 2,
    citationId: 'C-001',
  })
  assert.equal(route, '/masked-documents/DOC-101?case=P01-DEMO-001&page=2&citation=C-001')
})

test('rejects out-of-bounds regions and strict-invalid page numbers fail-closed', () => {
  const payload = {
    schema_version: '1.0',
    case_number: 'CASE-BOUNDS',
    coordinate_system: {
      type: 'normalized',
      origin: 'top_left',
      units: 'ratio_0_to_1',
      geometry: 'bounding_box_and_polygon',
    },
    clinical_facts: [
      {
        fact_id: 'F-1',
        citations: [
          {
            citation_id: 'C-OOB-RECT',
            document_id: 'DOC-1',
            page_number: 1,
            quote: 'q',
            regions: [{ block_id: 1, x: 0.8, y: -0.1, width: 0.5, height: 0.05 }],
          },
          {
            citation_id: 'C-OOB-POLY',
            document_id: 'DOC-1',
            page_number: 1,
            quote: 'q',
            regions: [{ block_id: 2, polygon: [[0.1, 0.1], [1.2, 0.1], [1.2, 0.2], [0.1, 0.2]] }],
          },
          {
            citation_id: 'C-VALID', verified: true, quote_match: 'exact',
            document_id: 'DOC-1',
            page_number: 1,
            quote: 'q',
            regions: [{ block_id: 3, x: 0.1, y: 0.1, width: 0.5, height: 0.05 }],
          },
          {
            citation_id: 'C-BAD-PAGE',
            document_id: 'DOC-1',
            page_number: true,
            quote: 'q',
            regions: [],
          },
          {
            citation_id: 'C-FRACTION-PAGE',
            document_id: 'DOC-1',
            page_number: 1.5,
            quote: 'q',
            regions: [],
          },
        ],
      },
    ],
    documents: [
      {
        document_id: 'DOC-1',
        file_name: 'Report.pdf',
        masked_available: true,
        pages: [
          { page_number: true, image_url: '/masked/1.png', width_px: 1000, height_px: 1000 },
        ],
      },
    ],
  }
  const adapted = adaptEvidencePayload(payload, { authoritativeCaseNumber: 'CASE-BOUNDS' })
  const [oobRect, oobPoly, valid, badPage, fractionPage] = adapted.clinical_facts[0].citations
  assert.equal(oobRect.regions.length, 0)
  assert.equal(oobPoly.regions.length, 0)
  assert.equal(valid.regions.length, 1)
  assert.equal(valid.regions[0].x, 0.1)
  assert.equal(badPage.navigable, false)
  assert.equal(badPage.page_number, null)
  assert.equal(fractionPage.navigable, false)
  assert.equal(fractionPage.page_number, null)
})

test('API mode accepts only Task 1 reviewer masked endpoints for live pages', () => {
  const task1Url = `/api/reviewer/cases/${CASE_UUID}/documents/${DOC_UUID}/pages/1/masked-image/`
  const payload = {
    schema_version: '1.0',
    case_id: CASE_UUID,
    case_number: 'CASE-LIVE',
    coordinate_system: {
      type: 'normalized',
      origin: 'top_left',
      units: 'ratio_0_to_1',
      geometry: 'bounding_box_and_polygon',
    },
    clinical_facts: [
      {
        fact_id: 'F-LIVE',
        citations: [
          {
            citation_id: 'C-LIVE',
            document_id: DOC_UUID,
            page_number: 1,
            quote: 'Live quote',
            regions: [{ block_id: 1, x: 0.1, y: 0.1, width: 0.5, height: 0.05 }],
          },
        ],
      },
    ],
    documents: [
      {
        document_id: DOC_UUID,
        file_name: 'Live.pdf',
        masked_available: true,
        pages: [
          { page_number: 1, masked_image_url: task1Url },
          { page_number: 2, image_url: 'https://storage.example/raw-p2.png' },
          { page_number: 3, image_url: '/api/documents/DOC-LIVE/pages/3/' },
          { page_number: 4, preview_url: 'https://signed.example/preview-p4.png' },
          {
            page_number: 5,
            masked_image_url: 'https://project.supabase.co/storage/v1/object/sign/raw-p5.png',
          },
          {
            page_number: 6,
            page_url: `/api/reviewer/cases/${CASE_UUID}/documents/${DOC_UUID}/pages/6/masked-image/`,
          },
        ],
      },
    ],
  }

  const adapted = adaptEvidencePayload(payload, {
    authoritativeCaseNumber: 'CASE-LIVE',
    mode: 'api',
  })
  const doc = adapted.documents[0]
  assert.equal(doc.pages[0].image_url, task1Url)
  for (const page of doc.pages.slice(1)) {
    assert.equal(page.image_url, null)
  }
  const citation = adapted.clinical_facts[0].citations[0]
  assert.equal(citation.page_url, task1Url)
  assert.equal(citation.navigable, true)
})

test('mock mode accepts synthetic SVG mock pages and rejects real storage URLs', () => {
  const fixture = loadJson('../mocks/evidence/P01-DEMO-001.json')
  const hydrated = hydrateMockPayloadWithSyntheticImages(fixture)

  const mockAdapted = adaptEvidencePayload(hydrated, {
    authoritativeCaseNumber: 'P01-DEMO-001',
    mode: 'mock',
  })
  const mockDoc = mockAdapted.documents.find((doc) => doc.document_id === 'DOC-101')
  assert.match(mockDoc.pages[0].image_url, /^data:image\/svg\+xml/)
  assert.equal(mockDoc.download.status, 'available')
  assert.match(mockDoc.download.download_url, /^data:image\/svg\+xml/)
  const mockCitation = mockAdapted.clinical_facts
    .find((fact) => fact.fact_id === 'F-001')
    .citations[0]
  assert.equal(mockCitation.navigable, true)
  assert.match(mockCitation.page_url, /^data:image\/svg\+xml/)

  const apiAdapted = adaptEvidencePayload(hydrated, {
    authoritativeCaseNumber: 'P01-DEMO-001',
    mode: 'api',
  })
  const apiDoc = apiAdapted.documents.find((doc) => doc.document_id === 'DOC-101')
  assert.equal(apiDoc.pages[0].image_url, null)
  assert.equal(apiDoc.download.status, 'unavailable')
  assert.equal(apiDoc.download.download_url, null)
  const apiCitation = apiAdapted.clinical_facts
    .find((fact) => fact.fact_id === 'F-001')
    .citations[0]
  assert.equal(apiCitation.navigable, false)
  assert.match(apiCitation.disabled_reason, /Masked page image URL is unavailable/i)

  const mockWithRealStorage = adaptEvidencePayload(
    {
      ...hydrated,
      documents: hydrated.documents.map((doc) =>
        doc.document_id === 'DOC-101'
          ? {
              ...doc,
              pages: doc.pages.map((page, index) =>
                index === 0
                  ? { ...page, image_url: 'https://storage.example/raw-doc-101-p1.png' }
                  : page,
              ),
            }
          : doc,
      ),
    },
    { authoritativeCaseNumber: 'P01-DEMO-001', mode: 'mock' },
  )
  const unsafeDoc = mockWithRealStorage.documents.find((doc) => doc.document_id === 'DOC-101')
  assert.equal(unsafeDoc.pages[0].image_url, null)
})

function task1Url(caseId, documentId, pageNumber) {
  return `/api/reviewer/cases/${caseId}/documents/${documentId}/pages/${pageNumber}/masked-image/`
}

function buildSecurePayload({ caseNumber = 'CASE-SECURE', caseId = null, documents, citations }) {
  return {
    schema_version: '1.0',
    ...(caseId ? { case_id: caseId } : {}),
    case_number: caseNumber,
    coordinate_system: {
      type: 'normalized',
      origin: 'top_left',
      units: 'ratio_0_to_1',
      geometry: 'bounding_box_and_polygon',
    },
    clinical_facts: [
      {
        fact_id: 'F-SECURE',
        category: 'CLINICAL_FINDING',
        name: 'Security fixture',
        citations,
      },
    ],
    documents,
  }
}

function buildSecureCitation({ documentId = DOC_UUID, pageNumber = 1, ...overrides } = {}) {
  return {
    citation_id: 'CIT-SECURE',
    document_id: documentId,
    page_number: pageNumber,
    quote: 'q',
    regions: [],
    ...overrides,
  }
}

test('accepts strict root-relative Task 1 masked URLs matching case_id, document, and page identity', () => {
  const caseId = CASE_UUID
  const docId = DOC_UUID
  const url = task1Url(caseId, docId, 1)
  const adapted = adaptEvidencePayload(
    buildSecurePayload({
      caseNumber: 'CASE-SECURE',
      caseId,
      documents: [
        {
          document_id: docId,
          file_name: 'Secure.pdf',
          masked_available: true,
          pages: [{ page_number: 1, masked_image_url: url }],
        },
      ],
      citations: [buildSecureCitation({ documentId: docId, pageNumber: 1 })],
    }),
    { authoritativeCaseNumber: 'CASE-SECURE', mode: 'api' },
  )
  assert.equal(adapted.documents[0].pages[0].image_url, url)
  assert.equal(adapted.clinical_facts[0].citations[0].page_url, url)
  assert.equal(adapted.clinical_facts[0].citations[0].navigable, true)
})

test('rejects non-UUID case ID in a Task 1-shaped URL', () => {
  const invalidCaseId = 'case-not-a-uuid'
  const invalidUrl = task1Url(invalidCaseId, DOC_UUID, 1)
  const adapted = adaptEvidencePayload(
    buildSecurePayload({
      caseId: invalidCaseId,
      documents: [
        {
          document_id: DOC_UUID,
          file_name: 'Secure.pdf',
          masked_available: true,
          pages: [{ page_number: 1, masked_image_url: invalidUrl }],
        },
      ],
      citations: [buildSecureCitation()],
    }),
    { authoritativeCaseNumber: 'CASE-SECURE', mode: 'api' },
  )
  assert.equal(adapted.documents[0].pages[0].image_url, null)
  assert.equal(adapted.clinical_facts[0].citations[0].navigable, false)
})

test('rejects non-UUID document ID in a Task 1-shaped URL', () => {
  const invalidDocId = 'doc-not-a-uuid'
  const invalidUrl = task1Url(CASE_UUID, invalidDocId, 1)
  const adapted = adaptEvidencePayload(
    buildSecurePayload({
      caseId: CASE_UUID,
      documents: [
        {
          document_id: invalidDocId,
          file_name: 'Secure.pdf',
          masked_available: true,
          pages: [{ page_number: 1, masked_image_url: invalidUrl }],
        },
      ],
      citations: [buildSecureCitation({ documentId: invalidDocId })],
    }),
    { authoritativeCaseNumber: 'CASE-SECURE', mode: 'api' },
  )
  assert.equal(adapted.documents[0].pages[0].image_url, null)
  assert.equal(adapted.clinical_facts[0].citations[0].navigable, false)
})

test('missing case_id in API mode fails closed without case_number substitution', () => {
  const url = task1Url(CASE_UUID, DOC_UUID, 1)
  const adapted = adaptEvidencePayload(
    buildSecurePayload({
      caseNumber: CASE_UUID,
      documents: [
        {
          document_id: DOC_UUID,
          file_name: 'Secure.pdf',
          masked_available: true,
          pages: [{ page_number: 1, masked_image_url: url }],
        },
      ],
      citations: [buildSecureCitation()],
    }),
    { authoritativeCaseNumber: CASE_UUID, mode: 'api' },
  )
  assert.equal(adapted.documents[0].pages[0].image_url, null)
  assert.equal(adapted.clinical_facts[0].citations[0].page_url, null)
  assert.equal(adapted.clinical_facts[0].citations[0].navigable, false)
})

test('missing case_id in Supabase mode fails closed without case_number substitution', () => {
  const url = task1Url(CASE_UUID, DOC_UUID, 1)
  const adapted = adaptEvidencePayload(
    buildSecurePayload({
      caseNumber: CASE_UUID,
      documents: [
        {
          document_id: DOC_UUID,
          file_name: 'Secure.pdf',
          masked_available: true,
          pages: [{ page_number: 1, masked_image_url: url }],
        },
      ],
      citations: [buildSecureCitation()],
    }),
    { authoritativeCaseNumber: CASE_UUID, mode: 'supabase' },
  )
  assert.equal(adapted.documents[0].pages[0].image_url, null)
  assert.equal(adapted.clinical_facts[0].citations[0].page_url, null)
  assert.equal(adapted.clinical_facts[0].citations[0].navigable, false)
})

test('case_number is never substituted for case_id in live modes', () => {
  const url = task1Url(OTHER_CASE_UUID, DOC_UUID, 1)
  for (const mode of ['api', 'supabase']) {
    const adapted = adaptEvidencePayload(
      buildSecurePayload({
        caseNumber: OTHER_CASE_UUID,
        documents: [
          {
            document_id: DOC_UUID,
            file_name: 'Secure.pdf',
            masked_available: true,
            pages: [{ page_number: 1, masked_image_url: url }],
          },
        ],
        citations: [buildSecureCitation()],
      }),
      { authoritativeCaseNumber: OTHER_CASE_UUID, mode },
    )
    assert.equal(adapted.documents[0].pages[0].image_url, null)
    assert.equal(adapted.clinical_facts[0].citations[0].navigable, false)
  }
})

test('missing explicit page_number cannot authorize a masked endpoint', () => {
  const url = task1Url(CASE_UUID, DOC_UUID, 1)
  const adapted = adaptEvidencePayload(
    buildSecurePayload({
      caseId: CASE_UUID,
      documents: [
        {
          document_id: DOC_UUID,
          file_name: 'Secure.pdf',
          masked_available: true,
          pages: [{ masked_image_url: url }],
        },
      ],
      citations: [buildSecureCitation({ pageNumber: 1 })],
    }),
    { authoritativeCaseNumber: 'CASE-SECURE', mode: 'api' },
  )
  assert.equal(adapted.documents[0].pages[0].page_number, 1)
  assert.equal(adapted.documents[0].pages[0].image_url, null)
  assert.equal(adapted.clinical_facts[0].citations[0].page_url, null)
  assert.equal(adapted.clinical_facts[0].citations[0].navigable, false)
})

test('mock synthetic SVG pages still work without case_id', () => {
  const synthetic = 'data:image/svg+xml;charset=utf-8,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%2F%3E'
  const adapted = adaptEvidencePayload(
    buildSecurePayload({
      documents: [
        {
          document_id: DOC_UUID,
          file_name: 'Mock.png',
          masked_available: true,
          pages: [{ page_number: 1, image_url: synthetic }],
        },
      ],
      citations: [buildSecureCitation()],
    }),
    { authoritativeCaseNumber: 'CASE-SECURE', mode: 'mock' },
  )
  assert.equal(adapted.documents[0].pages[0].image_url, synthetic)
  assert.equal(adapted.clinical_facts[0].citations[0].page_url, synthetic)
  assert.equal(adapted.clinical_facts[0].citations[0].navigable, true)
})

test('rejects absolute external and protocol-relative Task 1-shaped URLs in live and mock modes', () => {
  const external = `https://evil.example${task1Url(CASE_UUID, DOC_UUID, 1)}`
  const protocolRelative = `//evil.example${task1Url(CASE_UUID, DOC_UUID, 2)}`
  const payload = buildSecurePayload({
    caseId: CASE_UUID,
    documents: [
      {
        document_id: DOC_UUID,
        file_name: 'Secure.pdf',
        masked_available: true,
        pages: [
          { page_number: 1, masked_image_url: external },
          { page_number: 2, masked_image_url: protocolRelative },
        ],
      },
    ],
    citations: [
      buildSecureCitation({ documentId: DOC_UUID, pageNumber: 1 }),
      buildSecureCitation({ documentId: DOC_UUID, pageNumber: 2 }),
    ],
  })

  for (const mode of ['api', 'supabase', 'mock']) {
    const adapted = adaptEvidencePayload(payload, {
      authoritativeCaseNumber: 'CASE-SECURE',
      mode,
    })
    assert.equal(adapted.documents[0].pages[0].image_url, null)
    assert.equal(adapted.documents[0].pages[1].image_url, null)
    assert.equal(adapted.clinical_facts[0].citations[0].navigable, false)
    assert.equal(adapted.clinical_facts[0].citations[1].navigable, false)
  }
})

test('rejects raw storage, preview, legacy, malformed/traversal, and identity-mismatched page URLs', () => {
  const pages = [
    {
      page_number: 1,
      masked_image_url: 'https://project.supabase.co/storage/v1/object/sign/raw-p1.png',
    },
    { page_number: 2, preview_url: 'https://signed.example/preview-p2.png' },
    { page_number: 3, image_url: task1Url(CASE_UUID, DOC_UUID, 3) },
    { page_number: 4, masked_image_url: `${task1Url(CASE_UUID, DOC_UUID, 4)}?download=1` },
    {
      page_number: 5,
      masked_image_url:
        `/api/reviewer/cases/${CASE_UUID}/documents/${DOC_UUID}/pages/5/../5/masked-image/`,
    },
    {
      page_number: 6,
      masked_image_url: task1Url(CASE_UUID, DOC_UUID, 6).replace(/\/$/, ''),
    },
    {
      page_number: 7,
      masked_image_url: task1Url(CASE_UUID, OTHER_DOC_UUID, 7),
    },
    {
      page_number: 8,
      masked_image_url: task1Url(CASE_UUID, DOC_UUID, 9),
    },
    {
      page_number: 9,
      masked_image_url: task1Url(OTHER_CASE_UUID, DOC_UUID, 9),
    },
    {
      page_number: 10,
      masked_image_url: `/api/reviewer/cases/../documents/${DOC_UUID}/pages/10/masked-image/`,
    },
    {
      page_number: 11,
      masked_image_url: `${task1Url(CASE_UUID, DOC_UUID, 11)}#fragment`,
    },
    {
      page_number: 12,
      masked_image_url:
        `/api/reviewer/cases/${CASE_UUID}/documents/${DOC_UUID}/pages/12%2F/masked-image/`,
    },
    {
      page_number: 13,
      masked_image_url: task1Url('AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA', DOC_UUID, 13),
    },
  ]
  const adapted = adaptEvidencePayload(
    buildSecurePayload({
      caseId: CASE_UUID,
      documents: [
        {
          document_id: DOC_UUID,
          file_name: 'Secure.pdf',
          masked_available: true,
          pages,
        },
      ],
      citations: [buildSecureCitation()],
    }),
    { authoritativeCaseNumber: 'CASE-SECURE', mode: 'api' },
  )
  assert.deepEqual(
    adapted.documents[0].pages.map((page) => page.image_url),
    Array(pages.length).fill(null),
  )
})

test('citation-level page_url and masked_image_url cannot enable or override matched page navigation', () => {
  const goodPageUrl = task1Url(CASE_UUID, DOC_UUID, 2)
  const adapted = adaptEvidencePayload(
    buildSecurePayload({
      caseId: CASE_UUID,
      documents: [
        {
          document_id: DOC_UUID,
          file_name: 'Secure.pdf',
          masked_available: true,
          pages: [
            { page_number: 1, masked_image_url: null },
            { page_number: 2, masked_image_url: goodPageUrl },
          ],
        },
      ],
      citations: [
        buildSecureCitation({
          citation_id: 'CIT-NO-PAGE-IMAGE',
          page_number: 1,
          page_url: task1Url(CASE_UUID, DOC_UUID, 1),
          masked_image_url: task1Url(CASE_UUID, DOC_UUID, 1),
        }),
        buildSecureCitation({
          citation_id: 'CIT-OVERRIDE-ATTEMPT',
          page_number: 2,
          page_url: task1Url(OTHER_CASE_UUID, OTHER_DOC_UUID, 99),
          masked_image_url: task1Url(OTHER_CASE_UUID, OTHER_DOC_UUID, 99),
        }),
      ],
    }),
    { authoritativeCaseNumber: 'CASE-SECURE', mode: 'api' },
  )

  const [withoutPageImage, overrideAttempt] = adapted.clinical_facts[0].citations
  assert.equal(withoutPageImage.page_url, null)
  assert.equal(withoutPageImage.navigable, false)
  assert.match(withoutPageImage.disabled_reason, /Masked page image URL is unavailable/i)
  assert.equal(overrideAttempt.page_url, goodPageUrl)
  assert.equal(overrideAttempt.navigable, true)
})

test('citation referencing a different case is rejected when matched page has no image', () => {
  const adapted = adaptEvidencePayload(
    buildSecurePayload({
      caseId: CASE_UUID,
      documents: [
        {
          document_id: DOC_UUID,
          file_name: 'Secure.pdf',
          masked_available: true,
          pages: [{ page_number: 1, masked_image_url: null }],
        },
      ],
      citations: [
        buildSecureCitation({
          page_url: task1Url(OTHER_CASE_UUID, DOC_UUID, 1),
          masked_image_url: task1Url(OTHER_CASE_UUID, DOC_UUID, 1),
        }),
      ],
    }),
    { authoritativeCaseNumber: 'CASE-SECURE', mode: 'api' },
  )
  const citation = adapted.clinical_facts[0].citations[0]
  assert.equal(citation.page_url, null)
  assert.equal(citation.navigable, false)
})

test('citation referencing a different document is rejected when matched page has no image', () => {
  const adapted = adaptEvidencePayload(
    buildSecurePayload({
      caseId: CASE_UUID,
      documents: [
        {
          document_id: DOC_UUID,
          file_name: 'Secure.pdf',
          masked_available: true,
          pages: [{ page_number: 1, masked_image_url: null }],
        },
      ],
      citations: [
        buildSecureCitation({
          page_url: task1Url(CASE_UUID, OTHER_DOC_UUID, 1),
          masked_image_url: task1Url(CASE_UUID, OTHER_DOC_UUID, 1),
        }),
      ],
    }),
    { authoritativeCaseNumber: 'CASE-SECURE', mode: 'api' },
  )
  const citation = adapted.clinical_facts[0].citations[0]
  assert.equal(citation.page_url, null)
  assert.equal(citation.navigable, false)
})

test('citation referencing a different page is rejected when matched page has no image', () => {
  const adapted = adaptEvidencePayload(
    buildSecurePayload({
      caseId: CASE_UUID,
      documents: [
        {
          document_id: DOC_UUID,
          file_name: 'Secure.pdf',
          masked_available: true,
          pages: [{ page_number: 1, masked_image_url: null }],
        },
      ],
      citations: [
        buildSecureCitation({
          page_url: task1Url(CASE_UUID, DOC_UUID, 2),
          masked_image_url: task1Url(CASE_UUID, DOC_UUID, 2),
        }),
      ],
    }),
    { authoritativeCaseNumber: 'CASE-SECURE', mode: 'api' },
  )
  const citation = adapted.clinical_facts[0].citations[0]
  assert.equal(citation.page_url, null)
  assert.equal(citation.navigable, false)
})

test('missing matched-page masked_image_url results in non-navigable citations', () => {
  const adapted = adaptEvidencePayload(
    buildSecurePayload({
      caseId: CASE_UUID,
      documents: [
        {
          document_id: DOC_UUID,
          file_name: 'Secure.pdf',
          masked_available: true,
          pages: [{ page_number: 1 }],
        },
      ],
      citations: [buildSecureCitation()],
    }),
    { authoritativeCaseNumber: 'CASE-SECURE', mode: 'api' },
  )
  const citation = adapted.clinical_facts[0].citations[0]
  assert.equal(citation.page_url, null)
  assert.equal(citation.navigable, false)
  assert.match(citation.disabled_reason, /Masked page image URL is unavailable/i)
})

test('rejects arbitrary external download URLs in API, Supabase, and mock modes', () => {
  for (const mode of ['api', 'supabase', 'mock']) {
    const adapted = adaptEvidencePayload(
      buildSecurePayload({
        caseId: CASE_UUID,
        documents: [
          {
            document_id: DOC_UUID,
            file_name: 'Secure.pdf',
            masked_available: true,
            download: {
              format: 'PDF',
              file_name: 'Secure_masked.pdf',
              download_url: 'https://evil.example/masked.pdf',
              status: 'available',
            },
            pages: [
              { page_number: 1, masked_image_url: task1Url(CASE_UUID, DOC_UUID, 1) },
            ],
          },
        ],
        citations: [buildSecureCitation()],
      }),
      { authoritativeCaseNumber: 'CASE-SECURE', mode },
    )
    assert.equal(adapted.documents[0].download.download_url, null)
    assert.equal(adapted.documents[0].download.status, 'unavailable')
  }
})

test('fails closed for missing or unverified download endpoints', () => {
  const downloadCandidates = [
    {
      format: 'PNG',
      file_name: 'Secure_masked.png',
      download_url: `/api/documents/${DOC_UUID}/masked-download/`,
      status: 'available',
    },
    {
      format: 'PNG',
      file_name: 'Secure_masked.png',
      status: 'available',
    },
    {
      format: 'PNG',
      file_name: 'Secure_masked.png',
      download_url: task1Url(CASE_UUID, DOC_UUID, 1),
      status: 'available',
    },
  ]
  for (const download of downloadCandidates) {
    const adapted = adaptEvidencePayload(
      buildSecurePayload({
        caseId: CASE_UUID,
        documents: [
          {
            document_id: DOC_UUID,
            file_name: 'Secure.pdf',
            masked_available: true,
            download,
            pages: [
              { page_number: 1, masked_image_url: task1Url(CASE_UUID, DOC_UUID, 1) },
            ],
          },
        ],
        citations: [buildSecureCitation()],
      }),
      { authoritativeCaseNumber: 'CASE-SECURE', mode: 'api' },
    )
    assert.equal(adapted.documents[0].download.download_url, null)
    assert.equal(adapted.documents[0].download.status, 'unavailable')
  }
})

test('rejects cross-case and stale reviewer selections', () => {
  const payload = { case_number: 'C', case_id: CASE_UUID, evaluation_id: 'new' }
  for (const request of [{ authoritativeCaseNumber: 'D' }, { caseId: OTHER_CASE_UUID }, { evaluationId: 'old' }]) {
    assert.throws(() => adaptEvidencePayload(payload, request), /does not match/)
  }
})

test('retains warnings but suppresses invalid highlights on released pages', () => {
  for (const [verified, id, count] of [[false, DOC_UUID, 0], [true, OTHER_DOC_UUID, 0], [true, DOC_UUID, 1]]) {
    const payload = buildSecurePayload({
      caseId: CASE_UUID, documents: [{ document_id: DOC_UUID, file_name: 'a.png', masked_available: true,
        pages: [{ page_number: 1, masked_image_url: task1Url(CASE_UUID, DOC_UUID, 1), width_px: 100, height_px: 100 }] }],
      citations: [buildSecureCitation({ verified, quote_match: 'exact', warnings: ['Review'], regions: [
        { block_id: 1, evidence_id: `${id}:p1:b1`, x: 0.1, y: 0.2, width: 0.1, height: 0.2 },
      ] })],
    })
    const c = adaptEvidencePayload(payload).clinical_facts[0].citations[0]
    assert.equal(c.verified, verified)
    assert.deepEqual(c.warnings, ['Review'])
    assert.equal(c.regions.length, count)
    assert.equal(c.navigable, true)
  }
})
