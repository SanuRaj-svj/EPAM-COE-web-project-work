import { useEffect, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { defaultHomeForRole } from '../utils/roles'
import { useAuth } from '../context/authContextObject'

export default function Login() {
  const { reviewer, isAuthenticated, isLoading, login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()

  const prefilledEmail = location.state?.registeredEmail || ''
  const registeredMessage = location.state?.registeredMessage || ''
  const fromPath = location.state?.from?.pathname || ''

  const [officialEmail, setOfficialEmail] = useState(prefilledEmail)
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    document.title = 'Sign In · ClaimReview'
  }, [])

  if (!isLoading && isAuthenticated) {
    return <Navigate to={fromPath || defaultHomeForRole(reviewer?.role)} replace />
  }

  async function handleSubmit(event) {
    event.preventDefault()
    setError('')

    const email = officialEmail.trim().toLowerCase()
    if (!email || !password) {
      setError('Enter both your official email and password.')
      return
    }

    setSubmitting(true)
    try {
      const profile = await login({ officialEmail: email, password })
      navigate(fromPath || defaultHomeForRole(profile?.role), { replace: true })
    } catch (err) {
      setError(err.message || 'Sign in failed. Check your credentials.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="auth-shell">
      <div className="auth-container">
        <div className="auth-brand">
          <p className="brand-kicker">Insurance review</p>
          <h1 className="auth-brand-title">ClaimReview</h1>
          <p className="auth-subtitle">
            Sign in with your administrator-approved Medical Coordinator or Reviewer account.
          </p>
        </div>

        <form className="card auth-card" onSubmit={handleSubmit} noValidate>
          <h2>Account Sign In</h2>

          {registeredMessage ? (
            <p className="auth-notice auth-notice--success" role="status">
              {registeredMessage}
            </p>
          ) : null}

          {error ? (
            <p className="auth-notice auth-notice--error" role="alert">
              {error}
            </p>
          ) : null}

          <div className="auth-fields">
            <div className="field">
              <label htmlFor="login-email">
                Official Email <span aria-hidden="true">*</span>
              </label>
              <input
                id="login-email"
                name="email"
                type="email"
                value={officialEmail}
                onChange={(event) => setOfficialEmail(event.target.value)}
                autoComplete="username"
                spellCheck={false}
                enterKeyHint="next"
                placeholder="reviewer@organization.org"
                required
              />
            </div>

            <div className="field">
              <label htmlFor="login-password">
                Password <span aria-hidden="true">*</span>
              </label>
              <div className="password-row">
                <input
                  id="login-password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="current-password"
                  enterKeyHint="done"
                  placeholder="Enter your password"
                  required
                />
                <button
                  type="button"
                  className="secondary-button password-toggle"
                  aria-pressed={showPassword}
                  onClick={() => setShowPassword((prev) => !prev)}
                >
                  {showPassword ? 'Hide' : 'Show'}
                </button>
              </div>
            </div>
          </div>

          <div className="form-actions">
            <button
              type="submit"
              className="primary-button auth-submit"
              disabled={submitting}
            >
              {submitting ? 'Signing In…' : 'Sign In'}
            </button>
          </div>

          <p className="auth-footer-text">
            Received an administrator invitation?{' '}
            <Link to="/register" className="auth-link">
              Register with invitation token
            </Link>
          </p>
        </form>
      </div>
    </div>
  )
}
