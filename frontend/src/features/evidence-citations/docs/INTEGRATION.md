# Team 3 — Evidence & Citations Integration Guide

## 1. File Ownership & Location

All Team 3-owned code lives inside:

```text
frontend/src/features/evidence-citations/
  components/
    AvailableDocuments.jsx
    CaseSelector.jsx
    CitationHighlight.jsx
    ClinicalFacts.jsx
    EvidenceCitations.jsx
    EvidenceStates.jsx
    MaskedDocumentViewer.jsx
  docs/
    BACKEND_REQUESTS.md
    INTEGRATION.md
  mocks/
    evidence/
      P01-DEMO-001.json
      P01-DEMO-002.json
    mockPageImages.js
  pages/
    EvidenceCitationsPage.jsx
    MaskedDocumentViewerPage.jsx
  services/
    evidenceAdapter.js
    evidenceService.js
  styles/
    evidence-citations.css
  tests/
    evidenceAdapter.test.js
  README.md
```

## 2. Host Integration Points (Minimal Approved Edits)

Only two existing host files were touched:

1. `frontend/src/components/reviewer/CitationWindowSection.jsx`:
   Renders `<EvidenceCitationsPage caseNumber={caseNumber} />` and passes through Team 5's `caseNumber` prop.
2. `frontend/src/App.jsx`:
   Registers the new-tab masked document viewer route:
   `/masked-documents/:documentId` wrapped in `<ProtectedRoute allowedRoles={['REVIEWER', 'ADMIN']}>`.

## 3. Case Synchronization

- `CaseReviewDetailPage.jsx` passes `caseInfo.case_number` to `CitationWindowSection`.
- `CaseSelector.jsx` loads reviewer cases via `fetchReviewerCases()` (or `listSampleReviewerCases()` when `VITE_REVIEWER_SAMPLE_MODE=true`), maps `case_number` to `case_id`, and navigates to `/reviewer/cases/{case_id}?section=citations` so Team 5's route and Team 3's view stay synchronized.
- New-tab viewer URLs pass `?case={case_number}&page={page}&citation={citation_id}` in the query string so fresh browser tabs can fetch case evidence independently.

## 4. Environment Configuration (`VITE_EVIDENCE_DATA_MODE`)

- `mock` *(default)*: Loads local fixtures (`P01-DEMO-001.json`, `P01-DEMO-002.json`) with synthetic masked page SVG data URLs.
- `api`: Calls `GET /api/cases/{case_number}/evidence/` via `apiRequest` (authenticated cookie/CSRF flow).
- `supabase`: Optional read from `policy_match_results` (`select=case_number,match_payload`) using `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` (never a service-role key).
