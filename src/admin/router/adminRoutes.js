/**
 * Base du back-office, configurable au déploiement.
 *
 * Le back-office n'est plus monté sur `/admin` : cette route était à la fois
 * connue de tous et facile à confondre avec l'espace marchand. La base est lue
 * depuis `VITE_ADMIN_BASE_PATH` (défaut `/espace-pilotage`) afin de pouvoir la
 * changer sans réécrire l'application ni les tests.
 *
 * Rappel : un chemin peu deviné n'est jamais un mécanisme de sécurité. La
 * protection réelle est côté backend (`get_current_admin_user`, permissions).
 */
export const DEFAULT_ADMIN_BASE_PATH = '/espace-pilotage'

function readConfiguredBasePath() {
  try {
    const raw = typeof import.meta !== 'undefined' ? import.meta.env?.VITE_ADMIN_BASE_PATH : ''
    if (typeof raw === 'string') return raw
  } catch {
    /* environnement sans import.meta : on garde la valeur par défaut */
  }
  return ''
}

/** Normalise une base : commence par `/`, sans `/` final ni segment `.`/`..`. */
export function normalizeAdminBasePath(raw) {
  const fallback = DEFAULT_ADMIN_BASE_PATH
  const value = typeof raw === 'string' ? raw.trim() : ''
  if (!value) return fallback
  let path = value.startsWith('/') ? value : `/${value}`
  path = path.split('?')[0].split('#')[0]
  try {
    path = new URL(path, 'https://admin.invalid').pathname
  } catch {
    return fallback
  }
  path = path.replace(/\/{2,}/g, '/')
  if (path.length > 1) path = path.replace(/\/+$/, '')
  // Une base vide, racine ou réservée casserait le routage de l'espace marchand.
  if (!path || path === '/' || path === '/api') return fallback
  return path
}

export const ADMIN_BASE_PATH = normalizeAdminBasePath(readConfiguredBasePath())
export const ADMIN_ROOT = ADMIN_BASE_PATH

/** Construit un chemin du back-office : `adminPath('merchants')`. */
export function adminPath(suffix = '') {
  const clean = typeof suffix === 'string' ? suffix.trim().replace(/^\/+/, '') : ''
  return clean ? `${ADMIN_ROOT}/${clean}` : ADMIN_ROOT
}

export const ADMIN_LOGIN_PATH = adminPath('login')
export const ADMIN_DASHBOARD_PATH = adminPath('dashboard')
export const ADMIN_FORBIDDEN_PATH = adminPath('forbidden')
export const ADMIN_MERCHANTS_PATH = adminPath('merchants')
export const ADMIN_MERCHANT_DETAIL_PREFIX = `${ADMIN_MERCHANTS_PATH}/`
export const ADMIN_BUSINESSES_PATH = adminPath('businesses')
export const ADMIN_BUSINESS_DETAIL_PREFIX = `${ADMIN_BUSINESSES_PATH}/`
export const ADMIN_TRANSACTIONS_PATH = adminPath('transactions')
export const ADMIN_TRANSACTION_DETAIL_PREFIX = `${ADMIN_TRANSACTIONS_PATH}/`

export const ADMIN_DATA_ROUTES = Object.freeze([
  {
    path: adminPath('businesses'),
    page: 'businesses',
    title: 'Entreprises',
    permission: 'admin:business:read',
  },
  {
    path: adminPath('transactions'),
    page: 'transactions',
    title: 'Transactions',
    permission: 'admin:transaction:read',
  },
  {
    path: adminPath('whatsapp'),
    page: 'whatsapp',
    title: 'WhatsApp',
    permission: 'admin:whatsapp:read',
  },
  {
    path: adminPath('integrations'),
    page: 'integrations',
    title: 'Intégrations',
    permission: 'admin:integration:read',
  },
  {
    path: adminPath('audit-logs'),
    page: 'audit',
    title: 'Journaux d’audit',
    permission: 'admin:audit:read',
  },
  {
    path: adminPath('roles'),
    page: 'roles',
    title: 'Rôles et permissions',
    permission: 'admin:role:manage',
  },
  {
    path: adminPath('settings'),
    page: 'settings',
    title: 'Paramètres',
    permission: 'admin:settings:read',
  },
  {
    path: adminPath('financial'),
    page: 'financial',
    title: 'Activité financière',
    permission: 'admin:transaction:read',
  },
  {
    path: adminPath('ai'),
    page: 'ai',
    title: 'Supervision IA',
    permission: 'admin:dashboard:read',
  },
  {
    path: adminPath('languages'),
    page: 'languages',
    title: 'Langues',
    permission: 'admin:dashboard:read',
  },
  {
    path: adminPath('incidents'),
    page: 'incidents',
    title: 'Alertes et incidents',
    permission: 'admin:audit:read',
  },
  {
    path: adminPath('monitoring'),
    page: 'monitoring',
    title: 'Infrastructure',
    permission: 'admin:integration:read',
  },
  {
    path: adminPath('support'),
    page: 'support',
    title: 'Support',
    permission: 'admin:user:read',
  },
  {
    path: adminPath('reports'),
    page: 'reports',
    title: 'Rapports',
    permission: 'admin:dashboard:read',
  },
  {
    path: adminPath('subscriptions'),
    page: 'subscriptions',
    title: 'Abonnements',
    permission: 'admin:subscription:read',
  },
  {
    path: adminPath('billing'),
    page: 'billing',
    title: 'Facturation',
    permission: 'admin:billing:read',
  },
  {
    path: adminPath('content'),
    page: 'content',
    title: 'Contenu et annonces',
    permission: 'admin:subscription:read',
  },
  {
    path: adminPath('security'),
    page: 'security',
    title: 'Sécurité',
    permission: 'admin:audit:read',
  },
])

