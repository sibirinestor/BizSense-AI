import { hasPermission } from './adminPermissions.js'
import { adminPath } from '../router/adminRoutes.js'

export const ADMIN_NAV_DASHBOARD_ICON = 'overview'
export const ADMIN_NAV_MERCHANTS_ICON = 'users'
export const ADMIN_NAV_TRANSACTIONS_ICON = 'transactions'
export const ADMIN_NAV_WHATSAPP_ICON = 'whatsapp'
export const ADMIN_NAV_INTEGRATIONS_ICON = 'reconcile'
export const ADMIN_NAV_AUDIT_ICON = 'reports'
export const ADMIN_NAV_ROLES_ICON = 'shield'
export const ADMIN_NAV_SETTINGS_ICON = 'settings'
export const ADMIN_NAV_BUSINESSES_ICON = 'store'
export const ADMIN_NAV_FINANCIAL_ICON = 'transactions'
export const ADMIN_NAV_AI_ICON = 'sparkle'
export const ADMIN_NAV_LANGUAGES_ICON = 'help'
export const ADMIN_NAV_INCIDENTS_ICON = 'bell'
export const ADMIN_NAV_MONITORING_ICON = 'reconcile'
export const ADMIN_NAV_SUPPORT_ICON = 'users'
export const ADMIN_NAV_REPORTS_ICON = 'reports'
export const ADMIN_NAV_SUBSCRIPTIONS_ICON = 'overview'
export const ADMIN_NAV_BILLING_ICON = 'transactions'
export const ADMIN_NAV_CONTENT_ICON = 'reports'
export const ADMIN_NAV_SECURITY_ICON = 'shield'

