import { useCallback, useEffect, useState } from 'react'
import { useAuth } from '../context/authContextObject'
import {
  createInvitation,
  listInvitations,
  listReviewers,
  revokeInvitation,
  updateReviewerStatus,
} from '../services/authService'

function formatDateTime(isoString) {
  if (!isoString) {
    return '—'
  }
  const date = new Date(isoString)
  if (Number.isNaN(date.getTime())) {
    return String(isoString)
  }
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function getInviteStatusClass(status) {
  if (status === 'ACCEPTED') {
    return 'status-badge status-badge--uploaded'
  }
  if (status === 'PENDING') {
    return 'status-badge status-badge--awaiting'
  }
  return 'status-badge status-badge--rfi'
}

export default function AdminPanel() {
  const { reviewer: currentReviewer } = useAuth()

  const [invitations, setInvitations] = useState([])
  const [reviewers, setReviewers] = useState([])
  const [loading, setLoading] = useState(true)
  const [pageError, setPageError] = useState('')

  const [email, setEmail] = useState('')
  const [organizationName, setOrganizationName] = useState('')
  const [department, setDepartment] = useState('')
  const [role, setRole] = useState('REVIEWER')
  const [expiresInHours, setExpiresInHours] = useState('72')
  const [creatingInvite, setCreatingInvite] = useState(false)
  const [inviteError, setInviteError] = useState('')
  const [createdInviteResult, setCreatedInviteResult] = useState(null)
  const [copiedLink, setCopiedLink] = useState(false)
  const [busyId, setBusyId] = useState('')

  const loadData = useCallback(async () => {
    setLoading(true)
    setPageError('')
    try {
      const [inviteRows, reviewerRows] = await Promise.all([
        listInvitations(),
        listReviewers(),
      ])
      setInvitations(inviteRows)
      setReviewers(reviewerRows)
    } catch (err) {
      setPageError(err.message || 'Failed to load administrator data.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true

    async function initialLoad() {
      try {
        const [inviteRows, reviewerRows] = await Promise.all([
          listInvitations(),
          listReviewers(),
        ])
        if (active) {
          setInvitations(inviteRows)
          setReviewers(reviewerRows)
        }
      } catch (err) {
        if (active) {
          setPageError(err.message || 'Failed to load administrator data.')
        }
      } finally {
        if (active) {
          setLoading(false)
        }
      }
    }

    initialLoad()
    return () => {
      active = false
    }
  }, [])

  async function handleCreateInvitation(event) {
    event.preventDefault()
    setInviteError('')
    setCreatedInviteResult(null)
    setCopiedLink(false)

    const trimmedEmail = email.trim().toLowerCase()
    if (!trimmedEmail) {
      setInviteError('Official email is required.')
      return
    }

    setCreatingInvite(true)
    try {
      const result = await createInvitation({
        official_email: trimmedEmail,
        organization_name: organizationName.trim(),
        department: department.trim(),
        role,
        expires_in_hours: Number(expiresInHours) || 72,
      })
      setCreatedInviteResult(result)
      setEmail('')
      setOrganizationName('')
      setDepartment('')
      await loadData()
    } catch (err) {
      setInviteError(err.message || 'Could not create invitation.')
    } finally {
      setCreatingInvite(false)
    }
  }

  async function handleRevokeInvitation(invitationId) {
    setBusyId(invitationId)
    setPageError('')
    try {
      await revokeInvitation(invitationId)
      await loadData()
    } catch (err) {
      setPageError(err.message || 'Could not revoke invitation.')
    } finally {
      setBusyId('')
    }
  }

  async function handleToggleReviewerStatus(targetReviewer) {
    const nextStatus =
      targetReviewer.account_status === 'ACTIVE' ? 'SUSPENDED' : 'ACTIVE'
    setBusyId(targetReviewer.reviewer_id)
    setPageError('')
    try {
      await updateReviewerStatus(targetReviewer.reviewer_id, nextStatus)
      await loadData()
    } catch (err) {
      setPageError(err.message || 'Could not update reviewer status.')
    } finally {
      setBusyId('')
    }
  }

  async function handleCopyInviteLink() {
    if (!createdInviteResult?.registration_path) {
      return
    }
    const fullUrl = `${window.location.origin}${createdInviteResult.registration_path}`
    try {
      await navigator.clipboard.writeText(fullUrl)
      setCopiedLink(true)
    } catch {
      setCopiedLink(false)
    }
  }

  return (
    <section className="page">
      <p className="page-intro">
        Create single-use reviewer invitations, monitor invitation status, and
        activate or suspend reviewer accounts.
      </p>

      {pageError ? (
        <p className="auth-notice auth-notice--error" role="alert">
          {pageError}
        </p>
      ) : null}

      <article className="card">
        <h2>Invite Reviewer</h2>
        {inviteError ? (
          <p className="auth-notice auth-notice--error" role="alert">
            {inviteError}
          </p>
        ) : null}

        <form onSubmit={handleCreateInvitation} noValidate>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="admin-invite-email">
                Official Email <span aria-hidden="true">*</span>
              </label>
              <input
                id="admin-invite-email"
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                spellCheck={false}
                placeholder="reviewer@hospital.org"
                required
              />
            </div>

            <div className="field">
              <label htmlFor="admin-invite-org">
                Organization <span className="field-hint">(Optional)</span>
              </label>
              <input
                id="admin-invite-org"
                type="text"
                value={organizationName}
                onChange={(event) => setOrganizationName(event.target.value)}
                placeholder="Metro Health"
              />
            </div>

            <div className="field">
              <label htmlFor="admin-invite-dept">
                Department <span className="field-hint">(Optional)</span>
              </label>
              <input
                id="admin-invite-dept"
                type="text"
                value={department}
                onChange={(event) => setDepartment(event.target.value)}
                placeholder="Medical Claims"
              />
            </div>

            <div className="field">
              <label htmlFor="admin-invite-role">Role</label>
              <select
                id="admin-invite-role"
                value={role}
                onChange={(event) => setRole(event.target.value)}
              >
                <option value="REVIEWER">Reviewer</option>
                <option value="UPLOADER">Medical Coordinator</option>
                <option value="ADMIN">Administrator</option>
              </select>
            </div>

            <div className="field">
              <label htmlFor="admin-invite-expiry">Expires In (Hours)</label>
              <input
                id="admin-invite-expiry"
                type="text"
                inputMode="numeric"
                value={expiresInHours}
                onChange={(event) => setExpiresInHours(event.target.value)}
              />
            </div>
          </div>

          <div className="form-actions">
            <button
              type="submit"
              className="primary-button"
              disabled={creatingInvite}
            >
              {creatingInvite ? 'Creating Invitation…' : 'Create Invitation'}
            </button>
          </div>
        </form>

        {createdInviteResult ? (
          <div className="invite-result-box" role="status">
            <p>
              <strong>Invitation created for {createdInviteResult.invitation?.official_email}</strong>
            </p>
            <p className="invite-result-line">
              Registration link:{' '}
              <code>
                {window.location.origin}
                {createdInviteResult.registration_path}
              </code>
            </p>
            <p className="invite-result-line">
              Token: <code>{createdInviteResult.invite_token}</code>
            </p>
            <div className="form-actions">
              <button
                type="button"
                className="secondary-button"
                onClick={handleCopyInviteLink}
              >
                {copiedLink ? 'Copied Link' : 'Copy Registration Link'}
              </button>
            </div>
          </div>
        ) : null}
      </article>

      <article className="card">
        <div className="card-header-row">
          <h2 id="invitations-heading">Reviewer Invitations</h2>
          <span className="meta-pill">{invitations.length} total</span>
        </div>

        {loading ? (
          <p className="empty-files">Loading invitations…</p>
        ) : invitations.length === 0 ? (
          <p className="empty-files">No invitations created yet.</p>
        ) : (
          <div
            className="table-wrapper"
            tabIndex={0}
            role="region"
            aria-labelledby="invitations-heading"
          >
            <table className="docs-table admin-invites-table">
              <caption>Reviewer invitation history and status</caption>
              <thead>
                <tr>
                  <th scope="col">Official Email</th>
                  <th scope="col">Role</th>
                  <th scope="col">Status</th>
                  <th scope="col">Expires</th>
                  <th scope="col">Action</th>
                </tr>
              </thead>
              <tbody>
                {invitations.map((inv) => (
                  <tr key={inv.invitation_id}>
                    <th scope="row">{inv.official_email}</th>
                    <td>{inv.role === 'UPLOADER' ? 'Medical Coordinator' : inv.role}</td>
                    <td>
                      <span className={getInviteStatusClass(inv.status)}>
                        {inv.status}
                      </span>
                    </td>
                    <td>{formatDateTime(inv.expires_at)}</td>
                    <td>
                      {inv.status === 'PENDING' ? (
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={busyId === inv.invitation_id}
                          onClick={() => handleRevokeInvitation(inv.invitation_id)}
                        >
                          Revoke
                        </button>
                      ) : (
                        <span className="muted-dash">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </article>

      <article className="card">
        <div className="card-header-row">
          <h2 id="reviewers-heading">Reviewer Accounts</h2>
          <span className="meta-pill">{reviewers.length} accounts</span>
        </div>

        {loading ? (
          <p className="empty-files">Loading reviewer accounts…</p>
        ) : reviewers.length === 0 ? (
          <p className="empty-files">No reviewer accounts found.</p>
        ) : (
          <div
            className="table-wrapper"
            tabIndex={0}
            role="region"
            aria-labelledby="reviewers-heading"
          >
            <table className="docs-table admin-reviewers-table">
              <caption>Registered reviewer and administrator accounts</caption>
              <thead>
                <tr>
                  <th scope="col">Full Name</th>
                  <th scope="col">Official Email</th>
                  <th scope="col">Organization</th>
                  <th scope="col">Role</th>
                  <th scope="col">Status</th>
                  <th scope="col">Action</th>
                </tr>
              </thead>
              <tbody>
                {reviewers.map((item) => {
                  const isSelf = item.reviewer_id === currentReviewer?.reviewer_id
                  const isSuspended = item.account_status === 'SUSPENDED'
                  return (
                    <tr key={item.reviewer_id}>
                      <th scope="row">{item.full_name}</th>
                      <td>{item.official_email}</td>
                      <td>
                        {item.organization_name} · {item.department}
                      </td>
                      <td>{item.role_display || (item.role === 'UPLOADER' ? 'Medical Coordinator' : item.role)}</td>
                      <td>
                        <span
                          className={
                            isSuspended
                              ? 'status-badge status-badge--rfi'
                              : 'status-badge status-badge--uploaded'
                          }
                        >
                          {item.account_status}
                        </span>
                      </td>
                      <td>
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={isSelf || busyId === item.reviewer_id}
                          onClick={() => handleToggleReviewerStatus(item)}
                        >
                          {isSelf
                            ? 'Current Admin'
                            : isSuspended
                              ? 'Activate'
                              : 'Suspend'}
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </article>
    </section>
  )
}
