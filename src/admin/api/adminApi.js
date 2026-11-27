import {
  ApiError,
  createApiClient,
  createTokenStore,
  resolveBaseUrl,
} from '../../lib/apiClient.js'
import {
  AdminMerchantValidationError,
  buildMerchantQuery,
  cleanMerchantReason,
  isValidMerchantId,
} from '../lib/adminMerchants.js'

export const ADMIN_TOKEN_KEY = 'bizsense.admin.token'

function buildQuery(params = {}, keys = []) {
  const search = new URLSearchParams()
  for (const key of keys) {
    const value = params?.[key]
    if (value === undefined || value === null || value === '') continue
    search.set(key, String(value))
  }
  return search.toString()
}

function requireResourceId(value, label) {
  if (typeof value !== 'string' || !/^[A-Za-z0-9_-]+$/.test(value)) {
    throw new AdminMerchantValidationError(`Identifiant de ${label} invalide.`)
  }
  return encodeURIComponent(value)
}

const API_BASE = resolveBaseUrl(
  typeof import.meta !== 'undefined' && import.meta.env
    ? import.meta.env.VITE_API_BASE_URL || import.meta.env.VITE_API_URL
    : undefined,
  typeof window !== 'undefined' ? window.location.hostname : undefined,
)

export { API_BASE as ADMIN_API_BASE_URL }

/**
 * Client HTTP réservé à l'administration.
 *
 * - jeton stocké sous `bizsense.admin.token`, jamais `bizsense.auth.token` ;
 * - le client de connexion n'envoie jamais d'en-tête Authorization ;
 * - un 401 purge uniquement la session administratrice ;
 * - aucun jeton n'est journalisé ; la réponse de connexion n'est transmise
 *   qu'au contrôleur de session, jamais directement à l'interface.
 */
