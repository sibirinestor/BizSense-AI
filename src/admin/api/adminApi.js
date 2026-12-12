import {
  ApiError,
  createApiClient,
  createTokenStore,
  hasSessionCookie,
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
  // Le navigateur n'écrit plus de jeton : la session admin est un cookie
  // HttpOnly. Les contextes non navigables (tests/outils) gardent le fallback.
  const browserCookieAuth = typeof document !== 'undefined'
  const tokenStore = createTokenStore(browserCookieAuth ? null : storage, ADMIN_TOKEN_KEY)
  let unauthorizedHandler = typeof onUnauthorized === 'function' ? onUnauthorized : null

  // Un client par requête capture le jeton réellement utilisé. Un 401 tardif
  // sur un ancien jeton ne doit jamais purger une session plus récente.
  function authenticatedRequest(path, options) {
    const tokenUsed = tokenStore.read()
    const client = createApiClient({
      baseUrl,
      getToken: () => tokenUsed,
      cookieAuth: browserCookieAuth,
      csrfCookie: 'bizsense_admin_csrf',
      onUnauthorized: () => {
        if (tokenUsed && tokenStore.read() !== tokenUsed) return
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
    cookieAuth: browserCookieAuth,
    csrfCookie: 'bizsense_admin_csrf',
    onUnauthorized: () => {},
    fetchImpl,
  })

  async function login({ email, password, mfa_code = null } = {}) {
    const normalizedEmail = typeof email === 'string' ? email.trim().toLowerCase() : ''
    const body = {
      email: normalizedEmail,
      password,
    }
    // Code TOTP ou code de récupération admin : ne pas le perdre avant l'appel.
    if (mfa_code) body.mfa_code = mfa_code

    let data
    try {
      data = await publicClient.post('/api/admin/auth/login', body)
    } catch (error) {
      if (error instanceof ApiError && error.status === 429) {
        throw new ApiError(
          'Trop de tentatives de connexion. Réessayez dans quelques minutes.',
          { status: 429, data: error.data },
        )
      }
      throw error
    }

    const cookieSession =
      data &&
      typeof data === 'object' &&
      data.token_type === 'admin_access' &&
      !data.access_token
    const enrollment =
      data &&
      typeof data === 'object' &&
      data.mfa_enrollment_required === true &&
      typeof data.enrollment_token === 'string' &&
      data.enrollment_token
    const bearerSession =
      data &&
      typeof data === 'object' &&
      typeof data.access_token === 'string' &&
      data.access_token &&
      data.token_type === 'admin_access'

    if (!bearerSession && !cookieSession && !enrollment) {
      throw new ApiError('Réponse d’authentification invalide. Réessayez dans un instant.', {
        status: 502,
        data,
      })
    }

    if (bearerSession) tokenStore.write(data.access_token)
    return data
  }

  function hasSession() {
    return browserCookieAuth ? hasSessionCookie(true) : Boolean(tokenStore.read())
  }

  function mfaEnroll(enrollmentToken) {
    return createApiClient({
      baseUrl,
      getToken: () => enrollmentToken,
      onUnauthorized: () => {},
      fetchImpl,
    }).post('/api/admin/auth/mfa/setup', { password: null, code: null })
  }

  function mfaActivate(activationToken, code) {
    return publicClient.post('/api/admin/auth/mfa/activate', {
      activation_token: activationToken,
      code,
    })
  }

  function me() {
    return authenticatedRequest('/api/admin/auth/me')
  }

  function logout() {
    return authenticatedRequest('/api/admin/auth/logout', { method: 'POST' })
  }

  function mfaSetup(password, code = null, options = {}) {
    return authenticatedRequest('/api/admin/auth/mfa/setup', {
      ...options,
      method: 'POST',
      body: { password: password || null, code: code || null },
    })
  }

  function mfaEnable(code, options = {}) {
    return authenticatedRequest('/api/admin/auth/mfa/enable', {
      ...options,
      method: 'POST',
      body: { code },
    })
  }


  function mfaDisable(code, options = {}) {
    return authenticatedRequest('/api/admin/auth/mfa/disable', {
      ...options,
      method: 'POST',
      body: { code },
    })
  }

  function get(path, options = {}) {
    return authenticatedRequest(path, { ...options, method: 'GET' })
  }

  function dashboard(options = {}) {
    return get('/api/admin/dashboard', options)
  }

  function monitoring(options = {}) {
    return get('/api/admin/monitoring', options)
  }

  function financialAnalytics(params = {}, options = {}) {
    const query = buildQuery(params, ['days'])
    return get(`/api/admin/analytics/financial${query ? `?${query}` : ''}`, options)
  }

  function aiAnalytics(params = {}, options = {}) {
    const query = buildQuery(params, ['days'])
    return get(`/api/admin/analytics/ai${query ? `?${query}` : ''}`, options)
  }

  function aiUsage(params = {}, options = {}) {
    const query = buildQuery(params, ['days'])
    return get(`/api/admin/analytics/ai-usage${query ? `?${query}` : ''}`, options)
  }

  function aiQuotas(params = {}, options = {}) {
    const query = buildQuery(params, ['days'])
    return get(`/api/admin/ai-quotas${query ? `?${query}` : ''}`, options)
  }

  // Écriture réservée au SUPER_ADMIN (permission non délégable ADMIN_SETTINGS_WRITE).
  function updateAiQuota({ merchantId = null, feature, limit = null } = {}, options = {}) {
    if (typeof feature !== 'string' || !feature.trim()) {
      throw new AdminMerchantValidationError('Fonctionnalité invalide.')
    }
    if (limit !== null && (!Number.isInteger(limit) || limit < 0)) {
      throw new AdminMerchantValidationError('Limite de quota invalide.')
    }
    return authenticatedRequest('/api/admin/ai-quotas', {
      ...options,
      method: 'PATCH',
      body: {
        merchant_id: merchantId === '' ? null : merchantId,
        feature: feature.trim(),
        limit,
      },
    })
  }

  function aiReadiness(options = {}) {
    return get('/api/admin/ai-readiness', options)
  }

  // Coût réellement facturé (facture/export fournisseur) : idempotent côté
  // backend sur billing_reference. Réservé au SUPER_ADMIN.
  function recordAiActualCost(payload, options = {}) {
    return authenticatedRequest('/api/admin/ai-billing/actual-costs', {
      ...options,
      method: 'POST',
      body: payload,
    })
  }

  // Réconciliation des réservations orphelines + archivage logique des
  // anciennes périodes de quota (aucune suppression). SUPER_ADMIN uniquement.
  function reconcileAiMaintenance(options = {}) {
    return authenticatedRequest('/api/admin/ai-maintenance/reconcile', {
      ...options,
      method: 'POST',
      body: {},
    })
  }

  function aiBudgets(options = {}) {
    return get('/api/admin/ai-budgets', options)
  }

  // Lot I (§13) : grille tarifaire versionnée, lecture + publication auditée
  // (garde backend ADMIN_SETTINGS_WRITE). Aucun tarif n'est pré-rempli par
  // l'UI : sans grille publiée, le coût estimé reste « non calculable ».
  function aiPrices(params = {}, options = {}) {
    const query = buildQuery(params, ['provider', 'model', 'active_only'])
    return get(`/api/admin/ai-prices${query ? `?${query}` : ''}`, options)
  }

  function updateAiPrice(payload, options = {}) {
    return authenticatedRequest('/api/admin/ai-prices', {
      ...options,
      method: 'PUT',
      body: payload,
    })
  }

  function updateAiBudget(payload, options = {}) {
    return authenticatedRequest('/api/admin/ai-budgets', {
      ...options,
      method: 'PUT',
      body: payload,
    })
  }

  function languageAnalytics(params = {}, options = {}) {
    const query = buildQuery(params, ['days'])
    return get(`/api/admin/analytics/languages${query ? `?${query}` : ''}`, options)
  }

  function incidentAnalytics(params = {}, options = {}) {
    const query = buildQuery(params, ['hours'])
    return get(`/api/admin/analytics/incidents${query ? `?${query}` : ''}`, options)
  }

  function supportTickets(params = {}, options = {}) {
    const query = buildQuery(params, ['status', 'priority', 'page', 'page_size'])
    return get(`/api/admin/support/tickets${query ? `?${query}` : ''}`, options)
  }

  function createSupportTicket(payload, options = {}) {
    return authenticatedRequest('/api/admin/support/tickets', { ...options, method: 'POST', body: payload })
  }

  function updateSupportTicket(id, payload, options = {}) {
    return authenticatedRequest(`/api/admin/support/tickets/${requireResourceId(id, 'ticket')}`, {
      ...options,
      method: 'PATCH',
      body: payload,
    })
  }

  function addSupportComment(id, body, options = {}) {
    return authenticatedRequest(`/api/admin/support/tickets/${requireResourceId(id, 'ticket')}/comments`, {
      ...options,
      method: 'POST',
      body: { body },
    })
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

  function updatePlatformSetting(payload, options = {}) {
    return authenticatedRequest('/api/admin/settings', {
      ...options,
      method: 'PATCH',
      body: payload,
    })
  }

  function createAdminAccount(payload, options = {}) {
    return authenticatedRequest('/api/admin/roles/admins', {
      ...options,
      method: 'POST',
      body: payload,
    })
  }

  function updateAdminAccount(id, payload, options = {}) {
    return authenticatedRequest(`/api/admin/roles/admins/${requireResourceId(id, 'administrateur')}`, {
      ...options,
      method: 'PATCH',
      body: payload,
    })
  }

  function revokeAdminSessions(id, options = {}) {
    return authenticatedRequest(
      `/api/admin/roles/admins/${requireResourceId(id, 'administrateur')}/revoke-sessions`,
      { ...options, method: 'POST' },
    )
  }

  function setPermissionOverride(payload, options = {}) {
    return authenticatedRequest('/api/admin/roles/permissions', {
      ...options,
      method: 'PUT',
      body: payload,
    })
  }

  function businesses(params = {}, options = {}) {
    const query = buildQuery(params, ['search', 'city', 'page', 'page_size'])
    return get(`/api/admin/businesses${query ? `?${query}` : ''}`, options)
  }

  function business(id, options = {}) {
    return get(`/api/admin/businesses/${requireResourceId(id, 'commerce')}`, options)
  }

  function businessPhone(id, reason, options = {}) {
    const query = buildQuery({ reason }, ['reason'])
    return get(`/api/admin/businesses/${requireResourceId(id, 'commerce')}/phone${query ? `?${query}` : ''}`, options)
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

  function updateMerchantProfile(userId, payload, options = {}) {
    return authenticatedRequest(`/api/admin/merchants/${requireMerchantId(userId)}`, {
      ...options,
      method: 'PATCH',
      body: payload,
    })
  }

  function merchantPhone(userId, reason, options = {}) {
    const query = buildQuery({ reason }, ['reason'])
    return get(
      `/api/admin/merchants/${requireMerchantId(userId)}/phone${query ? `?${query}` : ''}`,
      options,
    )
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

  // Lot C : révocation des sessions marchand (motif backend obligatoire >= 3).
  // Le client impose le meme motif strict (15 caracteres) que les autres
  // actions sensibles admin ; le backend reste l'autorite finale.
  function revokeMerchantSessions(userId, reason, options = {}) {
    const id = requireMerchantId(userId)
    const cleanedReason = cleanMerchantReason(reason)
    return authenticatedRequest(`/api/admin/superadmin/merchants/${id}/revoke-sessions`, {
      ...options,
      method: 'POST',
      body: { reason: cleanedReason },
    })
  }

  function merchantAdminActions(userId, params = {}, options = {}) {
    const id = requireMerchantId(userId)
    const query = buildMerchantQuery(params)
    return get(`/api/admin/merchants/${id}/admin-actions${query ? `?${query}` : ''}`, options)
  }

  // Super Admin console (additif)
  function superadminOverview(params = {}, options = {}) {
    const query = buildQuery(params, ['days'])
    return get(`/api/admin/superadmin/overview${query ? `?${query}` : ''}`, options)
  }
  function globalSearch(q, options = {}) {
    const query = buildQuery({ q }, ['q'])
    return get(`/api/admin/search${query ? `?${query}` : ''}`, options)
  }
  function superadminPlans(options = {}) { return get('/api/admin/superadmin/plans', options) }
  function createSuperadminPlan(payload, options = {}) {
    return authenticatedRequest('/api/admin/superadmin/plans', { ...options, method: 'POST', body: payload })
  }
  function updateSuperadminPlan(code, payload, options = {}) {
    return authenticatedRequest(`/api/admin/superadmin/plans/${encodeURIComponent(code)}`, { ...options, method: 'PATCH', body: payload })
  }
  function superadminSubscriptions(params = {}, options = {}) {
    const query = buildQuery(params, ['status', 'q', 'page', 'page_size'])
    return get(`/api/admin/superadmin/subscriptions${query ? `?${query}` : ''}`, options)
  }
  function createSuperadminSubscription(payload, options = {}) {
    return authenticatedRequest('/api/admin/superadmin/subscriptions', { ...options, method: 'POST', body: payload })
  }
  // Lot D : cycle de vie explicite (motif backend obligatoire >= 3).
  // Aucun paiement n'est impliqué : clôture/renouvellement manuels, audités.
  function closeSuperadminSubscription(subscriptionId, payload = {}, options = {}) {
    const id = requireResourceId(subscriptionId, 'abonnement')
    const reason = cleanMerchantReason(payload?.reason)
    return authenticatedRequest(`/api/admin/superadmin/subscriptions/${id}/close`, {
      ...options,
      method: 'POST',
      body: { reason, target_status: payload?.target_status || 'expired' },
    })
  }
  function renewSuperadminSubscription(subscriptionId, reason, options = {}) {
    const id = requireResourceId(subscriptionId, 'abonnement')
    const cleanedReason = cleanMerchantReason(reason)
    return authenticatedRequest(`/api/admin/superadmin/subscriptions/${id}/renew`, {
      ...options,
      method: 'POST',
      body: { reason: cleanedReason },
    })
  }
  function superadminAnnouncements(options = {}) { return get('/api/admin/superadmin/announcements', options) }
  function createSuperadminAnnouncement(payload, options = {}) {
    return authenticatedRequest('/api/admin/superadmin/announcements', { ...options, method: 'POST', body: payload })
  }
  // Lot E (§9) : édition/publication partielle d'une annonce SQL, auditée côté
  // backend. Aucun envoi externe (stockage seul).
  function updateSuperadminAnnouncement(id, payload, options = {}) {
    const announcementId = requireResourceId(id, 'annonce')
    return authenticatedRequest(`/api/admin/superadmin/announcements/${announcementId}`, { ...options, method: 'PATCH', body: payload })
  }
  function superadminBilling(options = {}) { return get('/api/admin/superadmin/billing', options) }
  function superadminBusinessDetail(id, options = {}) {
    return get(`/api/admin/superadmin/businesses/${requireResourceId(id, 'commerce')}`, options)
  }
  function securitySummary(options = {}) { return get('/api/admin/security/summary', options) }
  async function downloadSuperadminReport(days = 30) {
    const query = buildQuery({ days }, ['days'])
    const tokenUsed = tokenStore.read()
    const headers = new Headers()
    if (tokenUsed) headers.set('Authorization', `Bearer ${tokenUsed}`)
    if (browserCookieAuth) headers.set('X-BizSense-Session-Mode', 'cookie')
    const resp = await (fetchImpl || fetch)(`${baseUrl}/api/admin/superadmin/exports/report.csv${query ? `?${query}` : ''}`, {
      method: 'GET', headers, credentials: browserCookieAuth ? 'include' : undefined,
    })
    if (!resp.ok) throw new ApiError('Impossible de télécharger le rapport.', { status: resp.status })
    const blob = await resp.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `bizsense-superadmin-report-${days}d.csv`
    link.click()
    URL.revokeObjectURL(url)
  }

  function setUnauthorizedHandler(handler) {
    unauthorizedHandler = typeof handler === 'function' ? handler : null
  }

  return {
    login,
    me,
    logout,
    hasSession,
    mfaEnroll,
    mfaActivate,
    mfaSetup,
    mfaEnable,
    mfaDisable,
    get,
    dashboard,
    monitoring,
    financialAnalytics,
    aiAnalytics,
    aiUsage,
    aiQuotas,
    updateAiQuota,
    aiReadiness,
    recordAiActualCost,
    reconcileAiMaintenance,
    aiBudgets,
    updateAiBudget,
    languageAnalytics,
    incidentAnalytics,
    supportTickets,
    createSupportTicket,
    updateSupportTicket,
    addSupportComment,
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
    updatePlatformSetting,
    createAdminAccount,
    updateAdminAccount,
    revokeAdminSessions,
    setPermissionOverride,
    businesses,
    business,
    businessPhone,
    merchants,
    merchant,
    updateMerchantProfile,
    merchantPhone,
    setMerchantStatus,
    merchantSecurityEvents,
    merchantAdminActions,
    revokeMerchantSessions,
    superadminOverview,
    globalSearch,
    superadminPlans,
    createSuperadminPlan,
    updateSuperadminPlan,
    superadminSubscriptions,
    createSuperadminSubscription,
    closeSuperadminSubscription,
    renewSuperadminSubscription,
    superadminAnnouncements,
    createSuperadminAnnouncement,
    updateSuperadminAnnouncement,
    superadminBilling,
    superadminBusinessDetail,
    securitySummary,
    downloadSuperadminReport,
    setUnauthorizedHandler,
    tokenStore,
  }
}
