import {
  createApiClient,
  createTokenStore,
  hasSessionCookie,
  resolveBaseUrl,
} from './apiClient.js'

const API_BASE = resolveBaseUrl(
  typeof import.meta !== 'undefined' && import.meta.env
    ? import.meta.env.VITE_API_BASE_URL || import.meta.env.VITE_API_URL
    : undefined,
  typeof window !== 'undefined' ? window.location.hostname : undefined,
)
const browserCookieAuth = typeof document !== 'undefined'
// En navigateur, la session vit exclusivement dans un cookie HttpOnly. Le
// stockage de jeton n'est conservé que pour les contextes non navigables
// (outils/API), afin de ne jamais réintroduire de jeton lisible par JavaScript.
const tokenStore = createTokenStore(browserCookieAuth ? null : undefined)

let unauthorizedHandler = null

export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = handler
}

export function readToken() {
  return tokenStore.read()
}

export function writeToken(token) {
  tokenStore.write(token)
}

export function clearToken() {
  tokenStore.clear()
}

export function hasSession() {
  return browserCookieAuth ? hasSessionCookie() : Boolean(readToken())
}

export const api = createApiClient({
  baseUrl: API_BASE,
  getToken: readToken,
  cookieAuth: browserCookieAuth,
  onUnauthorized: () => {
    if (unauthorizedHandler) unauthorizedHandler()
  },
})


function scope(businessId) {
  return businessId ? `?business_id=${encodeURIComponent(businessId)}` : ''
}

/* ----------------------------- Authentification ----------------------------- */

export function newIdempotencyKey() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `key-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`
}

export const authApi = {
  register: (payload) => api.post('/api/auth/register', payload),
  login: (payload) => api.post('/api/auth/login', payload),
  // Connexion Google : la config est publique (client_id + callback), l'échange
  // du code se fait côté backend avec le client secret.
  googleConfig: () => api.get('/api/auth/google/config'),
  googleLogin: (payload) => api.post('/api/auth/google', payload),
  requestLoginCode: (phoneNumber) =>
    api.post('/api/auth/otp/request', { phone_number: phoneNumber }),
  verifyLoginCode: (phoneNumber, code) =>
    api.post('/api/auth/otp/verify', { phone_number: phoneNumber, code }),
  requestPhoneVerification: () => api.post('/api/auth/phone/verification/request'),
  confirmPhoneVerification: (code) =>
    api.post('/api/auth/phone/verification/confirm', { code }),
  requestPhoneChange: (phoneNumber) =>
    api.post('/api/auth/phone/change/request', { phone_number: phoneNumber }),
  confirmPhoneChange: (phoneNumber, code) =>
    api.post('/api/auth/phone/change/confirm', { phone_number: phoneNumber, code }),
  changeEmail: (email, password) =>
    api.post('/api/auth/email/change', { email, password }),
  confirmEmailChange: (email, code) =>
    api.post('/api/auth/email/change/confirm', { email, code }),
  verify: (token) => api.post('/api/auth/verify', { token }),
  resendVerification: (email) => api.post('/api/auth/resend-verification', { email }),
  // Vérification OTP commune (e-mail Resend + WhatsApp Meta). Canal explicite.
  requestVerification: (payload) => api.post('/api/auth/verification/request', payload),
  confirmVerification: (payload) => api.post('/api/auth/verification/confirm', payload),
  resendVerificationOtp: (payload) => api.post('/api/auth/verification/resend', payload),
  forgotPassword: (email) => api.post('/api/auth/forgot-password', { email }),
  resetPassword: (token, newPassword) =>
    api.post('/api/auth/reset-password', { token, new_password: newPassword }),
  logout: () => api.post('/api/auth/logout', {}),
  me: () => api.get('/api/auth/me'),
}

/* ------------------------- Inscription WhatsApp-first ------------------------ */

/**
 * Échange le lien d'accès personnel reçu sur WhatsApp.
 * Le lien ne connecte jamais directement : le serveur renvoie seulement le
 * numéro à confirmer et envoie un code à saisir dans l'écran de connexion.
 */
export const accessApi = {
  exchange: (token) => api.post('/api/onboarding/access/exchange', { token }),
}

/* --------------------------------- Catalogue -------------------------------- */

