import { useEffect, useState } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { defaultHomeForRole } from '../utils/roles'
import { useAuth } from '../context/authContextObject'
import { registerReviewer, verifyInvitation } from '../services/authService'

export default function Register() {
  const { reviewer, isAuthenticated, isLoading } = useAuth()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const initialToken = searchParams.get('invite') || ''

  const [inviteToken, setInviteToken] = useState(initialToken)
  const [invitation, setInvitation] = useState(null)
  const [inviteStatusMessage, setInviteStatusMessage] = useState('')
  const [inviteError, setInviteError] = useState('')
  const [verifyingInvite, setVerifyingInvite] = useState(Boolean(initialToken))

  const [fullName, setFullName] = useState('')
  const [officialEmail, setOfficialEmail] = useState('')
  const [contactNumber, setContactNumber] = useState('')
  const [organizationName, setOrganizationName] = useState('')
  const [department, setDepartment] = useState('')
  const [employeeId, setEmployeeId] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmPassword, setShowConfirmPassword] = useState(false)

  const [formError, setFormError] = useState('')
  const [fieldErrors, setFieldErrors] = useState({})
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    document.title = 'Reviewer Registration · ClaimReview'
  }, [])

  async function runInviteVerification(tokenToCheck) {
    const trimmed = String(tokenToCheck || '').trim()
    if (!trimmed) {
      setInvitation(null)
      setInviteStatusMessage('')
      setInviteError('Enter the invitation token provided by your administrator.')
      return
    }

    setVerifyingInvite(true)
    setInviteError('')
    setInviteStatusMessage('')
    try {
      const data = await verifyInvitation(trimmed)
      const inv = data?.invitation || null
      setInvitation(inv)
      if (inv) {
        setOfficialEmail(inv.official_email || '')
        if (inv.organization_name) {
          setOrganizationName((prev) => prev || inv.organization_name)
        }
        if (inv.department) {
          setDepartment((prev) => prev || inv.department)
        }
        setInviteStatusMessage(
          `Invitation verified for ${inv.official_email} (${inv.role === 'UPLOADER' ? 'Medical Coordinator' : inv.role}).`,
        )
      }
    } catch (err) {
      setInvitation(null)
      setInviteError(err.message || 'Unable to verify invitation token.')
    } finally {
      setVerifyingInvite(false)
    }
  }

  useEffect(() => {
    if (!initialToken) {
      return undefined
    }

    let active = true

    async function verifyInitial() {
      try {
        const data = await verifyInvitation(initialToken.trim())
        if (!active) {
          return
        }
        const inv = data?.invitation || null
        setInvitation(inv)
        if (inv) {
          setOfficialEmail(inv.official_email || '')
          if (inv.organization_name) {
            setOrganizationName((prev) => prev || inv.organization_name)
          }
          if (inv.department) {
            setDepartment((prev) => prev || inv.department)
          }
          setInviteStatusMessage(
            `Invitation verified for ${inv.official_email} (${inv.role}).`,
          )
        }
      } catch (err) {
        if (active) {
          setInvitation(null)
          setInviteError(err.message || 'Unable to verify invitation token.')
        }
      } finally {
        if (active) {
          setVerifyingInvite(false)
        }
      }
    }

    verifyInitial()
    return () => {
      active = false
    }
  }, [initialToken])

  if (!isLoading && isAuthenticated) {
    return <Navigate to={defaultHomeForRole(reviewer?.role)} replace />
  }

  function renderFieldError(key) {
    const value = fieldErrors[key]
    if (!value) {
      return null
    }
    const text = Array.isArray(value) ? value.join(' ') : String(value)
    return (
      <p className="field-error" role="alert">
        {text}
      </p>
    )
  }

  async function handleSubmit(event) {
    event.preventDefault()
    setFormError('')
    setFieldErrors({})

    const trimmedToken = inviteToken.trim()
    if (!trimmedToken) {
      setFormError('An administrator invitation token is required to register.')
      return
    }

    if (password !== confirmPassword) {
      setFieldErrors({ confirm_password: 'Passwords do not match.' })
      return
    }

    setSubmitting(true)
    try {
      await registerReviewer({
        invite_token: trimmedToken,
        full_name: fullName.trim(),
        official_email: officialEmail.trim().toLowerCase(),
        contact_number: contactNumber.trim(),
        organization_name: organizationName.trim(),
        department: department.trim(),
        employee_id: employeeId.trim() || null,
        password,
        confirm_password: confirmPassword,
      })

      navigate('/login', {
        replace: true,
        state: {
          registeredEmail: officialEmail.trim().toLowerCase(),
          registeredMessage:
            'Your reviewer account is activated. Sign in with your official email and password.',
        },
      })
    } catch (err) {
      setFormError(err.message || 'Registration failed. Please check your details.')
      if (err.payload?.errors && typeof err.payload.errors === 'object') {
        setFieldErrors(err.payload.errors)
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="auth-shell">
      <div className="auth-container auth-container--wide">
        <div className="auth-brand">
          <p className="brand-kicker">Insurance review</p>
          <h1 className="auth-brand-title">ClaimReview</h1>
          <p className="auth-subtitle">
            Invite-only reviewer registration. Your official email must match
            your administrator invitation.
          </p>
        </div>

        <form className="card auth-card" onSubmit={handleSubmit} noValidate>
          <h2>Activate Reviewer Account</h2>

          <div className="invite-verify-box">
            <div className="field">
              <label htmlFor="invite-token">
                Invitation Token <span aria-hidden="true">*</span>
              </label>
              <div className="password-row">
                <input
                  id="invite-token"
                  name="inviteToken"
                  type="text"
                  value={inviteToken}
                  onChange={(event) => {
                    setInviteToken(event.target.value)
                    if (invitation) {
                      setInvitation(null)
                      setInviteStatusMessage('')
                    }
                  }}
                  autoComplete="off"
                  spellCheck={false}
                  placeholder="Paste your invitation token"
                  required
                />
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => runInviteVerification(inviteToken)}
                  disabled={verifyingInvite}
                >
                  {verifyingInvite ? 'Checking…' : 'Verify Token'}
                </button>
              </div>
              {renderFieldError('invite_token')}
            </div>

            {inviteStatusMessage ? (
              <p className="auth-notice auth-notice--success" role="status">
                {inviteStatusMessage}
              </p>
            ) : null}

            {inviteError ? (
              <p className="auth-notice auth-notice--error" role="alert">
                {inviteError}
              </p>
            ) : null}
          </div>

          {formError ? (
            <p className="auth-notice auth-notice--error" role="alert">
              {formError}
            </p>
          ) : null}

          <div className="form-grid">
            <div className="field">
              <label htmlFor="reg-full-name">
                Full Name <span aria-hidden="true">*</span>
              </label>
              <input
                id="reg-full-name"
                name="fullName"
                type="text"
                value={fullName}
                onChange={(event) => setFullName(event.target.value)}
                autoComplete="name"
                placeholder="Dr. Priya Nair"
                required
              />
              {renderFieldError('full_name')}
            </div>

            <div className="field">
              <label htmlFor="reg-email">
                Official Email <span aria-hidden="true">*</span>
              </label>
              <input
                id="reg-email"
                name="email"
                type="email"
                value={officialEmail}
                onChange={(event) => setOfficialEmail(event.target.value)}
                autoComplete="username"
                spellCheck={false}
                placeholder="reviewer@organization.org"
                required
              />
              {renderFieldError('official_email')}
            </div>

            <div className="field">
              <label htmlFor="reg-contact">
                Contact Number <span aria-hidden="true">*</span>
              </label>
              <input
                id="reg-contact"
                name="contactNumber"
                type="tel"
                value={contactNumber}
                onChange={(event) => setContactNumber(event.target.value)}
                autoComplete="tel"
                placeholder="+1 555 010 2345"
                required
              />
              {renderFieldError('contact_number')}
            </div>

            <div className="field">
              <label htmlFor="reg-organization">
                Organization Name <span aria-hidden="true">*</span>
              </label>
              <input
                id="reg-organization"
                name="organizationName"
                type="text"
                value={organizationName}
                onChange={(event) => setOrganizationName(event.target.value)}
                autoComplete="organization"
                placeholder="Metro Health Insurance"
                required
              />
              {renderFieldError('organization_name')}
            </div>

            <div className="field">
              <label htmlFor="reg-department">
                Department <span aria-hidden="true">*</span>
              </label>
              <input
                id="reg-department"
                name="department"
                type="text"
                value={department}
                onChange={(event) => setDepartment(event.target.value)}
                autoComplete="off"
                placeholder="Medical Claims Review"
                required
              />
              {renderFieldError('department')}
            </div>

            <div className="field">
              <label htmlFor="reg-employee-id">
                Employee ID <span className="field-hint">(Optional)</span>
              </label>
              <input
                id="reg-employee-id"
                name="employeeId"
                type="text"
                value={employeeId}
                onChange={(event) => setEmployeeId(event.target.value)}
                autoComplete="off"
                spellCheck={false}
                placeholder="EMP-1024"
              />
              {renderFieldError('employee_id')}
            </div>

            <div className="field">
              <label htmlFor="reg-password">
                Password <span aria-hidden="true">*</span>
              </label>
              <div className="password-row">
                <input
                  id="reg-password"
                  name="newPassword"
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="new-password"
                  placeholder="Minimum 8 characters"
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
              {renderFieldError('password')}
            </div>

            <div className="field">
              <label htmlFor="reg-confirm-password">
                Confirm Password <span aria-hidden="true">*</span>
              </label>
              <div className="password-row">
                <input
                  id="reg-confirm-password"
                  name="confirmPassword"
                  type={showConfirmPassword ? 'text' : 'password'}
                  value={confirmPassword}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                  autoComplete="new-password"
                  placeholder="Re-enter your password"
                  required
                />
                <button
                  type="button"
                  className="secondary-button password-toggle"
                  aria-pressed={showConfirmPassword}
                  onClick={() => setShowConfirmPassword((prev) => !prev)}
                >
                  {showConfirmPassword ? 'Hide' : 'Show'}
                </button>
              </div>
              {renderFieldError('confirm_password')}
            </div>
          </div>

          <div className="form-actions">
            <button
              type="submit"
              className="primary-button auth-submit"
              disabled={submitting}
            >
              {submitting ? 'Activating Account…' : 'Activate Reviewer Account'}
            </button>
          </div>

          <p className="auth-footer-text">
            Already have an active account?{' '}
            <Link to="/login" className="auth-link">
              Sign in here
            </Link>
          </p>
        </form>
      </div>
    </div>
  )
}
