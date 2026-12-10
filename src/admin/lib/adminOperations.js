import { ApiError } from '../../lib/apiClient.js'
import { formatNumber } from '../../lib/format.js'
import { TRANSACTION_TYPE_LABELS } from './adminDashboard.js'

const TRANSACTION_STATUS_LABELS = Object.freeze({
  confirmed: 'Confirmée',
  pending_confirmation: 'En attente',
  cancelled: 'Annulée',
  corrected: 'Corrigée',
})

const CHANNEL_LABELS = Object.freeze({
  whatsapp: 'WhatsApp',
  web: 'Web',
})

function fail(path, value) {
  throw new ApiError('La réponse du serveur est invalide. Réessayez dans un instant.', {
    status: 502,
    data: { path, value },
  })
}

function requiredString(source, key, { nullable = false } = {}) {
  const value = source?.[key]
  if (value === null && nullable) return null
  if (typeof value !== 'string') fail(key, value)
  return value
}

function requiredNumber(source, key) {
  const value = source?.[key]
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) fail(key, value)
  return value
}

function requiredBoolean(source, key) {
  const value = source?.[key]
  if (typeof value !== 'boolean') fail(key, value)
  return value
}

function requiredStringList(source, key) {
  const value = source?.[key]
  if (!Array.isArray(value) || value.some((item) => typeof item !== 'string')) fail(key, value)
  return value
}

function requiredPagination(payload) {
  const pagination = payload?.pagination
  for (const key of ['page', 'page_size', 'total', 'pages']) requiredNumber(pagination, key)
  return {
    page: pagination.page,
    page_size: pagination.page_size,
    total: pagination.total,
    pages: pagination.pages,
  }
}

export function normalizeTransaction(row, index = 0) {
  if (!row || typeof row !== 'object' || Array.isArray(row)) fail(`items[${index}]`, row)
  return {
    id: requiredString(row, 'id'),
    occurred_at: requiredString(row, 'occurred_at', { nullable: true }),
    type: requiredString(row, 'type'),
    amount: requiredNumber(row, 'amount'),
    currency: requiredString(row, 'currency'),
    payment_method: requiredString(row, 'payment_method', { nullable: true }),
    category: requiredString(row, 'category', { nullable: true }),
    description: requiredString(row, 'description', { nullable: true }),
    status: requiredString(row, 'status'),
    account_id: requiredString(row, 'account_id', { nullable: true }),
    business_id: requiredString(row, 'business_id'),
    business_name: requiredString(row, 'business_name', { nullable: true }),
    channel: requiredString(row, 'channel'),
    reference: requiredString(row, 'reference', { nullable: true }),
    reversal_of_id: requiredString(row, 'reversal_of_id', { nullable: true }),
    customer_id: requiredString(row, 'customer_id', { nullable: true }),
    related_receivable_id: requiredString(row, 'related_receivable_id', { nullable: true }),
    sale_id: requiredString(row, 'sale_id', { nullable: true }),
    idempotency_key: requiredString(row, 'idempotency_key', { nullable: true }),
  }
}

export function normalizeTransactionList(payload) {
  if (!Array.isArray(payload?.items)) fail('items', payload?.items)
  return {
    items: payload.items.map(normalizeTransaction),
    pagination: requiredPagination(payload),
  }
}

export function normalizeWhatsappStatus(payload) {
  if (!payload || typeof payload !== 'object') fail('whatsapp', payload)
  const webhook = payload.webhook
  if (!webhook || typeof webhook !== 'object' || Array.isArray(webhook)) fail('webhook', webhook)
  const counts = payload.counts
  if (!counts || typeof counts !== 'object' || Array.isArray(counts)) fail('counts', counts)
  return {
    provider: requiredString(payload, 'provider'),
    cloud_configured: typeof payload.cloud_configured === 'boolean' ? payload.cloud_configured : fail('cloud_configured', payload.cloud_configured),
    display_phone_number: requiredString(payload, 'display_phone_number', { nullable: true }),
    phone_number_id_masked: requiredString(payload, 'phone_number_id_masked', { nullable: true }),
    webhook: {
      last_received_at: requiredString(webhook, 'last_received_at', { nullable: true }),
      last_status: requiredString(webhook, 'last_status', { nullable: true }),
      recent_errors: requiredNumber(webhook, 'recent_errors'),
    },
    last_inbound_at: requiredString(payload, 'last_inbound_at', { nullable: true }),
    last_outbound_success_at: requiredString(payload, 'last_outbound_success_at', { nullable: true }),
    counts: {
      conversations: requiredNumber(counts, 'conversations'),
      messages: requiredNumber(counts, 'messages'),
      processed_messages: requiredNumber(counts, 'processed_messages'),
      failed_messages: requiredNumber(counts, 'failed_messages'),
    },
    note: requiredString(payload, 'note', { nullable: true }),
  }
}

