import { ApiError } from '../../lib/apiClient.js'
import { formatDateShort } from '../../lib/format.js'
import {
  ADMIN_BUSINESSES_PATH,
  ADMIN_BUSINESS_DETAIL_PREFIX,
  ADMIN_MERCHANT_DETAIL_PREFIX,
  ADMIN_MERCHANTS_PATH,
} from '../router/adminRoutes.js'

export const MERCHANT_STATUS_LABELS = Object.freeze({
  active: 'Actif',
  suspended: 'Suspendu',
})

const MERCHANT_STATUS_TONES = Object.freeze({
  active: 'ok',
  suspended: 'warn',
})

const PLACEHOLDER_REASONS = Object.freeze([
  'test', 'testing', 'aaaaa', 'raison', 'reason', 'ok', 'n/a', 'na', 'none',
  '123456', 'test test', 'admin', 'check', 'verification', 'controle', 'contrôle',
])

export class AdminMerchantValidationError extends Error {
  constructor(message) {
    super(message)
    this.name = 'AdminMerchantValidationError'
  }
}

function invalidPayload(path, value) {
  throw new ApiError('La réponse du serveur est invalide. Réessayez dans un instant.', {
    status: 502,
    data: { path, value },
  })
}

function requireString(source, key, { nullable = false } = {}) {
  const value = source?.[key]
  if (value === null && nullable) return null
  if (typeof value !== 'string') invalidPayload(key, value)
  return value
}

function requireBoolean(source, key) {
  const value = source?.[key]
  if (typeof value !== 'boolean') invalidPayload(key, value)
  return value
}

function requireCount(source, key) {
  const value = source?.[key]
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) invalidPayload(key, value)
  return value
}

function requirePagination(payload) {
  const pagination = payload?.pagination
  requireCount(pagination, 'page')
  requireCount(pagination, 'page_size')
  requireCount(pagination, 'total')
  requireCount(pagination, 'pages')
  return {
    page: pagination.page,
    page_size: pagination.page_size,
    total: pagination.total,
    pages: pagination.pages,
  }
}

/** Motif administratif : au moins 15 caractères utiles, et non artifice. */
export function cleanMerchantReason(reason) {
  if (typeof reason !== 'string') {
    throw new AdminMerchantValidationError('Motif obligatoire')
  }
  const value = reason.trim()
  if (value.length < 15) {
    throw new AdminMerchantValidationError('Le motif doit contenir au moins 15 caractères significatifs.')
  }
  const normalized = value.toLowerCase()
  if (PLACEHOLDER_REASONS.includes(normalized)) {
    throw new AdminMerchantValidationError('Ce motif n’est pas recevable.')
  }
  const compact = normalized.replace(/\s+/g, '')
  if (![...compact].some((char) => char >= 'a' && char <= 'z')) {
    throw new AdminMerchantValidationError('Le motif doit contenir du texte explicite.')
  }
  if (new Set(compact).size <= 3) {
    throw new AdminMerchantValidationError('Le motif est manifestement artificiel.')
  }
  const dominant = Math.max(...[...new Set(compact)].map((char) => compact.split(char).length - 1))
  if (dominant > compact.length * 0.6) {
    throw new AdminMerchantValidationError('Le motif est manifestement artificiel.')
  }
  return value
}

export function normalizeMerchant(payload) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) invalidPayload('merchant', payload)
  const status = payload.is_active
  if (typeof status !== 'boolean') invalidPayload('is_active', status)

  return {
    id: requireString(payload, 'id'),
    email: requireString(payload, 'email', { nullable: true }),
    display_name: requireString(payload, 'display_name', { nullable: true }),
    phone_number: requireString(payload, 'phone_number', { nullable: true }),
    phone_e164: requireString(payload, 'phone_e164', { nullable: true }),
    phone_verified: requireBoolean(payload, 'phone_verified'),
    is_active: status,
    is_verified: requireBoolean(payload, 'is_verified'),
    role: requireString(payload, 'role'),
    created_at: requireString(payload, 'created_at', { nullable: true }),
    last_activity_at: requireString(payload, 'last_activity_at', { nullable: true }),
    business_count: requireCount(payload, 'business_count'),
    operations_count: requireCount(payload, 'operations_count'),
  }
}

