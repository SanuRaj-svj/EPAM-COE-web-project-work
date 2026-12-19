import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import ProtectedRoute from './components/ProtectedRoute'
import { defaultHomeForRole } from './utils/roles'
import { AuthProvider } from './context/AuthContext'
import { useAuth } from './context/authContextObject'
import MainLayout from './layouts/MainLayout'
import AdminPanel from './pages/AdminPanel'
import CaseSummary from './pages/CaseSummary'
import CitationPlaceholder from './pages/CitationPlaceholder'
import Login from './pages/Login'
import Register from './pages/Register'
import CaseReviewDetailPage from './pages/reviewer/CaseReviewDetailPage'
import PolicyClauseReviewPage from './pages/reviewer/PolicyClauseReviewPage'
import PolicyReviewDashboard from './pages/reviewer/PolicyReviewDashboard'
import ReviewerDashboard from './pages/reviewer/ReviewerDashboard'
import MaskedDocumentViewerPage from './features/evidence-citations/pages/MaskedDocumentViewerPage'
import UploadReports from './pages/UploadReports'
import CasesListPage from './pages/uploader/CasesListPage'
import CaseWorkspacePage from './pages/uploader/CaseWorkspacePage'
import DashboardOverview from './pages/uploader/DashboardOverview'
import MissingDocumentsRfiPage from './pages/uploader/MissingDocumentsRfiPage'
import NotificationsPage from './pages/uploader/NotificationsPage'
import OcrProcessingPage from './pages/uploader/OcrProcessingPage'
import ProfilePage from './pages/uploader/ProfilePage'
import RescanRequestsQueuePage from './pages/uploader/RescanRequestsQueuePage'
import TextCorrectionsQueuePage from './pages/uploader/TextCorrectionsQueuePage'

function RoleIndexRedirect() {
  const { reviewer } = useAuth()
  return <Navigate to={defaultHomeForRole(reviewer?.role)} replace />
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route
            path="/masked-documents/:documentId"
            element={
              <ProtectedRoute allowedRoles={['REVIEWER', 'ADMIN']}>
                <MaskedDocumentViewerPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/"
            element={
              <ProtectedRoute>
                <MainLayout />
              </ProtectedRoute>
            }
          >
            <Route index element={<RoleIndexRedirect />} />

            {/* Medical Coordinator (UPLOADER) and Admin routes */}
            <Route
              path="dashboard"
              element={
                <ProtectedRoute allowedRoles={['UPLOADER', 'ADMIN']}>
                  <DashboardOverview />
                </ProtectedRoute>
              }
            />
            <Route
              path="cases"
              element={
                <ProtectedRoute allowedRoles={['UPLOADER', 'ADMIN']}>
                  <CasesListPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="cases/:caseId"
              element={
                <ProtectedRoute allowedRoles={['UPLOADER', 'ADMIN']}>
                  <CaseWorkspacePage />
                </ProtectedRoute>
              }
            />
            <Route
              path="upload"
              element={
                <ProtectedRoute allowedRoles={['UPLOADER', 'ADMIN']}>
                  <UploadReports />
                </ProtectedRoute>
              }
            />
            <Route
              path="ocr-processing"
              element={
                <ProtectedRoute allowedRoles={['UPLOADER', 'ADMIN']}>
                  <OcrProcessingPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="text-corrections"
              element={
                <ProtectedRoute allowedRoles={['UPLOADER', 'ADMIN']}>
                  <TextCorrectionsQueuePage />
                </ProtectedRoute>
              }
            />
            <Route
              path="rescan-requests"
              element={
                <ProtectedRoute allowedRoles={['UPLOADER', 'ADMIN']}>
                  <RescanRequestsQueuePage />
                </ProtectedRoute>
              }
            />
            <Route
              path="missing-documents"
              element={
                <ProtectedRoute allowedRoles={['UPLOADER', 'ADMIN']}>
                  <MissingDocumentsRfiPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="completed-cases"
              element={
                <ProtectedRoute allowedRoles={['UPLOADER', 'ADMIN']}>
                  <CasesListPage completedOnly />
                </ProtectedRoute>
              }
            />
            <Route
              path="notifications"
              element={
                <ProtectedRoute allowedRoles={['UPLOADER', 'ADMIN']}>
                  <NotificationsPage />
                </ProtectedRoute>
              }
            />
            <Route path="profile" element={<ProfilePage />} />

            {/* Reviewer and Admin routes */}
            <Route
              path="reviewer"
              element={
                <ProtectedRoute allowedRoles={['REVIEWER', 'ADMIN']}>
                  <ReviewerDashboard />
                </ProtectedRoute>
              }
            />
            <Route
              path="reviewer/cases/:caseId"
              element={
                <ProtectedRoute allowedRoles={['REVIEWER', 'ADMIN']}>
                  <CaseReviewDetailPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="reviewer/policies"
              element={
                <ProtectedRoute allowedRoles={['REVIEWER', 'ADMIN']}>
                  <PolicyReviewDashboard />
                </ProtectedRoute>
              }
            />
            <Route
              path="reviewer/policies/:documentId"
              element={
                <ProtectedRoute allowedRoles={['REVIEWER', 'ADMIN']}>
                  <PolicyClauseReviewPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="case-summary"
              element={
                <ProtectedRoute allowedRoles={['REVIEWER', 'ADMIN']}>
                  <CaseSummary />
                </ProtectedRoute>
              }
            />
            <Route
              path="citations"
              element={
                <ProtectedRoute allowedRoles={['REVIEWER', 'ADMIN']}>
                  <CitationPlaceholder />
                </ProtectedRoute>
              }
            />

            {/* Admin-only route */}
            <Route
              path="admin"
              element={
                <ProtectedRoute requireAdmin>
                  <AdminPanel />
                </ProtectedRoute>
              }
            />
          </Route>
          <Route path="*" element={<RoleIndexRedirect />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
