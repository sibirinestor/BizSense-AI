import { ApiError } from '../../lib/apiClient.js'
import { formatDateShort } from '../../lib/format.js'

export const TRANSACTION_TYPE_LABELS = Object.freeze({
  cash_sale: 'Espèces – Vente',
  mobile_money_sale: 'Mobile Money – Vente',
  credit_sale: 'Crédit – Vente',
  expense: 'Dépense',
  stock_purchase: 'Achat en stock',
  supplier_payment: 'Paiement fournisseur',
  customer_repayment: 'Remboursement client',
  personal_withdrawal: 'Retrait personnel',
  internal_transfer: 'Transfert interne',
  cash_balance_declaration: 'Déclaration solde – Espèces',
  mobile_money_balance_declaration: 'Déclaration solde – Mobile Money',
})

const STATUS_TONES = Object.freeze({
  active: 'ok',
  suspended: 'warn',
  available: 'ok',
  configured_unverified: 'warn',
  unavailable: 'danger',
  not_configured: 'muted',
  success: 'ok',
  failure: 'danger',
  error: 'danger',
  processing: 'warn',
  idle: 'muted',
})

function fail(path, value) {
  throw new ApiError('La réponse du serveur est invalide. Réessayez dans un instant.', {
    status: 502,
    data: { path, value },
  })
}

function requireNonNegativeInteger(source, key) {
  const value = source?.[key]
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) fail(key, value)
  return value
}

function requireTimestampedSeries(source, key) {
  const raw = source?.[key]
  if (!Array.isArray(raw)) fail(key, raw)
  return raw.map((row, index) => {
    if (!row || typeof row !== 'object') fail(`${key}[${index}]`, row)
    const { date, count } = row
    if (typeof date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(date)) fail(`${key}[${index}].date`, date)
    const parsed = new Date(`${date}T00:00:00`)
    if (isNaN(parsed.getTime())) fail(`${key}[${index}].date`, date)
    if (typeof count !== 'number' || !Number.isFinite(count) || count < 0) fail(key, count)
    return { date, count }
  })
}

function requireNamedSeries(source, key, fields = ['name']) {
  const candidates = Array.isArray(fields) ? fields : [fields]
  const raw = source?.[key]
  if (!Array.isArray(raw)) fail(key, raw)
  return raw.map((row, index) => {
    if (!row || typeof row !== 'object') fail(`${key}[${index}]`, row)
    let name = null
    for (const field of candidates) {
      if (typeof row[field] === 'string' && row[field]) {
        name = row[field]
        break
      }
    }
    if (!name) fail(`${key}[${index}].${candidates[0]}`, row[candidates[0]])
    if (row.value !== undefined) return { name, value: requireNonNegativeInteger(row, 'value') }
    return { name, value: requireNonNegativeInteger(row, 'count') }
  })
}

/**
 * Validation sécurisée du JSON renvoyé par GET /api/admin/dashboard.
 * Toute valeur inattendue ou manquante est rejetée : pas de zéros magiques.
 */
export function normalizeDashboardPayload(payload) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) fail('payload', payload)
  if (!payload.totals || typeof payload.totals !== 'object') fail('totals', payload.totals)
  if (!payload.series || typeof payload.series !== 'object') fail('series', payload.series)

  const totals = {
    merchants: requireNonNegativeInteger(payload.totals, 'merchants'),
    active_accounts: requireNonNegativeInteger(payload.totals, 'active_accounts'),
    suspended_accounts: requireNonNegativeInteger(payload.totals, 'suspended_accounts'),
    businesses: requireNonNegativeInteger(payload.totals, 'businesses'),
    new_today: requireNonNegativeInteger(payload.totals, 'new_today'),
    new_this_week: requireNonNegativeInteger(payload.totals, 'new_this_week'),
    transactions: requireNonNegativeInteger(payload.totals, 'transactions'),
    conversations: requireNonNegativeInteger(payload.totals, 'conversations'),
    closes: requireNonNegativeInteger(payload.totals, 'closes'),
    incomplete_closes: requireNonNegativeInteger(payload.totals, 'incomplete_closes'),
    recent_errors: requireNonNegativeInteger(payload.totals, 'recent_errors'),
  }

  return {
    totals,
    series: {
      registrations_7d: requireTimestampedSeries(payload.series, 'registrations_7d'),
      activity_7d: requireTimestampedSeries(payload.series, 'activity_7d'),
      users_by_status: requireNamedSeries(payload.series, 'users_by_status', ['status', 'name']),
      transactions_by_type: requireNamedSeries(
        payload.series,
        'transactions_by_type',
        'type',
      ).map((row) => ({
        name: row.name,
        value: row.value,
        label: TRANSACTION_TYPE_LABELS[row.name] || row.name,
      })),
      channels: requireNamedSeries(payload.series, 'channels', 'channel'),
    },
  }
}

export function dashboardErrorMessage(error) {
  if (!error) return 'Le serveur n’a pas pu fournir les données. Réessayez dans un instant.'
  if (error.isNetwork) return 'Impossible de charger les données. Vérifiez votre connexion puis réessayez.'
  if (error.status === 401) return 'Votre session a expiré. Reconnectez-vous.'
  if (error.status === 403) return 'Votre compte ne dispose pas des permissions nécessaires pour afficher ce tableau de bord.'
  if (error.status === 502) return 'La réponse du serveur est invalide. Réessayez dans un instant.'
  if (error.status === 429) return 'Trop de demandes. Réessayez dans quelques secondes.'
  return 'Le serveur n’a pas pu fournir les données. Réessayez dans un instant.'
}

export function adminStatusTone(status) {
  const key = String(status || '')
  return STATUS_TONES[key] || 'muted'
}

export function adminStatusLabel(status) {
  const labels = {
    available: 'Disponible',
    configured_unverified: 'Configuré, non vérifié',
    unavailable: 'Indisponible',
    not_configured: 'Non configuré',
    ok: 'OK',
    warning: 'Alerte',
    error: 'Échec',
    processing: 'En traitement',
  }
  return labels[String(status)] || String(status || 'Inconnu')
}

const EVENT_STATUS_LABELS = Object.freeze({
  success: 'Succès',
  denied: 'Refusé',
  blocked: 'Bloqué',
  error: 'Erreur',
  warning: 'Alerte',
  failed: 'Échec',
  failure: 'Échec',
})

export function adminEventStatusLabel(status) {
  return EVENT_STATUS_LABELS[String(status)] || adminStatusLabel(status)
}

export function formatAdminDateTime(iso) {
  if (!iso) return '—'
  const parsed = new Date(iso)
  if (Number.isNaN(parsed.getTime())) return '—'
  return parsed.toLocaleString('fr-FR', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function formatAdminDate(isoDate) {
  if (!isoDate) return '—'
  return formatDateShort(String(isoDate))
}
