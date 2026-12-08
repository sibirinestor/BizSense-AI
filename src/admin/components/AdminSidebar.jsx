import { useAdminAuth } from '../auth/useAdminAuth.js'
import { roleLabel } from '../lib/adminPermissions.js'
import { adminInitials } from '../lib/adminIdentity.js'
import { AdminBrand } from './AdminBrand.jsx'
import { AdminNavigation } from './AdminNavigation.jsx'

export function AdminSidebar({ onNavigate } = {}) {
  const { admin } = useAdminAuth()
  const name = admin?.display_name || 'Administrateur'
  const email = admin?.email || '·'
  const role = roleLabel(admin?.role)

  return (
    <aside className="admin-sidebar" aria-label="Navigation de l’administration">
      <div className="admin-sidebar__brand">
        <AdminBrand />
      </div>

      <AdminNavigation onNavigate={onNavigate} />

      <div className="admin-sidebar__foot">
        <div className="admin-identity">
          <span className="admin-avatar" aria-hidden="true">
            {adminInitials(admin)}
          </span>
          <div className="admin-identity__text">
            <strong>{name}</strong>
            <span>{email}</span>
          </div>
        </div>
        <span className="admin-role-badge">{role}</span>
        <p className="admin-sidebar__security">
          <span aria-hidden="true" />
          Session administrateur isolée
        </p>
      </div>
    </aside>
  )
}