function normalizeBusinessRow(row, index) {
  if (!row || typeof row !== 'object') invalidPayload(`businesses[${index}]`, row)
  return {
    id: requireString(row, 'id'),
    name: requireString(row, 'name'),
    city: requireString(row, 'city', { nullable: true }),
    currency: requireString(row, 'currency'),
    created_at: requireString(row, 'created_at', { nullable: true }),
  }
}

function normalizeIdentityRow(row, index) {
  if (!row || typeof row !== 'object') invalidPayload(`whatsapp_identities[${index}]`, row)
  return {
    id: requireString(row, 'id'),
    wa_id_e164: requireString(row, 'wa_id_e164', { nullable: true }),
    display_phone_number: requireString(row, 'display_phone_number', { nullable: true }),
    verification_method: requireString(row, 'verification_method', { nullable: true }),
    verified_at: requireString(row, 'verified_at', { nullable: true }),
    business_id: requireString(row, 'business_id', { nullable: true }),
  }
}

export function normalizeMerchantDetail(payload) {
  const merchant = normalizeMerchant(payload)
  if (!Array.isArray(payload.businesses)) invalidPayload('businesses', payload.businesses)
  if (!Array.isArray(payload?.whatsapp_identities)) invalidPayload('whatsapp_identities', payload.whatsapp_identities)
  return {
    ...merchant,
    businesses: payload.businesses.map(normalizeBusinessRow),
    whatsapp_identities: payload.whatsapp_identities.map(normalizeIdentityRow),
  }
}

export function normalizeMerchantList(payload) {
  if (!Array.isArray(payload?.items)) invalidPayload('items', payload?.items)
  return {
    items: payload.items.map(normalizeMerchant),
    pagination: requirePagination(payload),
  }
}

export function normalizeAuditPage(payload, requiredFields = []) {
  if (!Array.isArray(payload?.items)) invalidPayload('items', payload?.items)
  return {
    items: payload.items.map((row, index) => {
      if (!row || typeof row !== 'object') invalidPayload(`items[${index}]`, row)
      const item = {
        id: requireString(row, 'id'),
        action: requireString(row, 'action'),
        status: requireString(row, 'status'),
        created_at: requireString(row, 'created_at', { nullable: true }),
      }
      for (const field of requiredFields) item[field] = requireString(row, field, { nullable: true })
      return item
    }),
    pagination: requirePagination(payload),
  }
}

export function merchantStatusLabel(status) {
  return MERCHANT_STATUS_LABELS[status] || 'Statut inconnu'
}

export function merchantStatusTone(status) {
  return MERCHANT_STATUS_TONES[status] || 'muted'
}

const MERCHANT_ROLE_LABELS = {
  merchant_owner: 'Propriétaire du commerce',
}

/**
 * Le backend stocke le rôle technique `merchant_owner` (enum `UserRole`).
 * L'affichage ne doit jamais exposer cette valeur brute ; tout rôle inconnu
 * reste affiché tel quel plutôt que masqué.
 */
export function merchantRoleLabel(role) {
  if (typeof role !== 'string') return '—'
  const value = role.trim()
  if (!value) return '—'
  return MERCHANT_ROLE_LABELS[value] || value
}

export function formatMerchantDate(iso) {
  if (!iso || typeof iso !== 'string') return '—'
  // Le backend peut renvoyer un horodatage ISO ou un datetime SQLite
  // (« 2026-11-28 05:17:41 »). On ne garde que la partie date.
  const datePart = iso.slice(0, 10)
  if (!/^\d{4}-\d{2}-\d{2}$/.test(datePart)) return '—'
  return formatDateShort(datePart)
}

const MERCHANT_QUERY_KEYS = Object.freeze([
  'search',
  'status',
  'date_from',
  'date_to',
  'page',
  'page_size',
])

export function buildMerchantQuery(params = {}) {
  const search = new URLSearchParams()
  for (const key of MERCHANT_QUERY_KEYS) {
    const value = params?.[key]
    if (value === undefined || value === null || value === '') continue
    search.set(key, String(value))
  }
  return search.toString()
}

export function isValidMerchantId(value) {
  return typeof value === 'string' && /^[A-Za-z0-9_-]+$/.test(value)
}