export function normalizeConversation(row, index = 0) {
  if (!row || typeof row !== 'object' || Array.isArray(row)) fail(`items[${index}]`, row)
  return {
    id: requiredString(row, 'id'),
    business_id: requiredString(row, 'business_id'),
    channel: requiredString(row, 'channel'),
    participant: requiredString(row, 'participant', { nullable: true }),
    state: requiredString(row, 'state'),
    last_message_at: requiredString(row, 'last_message_at', { nullable: true }),
    created_at: requiredString(row, 'created_at', { nullable: true }),
  }
}

export function normalizeConversationList(payload) {
  if (!Array.isArray(payload?.items)) fail('items', payload?.items)
  return {
    items: payload.items.map(normalizeConversation),
    pagination: requiredPagination(payload),
  }
}

export function formatTransactionAmount(transaction) {
  return `${formatNumber(transaction.amount)} ${transaction.currency || ''}`.trim()
}

export function transactionTypeLabel(type) {
  return TRANSACTION_TYPE_LABELS[type] || String(type || 'Inconnu')
}

export function transactionStatusLabel(status) {
  return TRANSACTION_STATUS_LABELS[status] || String(status || 'Inconnu')
}

export function transactionStatusTone(status) {
  if (status === 'confirmed') return 'ok'
  if (status === 'pending_confirmation') return 'warn'
  if (status === 'cancelled') return 'muted'
  return 'danger'
}

export function channelLabel(channel) {
  return CHANNEL_LABELS[channel] || String(channel || 'Inconnu')
}

export function normalizeRoles(payload) {
  if (!payload || typeof payload !== 'object') fail('roles', payload)
  if (!Array.isArray(payload.roles)) fail('roles', payload.roles)
  return {
    roles: payload.roles.map((row, index) => {
      if (!row || typeof row !== 'object') fail(`roles[${index}]`, row)
      return {
        role: requiredString(row, 'role'),
        permissions: requiredStringList(row, 'permissions'),
      }
    }),
    delegable: requiredStringList(payload, 'delegable_admin_permissions'),
    nonDelegable: requiredStringList(payload, 'non_delegable_admin_permissions'),
  }
}

export function normalizeAdminAccounts(payload) {
  if (!Array.isArray(payload?.items)) fail('items', payload?.items)
  return {
    items: payload.items.map((row, index) => {
      if (!row || typeof row !== 'object') fail(`items[${index}]`, row)
      return {
        id: requiredString(row, 'id'),
        email: requiredString(row, 'email', { nullable: true }),
        display_name: requiredString(row, 'display_name', { nullable: true }),
        role: requiredString(row, 'role'),
        is_active: requiredBoolean(row, 'is_active'),
        is_verified: requiredBoolean(row, 'is_verified'),
        admin_token_version: requiredNumber(row, 'admin_token_version'),
      }
    }),
  }
}

export function normalizePermissionOverrides(payload) {
  if (!Array.isArray(payload?.items)) fail('items', payload?.items)
  return {
    items: payload.items.map((row, index) => {
      if (!row || typeof row !== 'object') fail(`items[${index}]`, row)
      return {
        role: requiredString(row, 'role'),
        permission: requiredString(row, 'permission'),
        enabled: requiredBoolean(row, 'enabled'),
        updated_at: requiredString(row, 'updated_at', { nullable: true }),
      }
    }),
  }
}

export function normalizePlatformSettings(payload) {
  if (!payload || typeof payload !== 'object' || !payload.settings || typeof payload.settings !== 'object') {
    fail('settings', payload?.settings)
  }
  return {
    settings: payload.settings,
    allowedKeys: requiredStringList(payload, 'allowed_keys'),
    // Lot H (§12) : le backend déclare les clés en lecture seule
    // (p. ex. `terms.version`) ; l'UI ne doit pas proposer leur édition.
    readOnlyKeys: Array.isArray(payload.read_only_keys) ? payload.read_only_keys : [],
    note: requiredString(payload, 'note', { nullable: true }),
  }
}

export function operationsErrorMessage(error, fallback) {
  if (!error) return fallback
  if (error.isNetwork) return 'Impossible de joindre BizSense. Vérifiez votre connexion puis réessayez.'
  if (error.status === 401) return 'Votre session a expiré. Reconnectez-vous.'
  if (error.status === 403) return 'Votre compte ne dispose pas des permissions nécessaires.'
  if (error.status === 502) return 'La réponse du serveur est invalide. Réessayez dans un instant.'
  return fallback
}
