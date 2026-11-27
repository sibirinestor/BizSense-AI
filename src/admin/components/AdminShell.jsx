import { useState } from 'react'
import { useAdminRouter } from '../router/adminRouter.jsx'
import { AdminHeader } from './AdminHeader.jsx'
import { AdminMobileNavigation } from './AdminMobileNavigation.jsx'
import { AdminSidebar } from './AdminSidebar.jsx'

export function AdminShell({ children }) {
  const { pathname } = useAdminRouter()
  const [mobileOpen, setMobileOpen] = useState(false)

  return (
    <div className="admin-shell">
      <AdminMobileNavigation open={mobileOpen} onClose={() => setMobileOpen(false)} />
      <AdminSidebar />
      <div className="admin-main">
        <AdminHeader onOpenNavigation={() => setMobileOpen(true)} />
        <main className="admin-content" id="admin-content">
          {children}
        </main>
      </div>
      <span className="admin-route-announcer" aria-live="polite">
        {pathname}
      </span>
    </div>
  )
}