export function parseMerchantQuery(query = {}) {
  const page = Number.parseInt(String(query?.page ?? '1'), 10)
  const pageSize = Number.parseInt(String(query?.page_size ?? '25'), 10)
  const status = query?.status === 'active' || query?.status === 'suspended' ? query.status : ''
  const datePattern = /^\d{4}-\d{2}-\d{2}$/
  return {
    search: typeof query?.search === 'string' ? query.search : '',
    status,
    date_from: typeof query?.date_from === 'string' && datePattern.test(query.date_from) ? query.date_from : '',
    date_to: typeof query?.date_to === 'string' && datePattern.test(query.date_to) ? query.date_to : '',
    page: Number.isFinite(page) && page > 0 ? page : 1,
    page_size: Number.isFinite(pageSize) && pageSize > 0 ? Math.min(100, pageSize) : 25,
  }
}

export function merchantHref(params = {}) {
  const parsed = parseMerchantQuery(params)
  const search = new URLSearchParams()
  if (parsed.search) search.set('search', parsed.search)
  if (parsed.status) search.set('status', parsed.status)
  if (parsed.date_from) search.set('date_from', parsed.date_from)
  if (parsed.date_to) search.set('date_to', parsed.date_to)
  if (parsed.page !== 1) search.set('page', String(parsed.page))
  if (parsed.page_size !== 25) search.set('page_size', String(parsed.page_size))
  const query = search.toString()
  return `${ADMIN_MERCHANTS_PATH}${query ? `?${query}` : ''}`
}

export function merchantDetailHref(userId) {
  if (!isValidMerchantId(userId)) return ADMIN_MERCHANTS_PATH
  return `${ADMIN_MERCHANT_DETAIL_PREFIX}${encodeURIComponent(userId)}`
}

/** Lot C : fiche commerce Super Admin, meme validation d'identifiant. */
export function businessDetailHref(businessId) {
  if (!isValidMerchantId(businessId)) return ADMIN_BUSINESSES_PATH
  return `${ADMIN_BUSINESS_DETAIL_PREFIX}${encodeURIComponent(businessId)}`
}

export function statusActionErrorMessage(error) {
  if (!error) return 'L’action n’a pas pu être confirmée par le serveur. Réessayez.'
  if (error.name === 'AdminMerchantValidationError') return error.message
  if (error.isNetwork) return 'Impossible de joindre BizSense. Le statut n’a pas été modifié.'
  if (error.status === 400) return 'La demande est invalide. Vérifiez le motif saisi.'
  if (error.status === 401) return 'Votre session a expiré. Le statut n’a pas été modifié.'
  if (error.status === 403) return 'Vous n’avez pas la permission de modifier ce commerçant.'
  if (error.status === 404) return 'Ce commerçant n’est plus disponible. Le statut n’a pas été modifié.'
  if (error.status === 409) return 'Le statut a changé entre-temps. Actualisez la fiche avant de réessayer.'
  if (error.status === 422) return 'Le motif fourni est invalide. Le statut n’a pas été modifié.'
  if (error.status === 502) return 'La réponse du serveur est invalide. Le statut n’a pas été modifié.'
  return 'L’action n’a pas pu être confirmée par le serveur. Le statut n’a pas été modifié.'
}

export function merchantErrorMessage(error) {
  if (!error) return 'La fiche commerçant n’a pas pu être chargée. Réessayez dans un instant.'
  if (error.isNetwork) return 'Impossible de joindre BizSense. Vérifiez votre connexion puis réessayez.'
  if (error.status === 401) return 'Votre session a expiré. Reconnectez-vous.'
  if (error.status === 403) return 'Votre compte ne dispose pas des permissions nécessaires pour cette fiche.'
  if (error.status === 404) return 'Ce commerçant est introuvable ou n’est plus accessible.'
  if (error.status === 502) return 'La réponse du serveur est invalide. Réessayez dans un instant.'
  return 'La fiche commerçant n’a pas pu être chargée. Réessayez dans un instant.'
}

export function merchantsErrorMessage(error) {
  if (!error) return 'Les commerçants n’ont pas pu être chargés. Réessayez dans un instant.'
  if (error.isNetwork) return 'Impossible de joindre BizSense. Vérifiez votre connexion puis réessayez.'
  if (error.status === 401) return 'Votre session a expiré. Reconnectez-vous.'
  if (error.status === 403) return 'Votre compte ne dispose pas des permissions nécessaires pour consulter les commerçants.'
  if (error.status === 502) return 'La réponse du serveur est invalide. Réessayez dans un instant.'
  return 'Les commerçants n’ont pas pu être chargés. Réessayez dans un instant.'
}
