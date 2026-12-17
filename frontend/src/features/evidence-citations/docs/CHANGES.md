# Team 3 — Scope Protection & Changes Summary

Compared against the clean extracted `EPAM-COE-web-project-work-main.zip` baseline (`diff -rq --exclude=node_modules --exclude=dist`):

## Modified Host Files (2 narrow integration points only)

1. `frontend/src/components/reviewer/CitationWindowSection.jsx`
   - Replaced placeholder body with `<EvidenceCitationsPage caseNumber={caseNumber} />`, preserving the `caseNumber` prop contract.
2. `frontend/src/App.jsx`
   - Imported `MaskedDocumentViewerPage` and registered `/masked-documents/:documentId` wrapped in `<ProtectedRoute allowedRoles={['REVIEWER', 'ADMIN']}>`.

## Added Team 3-Owned Files (`frontend/src/features/evidence-citations/`)

- `README.md`
- `components/AvailableDocuments.jsx`
- `components/CaseSelector.jsx`
- `components/CitationHighlight.jsx`
- `components/ClinicalFacts.jsx`
- `components/EvidenceCitations.jsx`
- `components/EvidenceStates.jsx`
- `components/MaskedDocumentViewer.jsx`
- `docs/BACKEND_REQUESTS.md`
- `docs/CHANGES.md`
- `docs/INTEGRATION.md`
- `mocks/evidence/P01-DEMO-001.json`
- `mocks/evidence/P01-DEMO-002.json`
- `mocks/mockPageImages.js`
- `pages/EvidenceCitationsPage.jsx`
- `pages/MaskedDocumentViewerPage.jsx`
- `services/evidenceAdapter.js`
- `services/evidenceService.js`
- `styles/evidence-citations.css`
- `tests/evidenceAdapter.test.js`

## Protected Areas Verified Unchanged

- `backend/`, `orchestrator/`, `OCR_reader/`, `squad2_pii/`, `squad3_extractor/`, `Team-3_M2,M3,M4/`, `sprint-2-*`, `sprint-3-team-2/`, `sprint-3-team-4/`, `supabase/`, `database/`, root configuration files, and all unrelated `frontend/` files (`Sidebar.jsx`, `MainLayout.jsx`, `CaseReviewDetailPage.jsx`, `apiClient.js`, `reviewerService.js`, `index.css`, etc.) remain completely untouched.
