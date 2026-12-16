import { useNavigate } from 'react-router-dom'
import { useAuth } from '../../context/authContextObject'

export default function ProfilePage() {
  const { reviewer, logout } = useAuth()
  const navigate = useNavigate()

  async function handleLogout() {
    await logout()
    navigate('/login', { replace: true })
  }

  const roleDisplay =
    reviewer?.role_display ||
    (reviewer?.role === 'UPLOADER'
      ? 'Medical Coordinator'
      : reviewer?.role === 'ADMIN'
        ? 'Administrator'
        : 'Reviewer')

  return (
    <section className="page space-y-4">
      <article className="card">
        <h2>Account Profile</h2>
        {reviewer ? (
          <dl className="detail-grid mt-3">
            <div className="detail-item">
              <dt>Account ID</dt>
              <dd className="font-mono text-xs">{reviewer.reviewer_id}</dd>
            </div>
            <div className="detail-item">
              <dt>Full Name</dt>
              <dd>{reviewer.full_name}</dd>
            </div>
            <div className="detail-item">
              <dt>Official Email</dt>
              <dd>{reviewer.official_email}</dd>
            </div>
            <div className="detail-item">
              <dt>Role</dt>
              <dd>{roleDisplay}</dd>
            </div>
            <div className="detail-item">
              <dt>Hospital / Organization</dt>
              <dd>{reviewer.organization_name}</dd>
            </div>
            <div className="detail-item">
              <dt>Department</dt>
              <dd>{reviewer.department}</dd>
            </div>
            <div className="detail-item">
              <dt>Employee ID</dt>
              <dd>{reviewer.employee_id || '—'}</dd>
            </div>
            <div className="detail-item">
              <dt>Account Status</dt>
              <dd>{reviewer.account_status}</dd>
            </div>
          </dl>
        ) : (
          <p className="text-sm text-slate-500">Profile information unavailable.</p>
        )}

        <div className="form-actions">
          <button type="button" onClick={handleLogout} className="secondary-button">
            Sign Out
          </button>
        </div>
      </article>
    </section>
  )
}