export const ADMIN_PLACEHOLDER_ROUTES = Object.freeze([])

const ROUTE_TITLES = Object.freeze({
  [ADMIN_LOGIN_PATH]: 'Connexion',
  [ADMIN_DASHBOARD_PATH]: 'Vue d’ensemble',
  [ADMIN_FORBIDDEN_PATH]: 'Accès refusé',
  [ADMIN_MERCHANTS_PATH]: 'Commerçants',
  [adminPath('merchants/:user_id')]: 'Fiche commerçant',
  [adminPath('businesses/:business_id')]: 'Fiche commerce',
  [adminPath('transactions')]: 'Transactions',
  [adminPath('whatsapp')]: 'WhatsApp',
  [adminPath('integrations')]: 'Intégrations',
  [adminPath('audit-logs')]: 'Journaux d’audit',
  [adminPath('roles')]: 'Rôles et permissions',
  [adminPath('settings')]: 'Paramètres',
  [adminPath('businesses')]: 'Entreprises',
  [adminPath('financial')]: 'Activité financière',
  [adminPath('ai')]: 'Supervision IA',
  [adminPath('languages')]: 'Langues',
  [adminPath('incidents')]: 'Alertes et incidents',
  [adminPath('monitoring')]: 'Infrastructure',
  [adminPath('support')]: 'Support',
  [adminPath('reports')]: 'Rapports',
  [adminPath('subscriptions')]: 'Abonnements',
  [adminPath('billing')]: 'Facturation',
  [adminPath('content')]: 'Contenu et annonces',
  [adminPath('security')]: 'Sécurité',
})

export function normalizeAdminPathname(pathname) {
  if (typeof pathname !== 'string' || !pathname.trim()) return '/'
  let value = pathname.split('?')[0].split('#')[0].trim()
  if (!value.startsWith('/')) value = `/${value}`
  try {
    // Résout les segments `.` / `..` et les encodages équivalents.
    value = new URL(value, 'https://admin.invalid').pathname
  } catch {
    /* conserve la valeur nettoyée */
  }
  value = value.replace(/\/{2,}/g, '/')
  if (value.length > 1) value = value.replace(/\/+$/, '')
  return value || '/'
}

export function isAdminPathname(pathname) {
  const path = normalizeAdminPathname(pathname)
  return path === ADMIN_ROOT || path.startsWith(`${ADMIN_ROOT}/`)
}

export function parseAdminQuery(search) {
  const params = new URLSearchParams(typeof search === 'string' ? search : '')
  return Object.fromEntries(params)
}

export function readAdminLocation(location) {
  const pathname = normalizeAdminPathname(location?.pathname || '/')
  const search = typeof location?.search === 'string' ? location.search : ''
  return { pathname, search, query: parseAdminQuery(search) }
}

function decodeURIComponentSafe(value) {
  try {
    return decodeURIComponent(value)
  } catch {
    return null
  }
}

