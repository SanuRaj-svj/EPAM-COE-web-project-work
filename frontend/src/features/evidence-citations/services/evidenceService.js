import { apiRequest } from '../../../services/apiClient'
import { adaptEvidencePayload } from './evidenceAdapter'
import p01Demo001 from '../mocks/evidence/P01-DEMO-001.json'
import p01Demo002 from '../mocks/evidence/P01-DEMO-002.json'
import { hydrateMockPayloadWithSyntheticImages } from '../mocks/mockPageImages'

const MOCK_FIXTURES = {
  'P01-DEMO-001': p01Demo001,
  'P01-DEMO-002': p01Demo002,
}

export function getEvidenceDataMode() {
  // One demo switch for the dashboard and viewer. Live data always goes through Django.
  return import.meta.env?.DEV && String(import.meta.env?.VITE_REVIEWER_SAMPLE_MODE).toLowerCase() === 'true'
    ? 'mock' : 'api'
}

export async function getAvailableEvidenceCases() {
  const mode = getEvidenceDataMode()
  if (mode === 'mock') {
    return Object.keys(MOCK_FIXTURES)
  }
  if (mode === 'api') {
    const data = await apiRequest('/api/reviewer/cases/')
    return (data?.cases || []).map((c) => c.case_number).filter(Boolean)
  }
  return []
}

export async function getEvidenceByCase(caseNumber, caseId, evaluationId) {
  const cleanCaseNumber = String(caseNumber || '').trim()
  if (!cleanCaseNumber) {
    throw new Error('Case number is required to load evidence.')
  }

  const mode = getEvidenceDataMode()

  if (mode === 'mock') {
    const fixture = MOCK_FIXTURES[cleanCaseNumber]
    if (!fixture) {
      return null
    }
    const hydrated = hydrateMockPayloadWithSyntheticImages(fixture)
    return adaptEvidencePayload(hydrated, {
      authoritativeCaseNumber: cleanCaseNumber,
      mode: 'mock',
    })
  }

  const payload = await apiRequest(`/api/cases/${encodeURIComponent(cleanCaseNumber)}/evidence/`)
  if (!payload) return null
  if (!payload.evaluation_id || !payload.case_id || !payload.case_number) {
    throw new Error('Evidence has not been published. Re-check completeness.')
  }
  return adaptEvidencePayload(payload, {
    authoritativeCaseNumber: cleanCaseNumber, caseId, evaluationId, mode: 'api',
  })
}
