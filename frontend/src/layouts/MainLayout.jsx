import { useEffect, useState } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import Sidebar from '../components/Sidebar'
import Topbar from '../components/Topbar'
import { useAuth } from '../context/authContextObject'

const PAGE_TITLES = {
  '/dashboard': 'Coordinator Dashboard',
  '/cases': 'My Cases',
  '/upload': 'Upload Medical Documents',
  '/ocr-processing': 'OCR Processing Monitor',
  '/text-corrections': 'OCR Text Corrections',
  '/rescan-requests': 'Page Rescan Requests',
  '/missing-documents': 'Missing Documents & RFIs',
  '/completed-cases': 'Completed Cases',
  '/notifications': 'Notifications',
  '/profile': 'Account Profile',
  '/reviewer': 'Reviewer Dashboard',
  '/reviewer/policies': 'Policy Review Overview',
  '/case-summary': 'Case Summary',
  '/citations': 'Citation Window',
  '/admin': 'Admin Console',
}

export default function MainLayout() {
  const location = useLocation()
  const navigate = useNavigate()
  const { reviewer, isAdmin, logout } = useAuth()
  const [openMenuPath, setOpenMenuPath] = useState(null)
  const menuOpen = openMenuPath === location.pathname
  const title = location.pathname.startsWith('/reviewer/cases/')
    ? 'Case Review Details'
    : location.pathname.startsWith('/reviewer/policies/')
      ? 'Policy Clause Review'
      : location.pathname.startsWith('/cases/')
        ? 'Case Workspace'
        : PAGE_TITLES[location.pathname] || 'ClaimReview'

  useEffect(() => {
    document.title = `${title} · ClaimReview`
  }, [title])

  useEffect(() => {
    if (!menuOpen) {
      return undefined
    }

    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        setOpenMenuPath(null)
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [menuOpen])

  async function handleLogout() {
    await logout()
    navigate('/login', { replace: true })
  }

  return (
    <div className="layout">
      <Sidebar
        isOpen={menuOpen}
        isAdmin={isAdmin}
        role={reviewer?.role || 'REVIEWER'}
        onNavigate={() => setOpenMenuPath(null)}
      />
      {menuOpen ? (
        <button
          type="button"
          className="sidebar-backdrop"
          aria-label="Close navigation"
          onClick={() => setOpenMenuPath(null)}
        />
      ) : null}
      <div className="content">
        <Topbar
          title={title}
          menuOpen={menuOpen}
          reviewer={reviewer}
          onLogout={handleLogout}
          onMenuClick={() => setOpenMenuPath(location.pathname)}
        />
        <main className="main">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
