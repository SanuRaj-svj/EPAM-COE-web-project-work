export default function Topbar({
  title,
  menuOpen = false,
  reviewer = null,
  onLogout,
  onMenuClick,
}) {
  return (
    <header className="topbar">
      <div className="topbar-left">
        <button
          type="button"
          className="menu-button"
          onClick={onMenuClick}
          aria-label="Open navigation"
          aria-expanded={menuOpen}
        >
          <span />
          <span />
          <span />
        </button>
        <div>
          <p className="topbar-kicker">ClaimReview</p>
          <h1>{title}</h1>
        </div>
      </div>

      {reviewer ? (
        <div className="topbar-user">
          <div className="topbar-user-info">
            <span className="topbar-user-name">{reviewer.full_name}</span>
            <span className="topbar-user-role">
              {reviewer.role === 'ADMIN'
                ? 'Administrator'
                : reviewer.role === 'UPLOADER'
                  ? 'Medical Coordinator'
                  : 'Reviewer'}
            </span>
          </div>
          <button
            type="button"
            className="secondary-button topbar-logout"
            onClick={onLogout}
          >
            Logout
          </button>
        </div>
      ) : null}
    </header>
  )
}