export const catalogApi = {
  listProducts: (businessId) =>
    api.get(
      `/api/products?include_inactive=true${businessId ? `&business_id=${encodeURIComponent(businessId)}` : ''}`,
    ),
  createProduct: (businessId, payload) => api.post(`/api/products${scope(businessId)}`, payload),
  updateProduct: (businessId, id, payload) => api.patch(`/api/products/${id}${scope(businessId)}`, payload),
  // Ajustement de stock tracé (§6) : jamais un PATCH de `quantity`.
  createStockMovement: (businessId, productId, payload) =>
    api.post(`/api/products/${encodeURIComponent(productId)}/stock-movements${scope(businessId)}`, payload),
  deleteProduct: (businessId, id) => api.delete(`/api/products/${id}${scope(businessId)}`),
  listCategories: (businessId) => api.get(`/api/categories${scope(businessId)}`),
  createCategory: (businessId, payload) => api.post(`/api/categories${scope(businessId)}`, payload),
  updateCategory: (businessId, id, payload) => api.patch(`/api/categories/${id}${scope(businessId)}`, payload),
  deleteCategory: (businessId, id) => api.delete(`/api/categories/${id}${scope(businessId)}`),
}

/* --------------------------- Documents importés --------------------------- */
// Aperçu multipart (même patron FormData que le tour vocal) : aucune écriture
// tant que l’humain n’a pas confirmé l’import de produits ci-dessous.
export const documentsApi = {
  previewDocument: (file, businessId) => {
    const formData = new FormData()
    formData.append('file', file)
    return api.request(`/api/documents/preview${scope(businessId)}`, {
      method: 'POST',
      body: formData,
    })
  },
  importProducts: (businessId, payload) =>
    api.post(`/api/documents/import-products${scope(businessId)}`, payload),
}

/* ---------------------------------- Ventes ---------------------------------- */

export const salesApi = {
  list: (businessId) => api.get(`/api/sales${scope(businessId)}`),
  get: (businessId, id) => api.get(`/api/sales/${id}${scope(businessId)}`),
  create: (businessId, payload, idempotencyKey = newIdempotencyKey()) =>
    api.request(`/api/sales${scope(businessId)}`, {
      method: 'POST',
      body: payload,
      headers: { 'Idempotency-Key': idempotencyKey },
    }),
  update: (businessId, id, payload) => api.patch(`/api/sales/${id}${scope(businessId)}`, payload),
  confirm: (businessId, id, payload) => api.post(`/api/sales/${id}/confirm${scope(businessId)}`, payload || null),
  cancel: (businessId, id) => api.post(`/api/sales/${id}/cancel${scope(businessId)}`, null),
}

/* --------------------------- Comptes & créances --------------------------- */

export const financialAccountsApi = {
  list: (businessId) => api.get(`/api/financial-accounts${scope(businessId)}`),
  create: (businessId, payload) => api.post(`/api/financial-accounts${scope(businessId)}`, payload),
  update: (businessId, id, payload) =>
    api.patch(`/api/financial-accounts/${id}${scope(businessId)}`, payload),
  declare: (businessId, id, payload, idempotencyKey) =>
    api.request(`/api/financial-accounts/${id}/declarations${scope(businessId)}`, {
      method: 'POST',
      body: payload,
      headers: { 'Idempotency-Key': idempotencyKey },
    }),
}

export const receivablesApi = {
  list: (businessId) => api.get(`/api/receivables${scope(businessId)}`),
  repay: (businessId, id, payload, idempotencyKey) =>
    api.request(`/api/receivables/${id}/repayments${scope(businessId)}`, {
      method: 'POST',
      body: payload,
      headers: { 'Idempotency-Key': idempotencyKey },
    }),
}

export const customersApi = {
  list: (businessId) => api.get(`/api/customers${scope(businessId)}`),
  // Recherche serveur : les listes sont paginées, chercher un client dans la
  // seule première page recréerait un doublon au-delà de 200 clients.
  search: (businessId, name) => {
    const params = new URLSearchParams({ search: name || '', limit: '20' })
    if (businessId) params.set('business_id', businessId)
    return api.get(`/api/customers?${params.toString()}`)
  },
  create: (businessId, payload) => api.post(`/api/customers${scope(businessId)}`, payload),
}