export function matchAdminRoute(pathname) {
  const path = normalizeAdminPathname(pathname)

  if (path === ADMIN_ROOT) {
    return {
      kind: 'redirect',
      to: ADMIN_DASHBOARD_PATH,
      title: 'Administration',
    }
  }

  if (path === ADMIN_LOGIN_PATH) {
    return {
      kind: 'page',
      page: 'login',
      path,
      title: ROUTE_TITLES[ADMIN_LOGIN_PATH],
      permission: null,
    }
  }

  if (path === ADMIN_DASHBOARD_PATH) {
    return {
      kind: 'page',
      page: 'dashboard',
      path,
      title: ROUTE_TITLES[ADMIN_DASHBOARD_PATH],
      permission: 'admin:dashboard:read',
    }
  }

  if (path === ADMIN_MERCHANTS_PATH) {
    return {
      kind: 'page',
      page: 'merchants',
      path,
      title: ROUTE_TITLES[ADMIN_MERCHANTS_PATH],
      permission: 'admin:user:read',
      placeholder: false,
    }
  }

  if (path.startsWith(ADMIN_MERCHANT_DETAIL_PREFIX)) {
    const rawId = path.slice(ADMIN_MERCHANT_DETAIL_PREFIX.length)
    // Un seul segment non vide : `/merchants/a/b` n'est pas une fiche.
    if (rawId && !rawId.includes('/')) {
      const userId = decodeURIComponentSafe(rawId)
      if (userId && /^[A-Za-z0-9_-]+$/.test(userId)) {
        return {
          kind: 'page',
          page: 'merchants-detail',
          path,
          title: 'Fiche commerçant',
          permission: 'admin:user:read',
          placeholder: false,
          param: { name: 'user_id', value: userId },
        }
      }
    }
  }

  if (path.startsWith(ADMIN_BUSINESS_DETAIL_PREFIX)) {
    const rawId = path.slice(ADMIN_BUSINESS_DETAIL_PREFIX.length)
    if (rawId && !rawId.includes('/')) {
      const businessId = decodeURIComponentSafe(rawId)
      if (businessId && /^[A-Za-z0-9_-]+$/.test(businessId)) {
        return {
          kind: 'page',
          page: 'business-detail',
          path,
          title: 'Fiche commerce',
          permission: 'admin:business:read',
          placeholder: false,
          param: { name: 'business_id', value: businessId },
        }
      }
    }
  }

  if (path.startsWith(ADMIN_TRANSACTION_DETAIL_PREFIX)) {
    const rawId = path.slice(ADMIN_TRANSACTION_DETAIL_PREFIX.length)
    if (rawId && !rawId.includes('/')) {
      const transactionId = decodeURIComponentSafe(rawId)
      if (transactionId && /^[A-Za-z0-9_-]+$/.test(transactionId)) {
        return {
          kind: 'page',
          page: 'transaction-detail',
          path,
          title: 'Détail de la transaction',
          permission: 'admin:transaction:read',
          placeholder: false,
          param: { name: 'transaction_id', value: transactionId },
        }
      }
    }
  }

  const dataRoute = ADMIN_DATA_ROUTES.find((route) => route.path === path)
  if (dataRoute) {
    return {
      kind: 'page',
      page: dataRoute.page,
      path,
      title: dataRoute.title,
      permission: dataRoute.permission,
      placeholder: false,
    }
  }

  const placeholderRoute = ADMIN_PLACEHOLDER_ROUTES.find((route) => route.path === path)
  if (placeholderRoute) {
    return {
      kind: 'page',
      page: placeholderRoute.page,
      path,
      title: placeholderRoute.title,
      permission: placeholderRoute.permission,
      placeholder: true,
      description: placeholderRoute.description,
    }
  }

  if (path === ADMIN_FORBIDDEN_PATH) {
    return {
      kind: 'page',
      page: 'forbidden',
      path,
      title: ROUTE_TITLES[ADMIN_FORBIDDEN_PATH],
      permission: null,
    }
  }

  return {
    kind: 'notfound',
    page: 'notfound',
    path,
    title: 'Page introuvable',
    permission: null,
  }
}

/**
 * N'accepte qu'un chemin interne au back-office.
 * Les segments `..` et les URL absolues sont résolus puis rejetés s'ils sortent
 * de la base, afin qu'un paramètre `next` ne puisse jamais ramener vers
 * l'espace marchand.
 */
export function safeAdminNext(next, fallback = ADMIN_DASHBOARD_PATH) {
  if (typeof next !== 'string') return fallback
  const value = next.trim()
  if (value !== ADMIN_ROOT && !value.startsWith(`${ADMIN_ROOT}/`)) return fallback

  let url
  try {
    url = new URL(value, 'https://admin.invalid')
  } catch {
    return fallback
  }

  if (url.origin !== 'https://admin.invalid') return fallback
  const pathname = normalizeAdminPathname(url.pathname)
  if (pathname !== ADMIN_ROOT && !pathname.startsWith(`${ADMIN_ROOT}/`)) return fallback
  if (pathname === ADMIN_LOGIN_PATH) return fallback

  return `${pathname}${url.search}`
}

export function adminLoginHref(next, fallback = ADMIN_DASHBOARD_PATH) {
  return `${ADMIN_LOGIN_PATH}?next=${encodeURIComponent(safeAdminNext(next, fallback))}`
}
