import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../context/authContextObject'
import { defaultHomeForRole } from '../utils/roles'

export default function ProtectedRoute({
  children,
  requireAdmin = false,
  allowedRoles = null,
}) {
  const { reviewer, isLoading, isAuthenticated, isAdmin } = useAuth()
  const location = useLocation()

  if (isLoading) {
    return (
      <div className="auth-shell">
        <div className="card auth-card" role="status" aria-live="polite">
          <p className="topbar-kicker">ClaimReview</p>
          <h2>Verifying your session…</h2>
          <p className="auth-subtitle">Please wait while we check your account credentials.</p>
        </div>
      </div>
    )
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />
  }

  if (requireAdmin && !isAdmin) {
    return <Navigate to={defaultHomeForRole(reviewer?.role)} replace />
  }

  if (Array.isArray(allowedRoles) && !allowedRoles.includes(reviewer?.role)) {
    return <Navigate to={defaultHomeForRole(reviewer?.role)} replace />
  }

  return children
}