export const reconciliationApi = {
  list: (businessId) => api.get(`/api/reconciliations${scope(businessId)}`),
  preview: (businessId, accountId, closeDate) => {
    const params = new URLSearchParams({ account_id: accountId, close_date: closeDate })
    if (businessId) params.set('business_id', businessId)
    return api.get(`/api/reconciliations/preview?${params.toString()}`)
  },
  close: (businessId, payload, idempotencyKey) =>
    api.request(`/api/reconciliations${scope(businessId)}`, {
      method: 'POST',
      body: payload,
      headers: { 'Idempotency-Key': idempotencyKey },
    }),
}

/* ------------------------------- Transactions ------------------------------- */

export const transactionsApi = {
  list: (businessId, { from, to, limit, offset } = {}) => {
    const params = new URLSearchParams()
    if (businessId) params.set('business_id', businessId)
    if (from) params.set('occurred_from', from)
    if (to) params.set('occurred_to', to)
    if (limit) params.set('limit', String(limit))
    if (offset) params.set('offset', String(offset))
    const query = params.toString()
    return api.get(`/api/transactions${query ? `?${query}` : ''}`)
  },
  create: (businessId, payload, idempotencyKey) =>
    api.request(`/api/transactions${scope(businessId)}`, {
      method: 'POST',
      body: payload,
      headers: { 'Idempotency-Key': idempotencyKey },
    }),
  correct: (businessId, id, payload) =>
    api.post(`/api/transactions/${id}/correct${scope(businessId)}`, payload),
  cancel: (businessId, id, payload) =>
    api.post(`/api/transactions/${id}/cancel${scope(businessId)}`, payload),
}

/* ------------------------------- Analyses IA ------------------------------- */

export const aiApi = {
  list: (businessId, limit = 10) => {
    const params = new URLSearchParams({ limit: String(limit) })
    if (businessId) params.set('business_id', businessId)
    return api.get(`/api/ai/analyses?${params.toString()}`)
  },
  explain: (businessId, closeId, idempotencyKey) => {
    const params = businessId ? `?business_id=${encodeURIComponent(businessId)}` : ''
    return api.request(`/api/ai/explain-reconciliation${params}`, {
      method: 'POST',
      body: { close_id: closeId },
      headers: { 'Idempotency-Key': idempotencyKey },
    })
  },
}

/* ------------------------------- Rapports --------------------------------- */

export const reportsApi = {
  weeklySummary: (businessId, weekStart) => {
    const params = new URLSearchParams()
    if (businessId) params.set('business_id', businessId)
    if (weekStart) params.set('week_start', weekStart)
    return api.get(`/api/reports/weekly-summary?${params.toString()}`)
  },
}

/* ---------------------------- Notifications ------------------------------- */

export const notificationsApi = {
  list: ({ unreadOnly = false, limit = 50 } = {}) => {
    const params = new URLSearchParams()
    if (unreadOnly) params.set('unread_only', 'true')
    if (limit) params.set('limit', String(limit))
    const qs = params.toString()
    return api.get(`/api/intelligence/notifications${qs ? `?${qs}` : ''}`)
  },
  markRead: (id) => api.patch(`/api/intelligence/notifications/${encodeURIComponent(id)}/read`, {}),
  markAllRead: () => api.post('/api/intelligence/notifications/read-all', {}),
  dismiss: (id) => api.delete(`/api/intelligence/notifications/${encodeURIComponent(id)}`),
  getPreferences: () => api.get('/api/intelligence/notifications/preferences'),
  updatePreferences: (payload) => api.put('/api/intelligence/notifications/preferences', payload),
}

/* --------------------------- Équipe du commerce --------------------------- */
// Lot B : membres, invitations, rôles internes. Le backend reste l’autorité
// (permission d’équipe vérifiée côté serveur, dernier propriétaire protégé).