export function createAdminApi({
  storage,
  baseUrl = API_BASE,
  fetchImpl,
  onUnauthorized,
} = {}) {
  const tokenStore = createTokenStore(storage, ADMIN_TOKEN_KEY)
  let unauthorizedHandler = typeof onUnauthorized === 'function' ? onUnauthorized : null

  // Un client par requête capture le jeton réellement utilisé. Un 401 tardif
  // sur un ancien jeton ne doit jamais purger une session plus récente.
  function authenticatedRequest(path, options) {
    const tokenUsed = tokenStore.read()
    const client = createApiClient({
      baseUrl,
      getToken: () => tokenUsed,
      onUnauthorized: () => {
        if (!tokenUsed || tokenStore.read() !== tokenUsed) return
        tokenStore.clear()
        if (unauthorizedHandler) unauthorizedHandler()
      },
      fetchImpl,
    })
    return client.request(path, options)
  }

  // La connexion ne doit jamais joindre un éventuel jeton admin périmé :
  // un échec d'identifiants resterait sinon présenté comme une session expirée.
  const publicClient = createApiClient({
    baseUrl,
    getToken: () => null,
    onUnauthorized: () => {},
    fetchImpl,
  })

  async function login({ email, password } = {}) {
    const normalizedEmail = typeof email === 'string' ? email.trim().toLowerCase() : ''

    let data
    try {
      data = await publicClient.post('/api/admin/auth/login', {
        email: normalizedEmail,
        password,
      })
    } catch (error) {
      if (error instanceof ApiError && error.status === 429) {
        throw new ApiError(
          'Trop de tentatives de connexion. Réessayez dans quelques minutes.',
          { status: 429, data: error.data },
        )
      }
      throw error
    }

    if (
      !data ||
      typeof data !== 'object' ||
      typeof data.access_token !== 'string' ||
      !data.access_token ||
      data.token_type !== 'admin_access'
    ) {
      throw new ApiError('Réponse d’authentification invalide. Réessayez dans un instant.', {
        status: 502,
        data,
      })
    }

    tokenStore.write(data.access_token)
    return data
  }

  function me() {
    return authenticatedRequest('/api/admin/auth/me')
  }

  function logout() {
    return authenticatedRequest('/api/admin/auth/logout', { method: 'POST' })
  }

  function get(path, options = {}) {
    return authenticatedRequest(path, { ...options, method: 'GET' })
  }

  function dashboard(options = {}) {
    return get('/api/admin/dashboard', options)
  }

  function integrations(options = {}) {
    return get('/api/admin/integrations', options)
  }

  function whatsappStatus(options = {}) {
    return get('/api/admin/whatsapp/status', options)
  }

  function auditLogs(
    {
      page = 1,
      pageSize = 6,
      action = '',
      actorRole = '',
      resourceType = '',
      status = '',
      dateFrom = '',
      dateTo = '',
    } = {},
    options = {},
  ) {
    const query = buildQuery(
      {
        page,
        page_size: pageSize,
        action,
        actor_role: actorRole,
        resource_type: resourceType,
        status,
        date_from: dateFrom,
        date_to: dateTo,
      },
      ['page', 'page_size', 'action', 'actor_role', 'resource_type', 'status', 'date_from', 'date_to'],
    )
    return get(`/api/admin/audit-logs?${query}`, options)
  }

  function transactions(params = {}, options = {}) {
    const query = buildQuery(params, [
      'business_id',
      'type',
      'channel',
      'status',
      'date_from',
      'date_to',
      'page',
      'page_size',
    ])
    return get(`/api/admin/transactions${query ? `?${query}` : ''}`, options)
  }

  function transaction(id, options = {}) {
    return get(`/api/admin/transactions/${requireResourceId(id, 'transaction')}`, options)
  }

  function whatsappConversations(params = {}, options = {}) {
    const query = buildQuery(params, ['page', 'page_size'])
    return get(`/api/admin/whatsapp/conversations${query ? `?${query}` : ''}`, options)
  }

  function whatsappConversation(id, reason, options = {}) {
    const path = `/api/admin/whatsapp/conversations/${requireResourceId(id, 'conversation')}`
    const query = buildQuery({ reason }, ['reason'])
    return get(`${path}${query ? `?${query}` : ''}`, options)
  }

  function roles(options = {}) {
    return get('/api/admin/roles', options)
  }

  function adminAccounts(options = {}) {
    return get('/api/admin/roles/admins', options)
  }

  function permissionOverrides(options = {}) {
    return get('/api/admin/roles/permissions', options)
  }

  function platformSettings(options = {}) {
    return get('/api/admin/settings', options)
  }

  function requireMerchantId(userId) {
    if (!isValidMerchantId(userId)) {
      throw new AdminMerchantValidationError('Identifiant de commerçant invalide.')
    }
    return encodeURIComponent(userId)
  }

  function merchants(params = {}, options = {}) {
    const query = buildMerchantQuery(params)
    return get(`/api/admin/merchants${query ? `?${query}` : ''}`, options)
  }

  function merchant(userId, options = {}) {
    return get(`/api/admin/merchants/${requireMerchantId(userId)}`, options)
  }

  function setMerchantStatus(userId, { status, reason } = {}, options = {}) {
    const id = requireMerchantId(userId)
    if (status !== 'active' && status !== 'suspended') {
      throw new AdminMerchantValidationError('Statut invalide.')
    }
    const cleanedReason = cleanMerchantReason(reason)
    return authenticatedRequest(`/api/admin/merchants/${id}/status`, {
      ...options,
      method: 'PATCH',
      body: { status, reason: cleanedReason },
    })
  }

  function merchantSecurityEvents(userId, params = {}, options = {}) {
    const id = requireMerchantId(userId)
    const query = buildMerchantQuery(params)
    return get(`/api/admin/merchants/${id}/security-events${query ? `?${query}` : ''}`, options)
  }

  function merchantAdminActions(userId, params = {}, options = {}) {
    const id = requireMerchantId(userId)
    const query = buildMerchantQuery(params)
    return get(`/api/admin/merchants/${id}/admin-actions${query ? `?${query}` : ''}`, options)
  }

  function setUnauthorizedHandler(handler) {
    unauthorizedHandler = typeof handler === 'function' ? handler : null
  }

  return {
    login,
    me,
    logout,
    get,
    dashboard,
    integrations,
    whatsappStatus,
    whatsappConversations,
    whatsappConversation,
    auditLogs,
    transactions,
    transaction,
    roles,
    adminAccounts,
    permissionOverrides,
    platformSettings,
    merchants,
    merchant,
    setMerchantStatus,
    merchantSecurityEvents,
    merchantAdminActions,
    setUnauthorizedHandler,
    tokenStore,
  }
}