export const ADMIN_NAV_GROUPS = Object.freeze([
  {
    id: 'vue',
    label: 'Vue générale',
    items: [
      {
        id: 'dashboard',
        path: adminPath('dashboard'),
        title: 'Vue d’ensemble',
        permission: 'admin:dashboard:read',
        icon: ADMIN_NAV_DASHBOARD_ICON,
        group: 'Vue générale',
      },
    ],
  },
  {
    id: 'activite',
    label: 'Activité',
    items: [
      {
        id: 'merchants',
        path: adminPath('merchants'),
        title: 'Commerçants',
        permission: 'admin:user:read',
        icon: ADMIN_NAV_MERCHANTS_ICON,
        group: 'Activité',
      },
      {
        id: 'transactions',
        path: adminPath('transactions'),
        title: 'Transactions',
        permission: 'admin:transaction:read',
        icon: ADMIN_NAV_TRANSACTIONS_ICON,
        group: 'Activité',
      },
      {
        id: 'businesses',
        path: adminPath('businesses'),
        title: 'Entreprises',
        permission: 'admin:business:read',
        icon: ADMIN_NAV_BUSINESSES_ICON,
        group: 'Activité',
      },
    ],
  },
  {
    id: 'pilotage',
    label: 'Pilotage',
    items: [
      {
        id: 'financial',
        path: adminPath('financial'),
        title: 'Activité financière',
        permission: 'admin:transaction:read',
        icon: ADMIN_NAV_FINANCIAL_ICON,
        group: 'Pilotage',
      },
      {
        id: 'ai',
        path: adminPath('ai'),
        title: 'Supervision IA',
        permission: 'admin:dashboard:read',
        icon: ADMIN_NAV_AI_ICON,
        group: 'Pilotage',
      },
      {
        id: 'languages',
        path: adminPath('languages'),
        title: 'Langues',
        permission: 'admin:dashboard:read',
        icon: ADMIN_NAV_LANGUAGES_ICON,
        group: 'Pilotage',
      },
      {
        id: 'reports',
        path: adminPath('reports'),
        title: 'Rapports',
        permission: 'admin:dashboard:read',
        icon: ADMIN_NAV_REPORTS_ICON,
        group: 'Pilotage',
      },
    ],
  },
  {
    id: 'technique',
    label: 'Technique',
    items: [
      {
        id: 'monitoring',
        path: adminPath('monitoring'),
        title: 'Infrastructure',
        permission: 'admin:integration:read',
        icon: ADMIN_NAV_MONITORING_ICON,
        group: 'Technique',
      },
      {
        id: 'incidents',
        path: adminPath('incidents'),
        title: 'Alertes et incidents',
        permission: 'admin:audit:read',
        icon: ADMIN_NAV_INCIDENTS_ICON,
        group: 'Technique',
      },
    ],
  },
  {
    id: 'gestion',
    label: 'Gestion',
    items: [
      {
        id: 'support',
        path: adminPath('support'),
        title: 'Support',
        permission: 'admin:user:read',
        icon: ADMIN_NAV_SUPPORT_ICON,
        group: 'Gestion',
      },
      {
        id: 'subscriptions',
        path: adminPath('subscriptions'),
        title: 'Abonnements',
        permission: 'admin:subscription:read',
        icon: ADMIN_NAV_SUBSCRIPTIONS_ICON,
        group: 'Gestion',
      },
      {
        id: 'billing',
        path: adminPath('billing'),
        title: 'Facturation',
        permission: 'admin:billing:read',
        icon: ADMIN_NAV_BILLING_ICON,
        group: 'Gestion',
      },
      {
        id: 'content',
        path: adminPath('content'),
        title: 'Contenu et annonces',
        permission: 'admin:subscription:read',
        icon: ADMIN_NAV_CONTENT_ICON,
        group: 'Gestion',
      },
    ],
  },
  {
    id: 'services',
    label: 'Services',
    items: [
      {
        id: 'whatsapp',
        path: adminPath('whatsapp'),
        title: 'WhatsApp',
        permission: 'admin:whatsapp:read',
        icon: ADMIN_NAV_WHATSAPP_ICON,
        group: 'Services',
      },
      {
        id: 'integrations',
        path: adminPath('integrations'),
        title: 'Intégrations',
        permission: 'admin:integration:read',
        icon: ADMIN_NAV_INTEGRATIONS_ICON,
        group: 'Services',
      },
    ],
  },
  {
    id: 'securite',
    label: 'Sécurité et administration',
    items: [
      {
        id: 'audit',
        path: adminPath('audit-logs'),
        title: 'Journaux d’audit',
        permission: 'admin:audit:read',
        icon: ADMIN_NAV_AUDIT_ICON,
        group: 'Sécurité et administration',
      },
      {
        id: 'roles',
        path: adminPath('roles'),
        title: 'Rôles et permissions',
        permission: 'admin:role:manage',
        icon: ADMIN_NAV_ROLES_ICON,
        group: 'Sécurité et administration',
      },
      {
        id: 'security',
        path: adminPath('security'),
        title: 'Sécurité',
        permission: 'admin:audit:read',
        icon: ADMIN_NAV_SECURITY_ICON,
        group: 'Sécurité et administration',
      },
      {
        id: 'settings',
        path: adminPath('settings'),
        title: 'Paramètres',
        permission: 'admin:settings:read',
        icon: ADMIN_NAV_SETTINGS_ICON,
        group: 'Sécurité et administration',
      },
    ],
  },
])

export function navigationFor(permissions) {
  const visible = []
  for (const group of ADMIN_NAV_GROUPS) {
    const items = group.items.filter((item) => hasPermission(permissions, item.permission))
    if (items.length > 0) visible.push({ ...group, items })
  }
  return visible
}

export function navigationItemForPath(pathname, permissions) {
  return navigationFor(permissions).flatMap((group) => group.items).find((item) =>
    isNavigationItemActive(pathname, item.path),
  )
}

export function breadcrumbForPath(pathname) {
  const normalized = typeof pathname === 'string' ? pathname.split('?')[0].split('#')[0] : ''
  return ADMIN_NAV_GROUPS.flatMap((group) => group.items).find((item) =>
    isNavigationItemActive(normalized, item.path),
  )
}

export function isNavigationItemActive(pathname, path) {
  const normalized = typeof pathname === 'string' ? pathname.split('?')[0].split('#')[0] : ''
  if (normalized === path) return true
  return normalized.startsWith(`${path}/`)
}
