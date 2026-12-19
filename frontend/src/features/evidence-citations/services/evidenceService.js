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
  const raw = String(import.meta.env?.VITE_EVIDENCE_DATA_MODE || 'mock')
    .trim()
    .toLowerCase()
  if (raw === 'api' || raw === 'supabase') {
    return raw
  }
  return 'mock'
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

async function fetchFromSupabase(caseNumber) {
  const supabaseUrl = String(import.meta.env?.VITE_SUPABASE_URL || '').replace(/\/+$/, '')
  const supabaseAnonKey = String(import.meta.env?.VITE_SUPABASE_ANON_KEY || '').trim()

  if (!supabaseUrl || !supabaseAnonKey) {
    throw new Error(
      'Supabase evidence mode is enabled, but VITE_SUPABASE_URL or VITE_SUPABASE_ANON_KEY is not configured.',
    )
  }

  const endpoint = `${supabaseUrl}/rest/v1/policy_match_results?case_number=eq.${encodeURIComponent(caseNumber)}&select=case_number,match_payload&limit=1`
  const response = await fetch(endpoint, {
    method: 'GET',
    headers: {
      apikey: supabaseAnonKey,
      Authorization: `Bearer ${supabaseAnonKey}`,
      Accept: 'application/json',
    },
  })

  if (response.status === 401 || response.status === 403) {
    throw new Error(
      'Unauthorized read on policy_match_results. Backend-mediated access or reviewer RLS authorization is required.',
    )
  }
  if (!response.ok) {
    throw new Error(`Unable to retrieve evidence from Supabase (status ${response.status}).`)
  }

  const rows = await response.json().catch(() => [])
  if (!Array.isArray(rows) || rows.length === 0) {
    return null
  }
  return rows[0]?.match_payload || null
}

export async function getEvidenceByCase(caseNumber) {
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

  if (mode === 'api') {
    const payload = await apiRequest(`/api/cases/${encodeURIComponent(cleanCaseNumber)}/evidence/`)
    if (!payload) return null
    return adaptEvidencePayload(payload, {
      authoritativeCaseNumber: cleanCaseNumber,
      mode: 'api',
    })
  }

  if (mode === 'supabase') {
    const payload = await fetchFromSupabase(cleanCaseNumber)
    if (!payload) return null
    return adaptEvidencePayload(payload, {
      authoritativeCaseNumber: cleanCaseNumber,
      mode: 'supabase',
    })
  }

  throw new Error(`Unsupported evidence data mode: ${mode}`)
}
