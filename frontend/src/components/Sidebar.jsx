import { Link, NavLink, useLocation } from 'react-router-dom'
import {
  Activity,
  AlertCircle,
  Bell,
  Building2,
  CheckCircle2,
  CheckSquare,
  ClipboardList,
  FileCheck,
  FileText,
  FileWarning,
  FolderOpen,
  Gauge,
  LayoutDashboard,
  ScanLine,
  Shield,
  ShieldCheck,
  Upload,
  UserCircle,
} from 'lucide-react'

const COORDINATOR_ITEMS = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/cases', label: 'My Cases', icon: FolderOpen },
  { to: '/upload', label: 'Upload Documents', icon: Upload },
  { to: '/ocr-processing', label: 'OCR Processing', icon: Activity },
  { to: '/text-corrections', label: 'Text Corrections', icon: AlertCircle },
  { to: '/rescan-requests', label: 'Rescan Requests', icon: ScanLine },
  { to: '/missing-documents', label: 'Missing Documents / RFIs', icon: FileWarning },
  { to: '/completed-cases', label: 'Completed Cases', icon: CheckCircle2 },
  { to: '/notifications', label: 'Notifications', icon: Bell },
]

const CASE_REVIEW_SECTIONS = [
  { id: 'case', label: 'Case Information', icon: FileCheck },
  { id: 'policy', label: 'Policy Information', icon: Shield },
  { id: 'hospital', label: 'Hospital & Admission', icon: Building2 },
  { id: 'findings', label: 'Evidence & Clinical Findings', icon: ClipboardList },
  { id: 'confidence', label: 'Admissibility Confidence', icon: Gauge },
  { id: 'decision', label: 'Reviewer Decision', icon: CheckSquare },
  { id: 'citations', label: 'Citation Window', icon: FileText },
]

const VALID_CASE_SECTIONS = new Set(CASE_REVIEW_SECTIONS.map((s) => s.id))

export default function Sidebar({ isOpen, isAdmin = false, role = 'REVIEWER', onNavigate }) {
  const location = useLocation()
  const canUseCoordinator = role === 'UPLOADER' || role === 'ADMIN'
  const canUseReviewer = role === 'REVIEWER' || role === 'ADMIN'

  const caseRouteMatch = canUseReviewer
    ? location.pathname.match(/^\/reviewer\/cases\/([^/]+)\/?$/)
    : null
  const activeCaseBasePath = caseRouteMatch ? `/reviewer/cases/${caseRouteMatch[1]}` : null
  const requestedSection = new URLSearchParams(location.search).get('section')
  const activeCaseSection = VALID_CASE_SECTIONS.has(requestedSection) ? requestedSection : 'case'

  return (
    <aside className={`sidebar ${isOpen ? 'open' : ''}`}>
      <div className="brand">
        <p className="brand-kicker">
          {role === 'UPLOADER' ? 'Medical Coordinator' : 'Insurance Review'}
        </p>
        <p className="brand-name">ClaimReview</p>
      </div>

      <button type="button" className="sidebar-close" onClick={onNavigate}>
        Close
      </button>

      <nav className="sidebar-nav" aria-label="Main">
        {canUseCoordinator
          ? COORDINATOR_ITEMS.map((item) => {
              const Icon = item.icon
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}
                  onClick={onNavigate}
                >
                  <Icon className="h-5 w-5 shrink-0" aria-hidden="true" />
                  <span>{item.label}</span>
                </NavLink>
              )
            })
          : null}

        {canUseReviewer ? (
          <>
            <NavLink
              to="/reviewer"
              end
              className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}
              onClick={onNavigate}
            >
              <LayoutDashboard className="h-5 w-5 shrink-0" aria-hidden="true" />
              <span>Reviewer Dashboard</span>
            </NavLink>

            <NavLink
              to="/reviewer/policies"
              className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}
              onClick={onNavigate}
            >
              <Shield className="h-5 w-5 shrink-0" aria-hidden="true" />
              <span>Policy Review</span>
            </NavLink>

            {activeCaseBasePath ? (
              <div className="mt-2 pt-2 border-t border-white/10 space-y-1">
                <p className="px-3 py-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  CASE REVIEW
                </p>
                {CASE_REVIEW_SECTIONS.map((section) => {
                  const Icon = section.icon
                  const isSectionActive = activeCaseSection === section.id
                  return (
                    <Link
                      key={section.id}
                      to={`${activeCaseBasePath}?section=${section.id}`}
                      className={isSectionActive ? 'nav-link active' : 'nav-link'}
                      aria-current={isSectionActive ? 'page' : undefined}
                      onClick={onNavigate}
                    >
                      <Icon className="h-5 w-5 shrink-0" aria-hidden="true" />
                      <span>{section.label}</span>
                    </Link>
                  )
                })}
              </div>
            ) : (
              <NavLink
                to="/citations"
                className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}
                onClick={onNavigate}
              >
                <FileText className="h-5 w-5 shrink-0" aria-hidden="true" />
                <span>Citation Window</span>
              </NavLink>
            )}
          </>
        ) : null}

        <NavLink
          to="/profile"
          className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}
          onClick={onNavigate}
        >
          <UserCircle className="h-5 w-5 shrink-0" aria-hidden="true" />
          <span>Profile / Logout</span>
        </NavLink>

        {isAdmin ? (
          <NavLink
            to="/admin"
            className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}
            onClick={onNavigate}
          >
            <ShieldCheck className="h-5 w-5 shrink-0" aria-hidden="true" />
            <span>Admin Console</span>
          </NavLink>
        ) : null}
      </nav>
    </aside>
  )
}
