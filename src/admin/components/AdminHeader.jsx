import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { roleLabel } from '../lib/adminPermissions.js'
import { AdminBreadcrumbs } from './AdminBreadcrumbs.jsx'
import { AdminBrand } from './AdminBrand.jsx'
import { AdminUserMenu } from './AdminUserMenu.jsx'
import { AdminGlobalSearch } from './AdminGlobalSearch.jsx'

export function AdminHeader({ onOpenNavigation }) {
  const { admin } = useAdminAuth()

  return (
    <header className="admin-topbar" id="admin-topbar">
      <div className="admin-topbar__left">
        <button
          type="button"
          className="admin-menu-toggle"
          aria-label="Ouvrir la navigation"
          aria-controls="admin-mobile-navigation"
          onClick={onOpenNavigation}
        >
          <Icon name="menu" size={20} />
        </button>
        <span className="admin-topbar__mobile-brand">
          <AdminBrand compact />
        </span>
        <AdminBreadcrumbs />
      </div>

      <div className="admin-topbar__right">
        <AdminGlobalSearch />
        <span className="admin-role-badge admin-role-badge--soft">{roleLabel(admin?.role)}</span>
        <AdminUserMenu />
      </div>
    </header>
  )
}
