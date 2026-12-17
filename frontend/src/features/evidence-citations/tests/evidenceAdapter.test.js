import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { adaptEvidencePayload, buildViewerRoute } from '../services/evidenceAdapter.js'

const __dirname = path.dirname(fileURLToPath(import.meta.url))

function loadJson(relativePath) {
  const fullPath = path.resolve(__dirname, relativePath)
  return JSON.parse(fs.readFileSync(fullPath, 'utf8'))
}

test('adapts clean Team 3 contract fixture P01-DEMO-001 without altering structure', () => {
  const raw = loadJson('../mocks/evidence/P01-DEMO-001.json')
  const adapted = adaptEvidencePayload(raw, { authoritativeCaseNumber: 'P01-DEMO-001' })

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
  assert.equal(doc.masked_available, true)
  assert.equal(doc.download.status, 'unavailable')
  assert.equal(doc.pages[0].image_url, 'https://signed.example/masked.png')
  assert.equal('masked_text' in doc.pages[0], false)
  assert.equal('masked_image_path' in doc.pages[0], false)

  // char_start/char_end are stripped and NOT converted into fake regions
  const cit = adapted.clinical_facts[0].citations[0]
  assert.equal('char_start' in cit, false)
  assert.equal('char_end' in cit, false)
  assert.equal('verified' in cit, false)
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
            citation_id: 'CIT-PX',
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
  assert.equal(adapted.documents[0].download.status, 'available')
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