export const businessTeamApi = {
  members: (businessId, { search = '', page = 1, pageSize = 25 } = {}) => {
    const params = new URLSearchParams()
    if (businessId) params.set('business_id', businessId)
    if (search) params.set('search', search)
    params.set('page', String(page))
    params.set('page_size', String(pageSize))
    return api.get(`/api/business-team/members?${params.toString()}`)
  },
  invitations: (businessId) =>
    api.get(`/api/business-team/invitations${businessId ? `?business_id=${encodeURIComponent(businessId)}` : ''}`),
  invite: (payload, businessId) =>
    api.post(`/api/business-team/invitations${businessId ? `?business_id=${encodeURIComponent(businessId)}` : ''}`, payload),
  revokeInvitation: (invitationId, businessId) =>
    api.post(`/api/business-team/invitations/${encodeURIComponent(invitationId)}/revoke${businessId ? `?business_id=${encodeURIComponent(businessId)}` : ''}`, {}),
  acceptInvitation: (token) => api.post('/api/business-team/invitations/accept', { token }),
  declineInvitation: (token) => api.post('/api/business-team/invitations/decline', { token }),
  changeRole: (userId, role, businessId) =>
    api.post(`/api/business-team/members/${encodeURIComponent(userId)}/role${businessId ? `?business_id=${encodeURIComponent(businessId)}` : ''}`, { role }),
  suspend: (userId, reason, businessId) =>
    api.post(`/api/business-team/members/${encodeURIComponent(userId)}/suspend${businessId ? `?business_id=${encodeURIComponent(businessId)}` : ''}`, { reason: reason || null }),
  reactivate: (userId, businessId) =>
    api.post(`/api/business-team/members/${encodeURIComponent(userId)}/reactivate${businessId ? `?business_id=${encodeURIComponent(businessId)}` : ''}`, {}),
  revoke: (userId, reason, businessId) =>
    api.post(`/api/business-team/members/${encodeURIComponent(userId)}/revoke${businessId ? `?business_id=${encodeURIComponent(businessId)}` : ''}`, { reason: reason || null }),
  revokeSessions: (userId, businessId) =>
    api.post(`/api/business-team/members/${encodeURIComponent(userId)}/revoke-sessions${businessId ? `?business_id=${encodeURIComponent(businessId)}` : ''}`, {}),
}

/* ------------------------------- WhatsApp --------------------------------- */

export const whatsappApi = {
  status: () => api.get('/api/whatsapp/status'),
  linkCode: (businessId) =>
    api.post('/api/whatsapp/link-code', { business_id: businessId }),
  createLinkCode: (businessId) => api.post(`/api/whatsapp/link-code${scope(businessId)}`),
  unlink: () => api.delete('/api/whatsapp/link'),
}

/* --------------------------------- Assistant -------------------------------- */

export const assistantApi = {
  // La route de simulation rattache le message au commerce de l'utilisateur connecté.
  send: (payload) => api.post('/api/simulate/whatsapp', payload),
  conversations: (businessId) => api.get(`/api/conversations${scope(businessId)}`),
  conversation: (businessId, id) => api.get(`/api/conversations/${id}${scope(businessId)}`),

  /**
   * Un tour vocal : audio multipart + clé d'idempotence unique du tour.
   * Le commerce est résolu côté serveur depuis la session : aucun
   * `business_id` n'est envoyé par l'interface.
   */
  voiceTurn: (formData, idempotencyKey) =>
    api.request('/api/assistant/voice/turn', {
      method: 'POST',
      body: formData,
      headers: { 'Idempotency-Key': idempotencyKey },
      timeoutMs: 120000,
    }),
  textTurn: (payload, idempotencyKey = newIdempotencyKey()) =>
    api.request('/api/assistant/text/turn', {
      method: 'POST',
      body: payload,
      headers: { 'Idempotency-Key': idempotencyKey },
      timeoutMs: 120000,
    }),
  pending: (id) => api.get(`/api/pending-confirmations/${id}`),
  pendingList: (businessId, status = 'pending', conversationId = null) => {
    const params = new URLSearchParams({ status })
    if (businessId) params.set('business_id', businessId)
    if (conversationId) params.set('conversation_id', conversationId)
    return api.get(`/api/pending-confirmations?${params.toString()}`)
  },
  confirmPending: (id) => api.post(`/api/pending-confirmations/${id}/confirm`, null),
  cancelPending: (id) => api.post(`/api/pending-confirmations/${id}/cancel`, null),
  patchPending: (id, payload) => api.patch(`/api/pending-confirmations/${id}`, payload),
}
