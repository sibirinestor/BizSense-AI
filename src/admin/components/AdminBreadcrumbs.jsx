import { Icon } from '../../components/Icon.jsx'
import { isNavigationItemActive } from '../lib/adminNavigation.js'
import { ADMIN_DASHBOARD_PATH, ADMIN_MERCHANT_DETAIL_PREFIX, adminPath } from '../router/adminRoutes.js'
import { useAdminRouter } from '../router/adminRouter.jsx'

const BREADCRUMB_LABELS = Object.freeze({
  [ADMIN_DASHBOARD_PATH]: 'Vue d’ensemble',
  [adminPath('merchants')]: 'Commerçants',
  [adminPath('transactions')]: 'Transactions',
  [adminPath('whatsapp')]: 'WhatsApp',
  [adminPath('integrations')]: 'Intégrations',
  [adminPath('audit-logs')]: 'Journaux d’audit',
  [adminPath('roles')]: 'Rôles et permissions',
  [adminPath('settings')]: 'Paramètres',
})

export function AdminBreadcrumbs() {
  const { pathname: currentPath } = useAdminRouter()
  const pathname = (currentPath || ADMIN_DASHBOARD_PATH).split('?')[0].split('#')[0]

  const match = Object.keys(BREADCRUMB_LABELS).find((path) => isNavigationItemActive(pathname, path))
  const isMerchantDetail = pathname.startsWith(ADMIN_MERCHANT_DETAIL_PREFIX)
  if (!match && !isMerchantDetail) return null

  return (
    <nav className="admin-crumb" aria-label="Fil d’Ariane">
      <span>Administration</span>
      <Icon name="chevronRight" size={12} />
      <span className="admin-crumb__label">
        {isMerchantDetail ? 'Fiche commerçant' : BREADCRUMB_LABELS[match]}
      </span>
    </nav>
  )
}
