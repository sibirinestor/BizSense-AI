import test from 'node:test'
import assert from 'node:assert/strict'
import {
  TRANSACTION_TYPE_LABELS,
  adminStatusLabel,
  adminStatusTone,
  dashboardErrorMessage,
  formatAdminDateTime,
  normalizeDashboardPayload,
} from '../lib/adminDashboard.js'
import { ApiError } from '../../lib/apiClient.js'
import { createAdminApi } from '../api/adminApi.js'

const VALID_PAYLOAD = Object.freeze({
  totals: {
    merchants: 12,
    active_accounts: 10,
    suspended_accounts: 2,
    businesses: 9,
    new_today: 1,
    new_this_week: 3,
    transactions: 40,
    conversations: 5,
    closes: 8,
    incomplete_closes: 2,
    recent_errors: 1,
  },
  series: {
    registrations_7d: [
      { date: '2026-11-21', count: 2 },
      { date: '2026-11-22', count: 3 },
    ],
    activity_7d: [
      { date: '2026-11-21', count: 10 },
      { date: '2026-11-22', count: 7 },
    ],
    users_by_status: [
      { name: 'active', value: 10 },
      { name: 'suspended', value: 2 },
    ],
    transactions_by_type: [
      { type: 'cash_sale', count: 30 },
      { type: 'expense', count: 10 },
    ],
    channels: [
      { channel: 'whatsapp', count: 24 },
      { channel: 'web', count: 16 },
    ],
  },
})

function memoryStorage(initial = {}) {
  const map = new Map(Object.entries(initial))
  return {
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, String(value)),
    removeItem: (key) => map.delete(key),
  }
}

function jsonResponse(data, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => (data === null ? '' : JSON.stringify(data)),
  }
}

function expectInvalid(payload, _path) {
  const message = 'La réponse du serveur est invalide. Réessayez dans un instant.'
  assert.throws(() => normalizeDashboardPayload(payload), (error) => {
    assert.equal(error instanceof ApiError, true)
    assert.equal(error.status, 502)
    assert.equal(error.message, message)
    assert.equal(error.data.path, _path)
    return true
  })
}

test('un payload de dashboard valide est normalisé et non enrichi de données inventées', () => {
  const normalized = normalizeDashboardPayload(VALID_PAYLOAD)

  assert.equal(normalized.totals.merchants, 12)
  assert.equal(normalized.series.registrations_7d[0].date, '2026-11-21')
  assert.equal(normalized.series.users_by_status[0].name, 'active')
  assert.equal(normalized.series.transactions_by_type[0].label, TRANSACTION_TYPE_LABELS.cash_sale)
  assert.equal(normalized.series.channels[0].name, 'whatsapp')
})

test('un total manquant ou non numérique rejoint 502 sans donnée inventée', () => {
  expectInvalid(undefined, 'payload')
  expectInvalid({ ...VALID_PAYLOAD, totals: undefined }, 'totals')
  expectInvalid({ ...VALID_PAYLOAD, totals: { ...VALID_PAYLOAD.totals, merchants: '12' } }, 'merchants')
  expectInvalid({ ...VALID_PAYLOAD, totals: { ...VALID_PAYLOAD.totals, recent_errors: -1 } }, 'recent_errors')
  expectInvalid({ ...VALID_PAYLOAD, series: { ...VALID_PAYLOAD.series, registrations_7d: undefined } }, 'registrations_7d')
  expectInvalid({ ...VALID_PAYLOAD, series: { ...VALID_PAYLOAD.series, activity_7d: [{ date: '2026-11-21', count: 'x' }] } }, 'activity_7d')
})

test('une réponse /api/admin/dashboard hors contrat est rejetée avant affichage', async () => {
  const api = createAdminApi({
    storage: memoryStorage({ 'bizsense.admin.token': 'admin-token' }),
    baseUrl: 'http://api.test',
    fetchImpl: async () => jsonResponse({ hello: 'world' }, 200),
  })

  await assert.rejects(
    api.dashboard().then(normalizeDashboardPayload),
    (error) => error.status === 502 && error.message.includes('invalide'),
  )
})

test('les libellés des statuts sont exacts', () => {
  assert.equal(adminStatusLabel('available'), 'Disponible')
  assert.equal(adminStatusLabel('configured_unverified'), 'Configuré, non vérifié')
  assert.equal(adminStatusLabel('unavailable'), 'Indisponible')
  assert.equal(adminStatusLabel('not_configured'), 'Non configuré')
  assert.equal(adminStatusTone('available'), 'ok')
  assert.equal(adminStatusTone('unavailable'), 'danger')
})

test('les libellés de transactions commencent par les libellés vus dans le backend', () => {
  assert.equal(TRANSACTION_TYPE_LABELS.cash_sale, 'Espèces · Vente')
  assert.equal(TRANSACTION_TYPE_LABELS.expense, 'Dépense')
  assert.equal(TRANSACTION_TYPE_LABELS.stock_purchase, 'Achat en stock')
  assert.equal(TRANSACTION_TYPE_LABELS.internal_transfer, 'Transfert interne')
})

test('dashboardErrorMessage ne communique que des messages traduits', () => {
  assert.match(dashboardErrorMessage(null), /Le serveur n’a pas pu fournir/)
  assert.match(dashboardErrorMessage(new ApiError('x', { status: 401 })), /Votre session a expiré/)
  assert.match(dashboardErrorMessage(new ApiError('x', { status: 403 })), /permissions/)
  assert.match(dashboardErrorMessage(new ApiError('x', { status: 502 })), /invalide/)
  assert.match(dashboardErrorMessage(new ApiError('x', { isNetwork: true })), /Impossible de charger/)
})

test('formatAdminDateTime renvoie une date fréville sans ajuster par lui-même', () => {
  const formatted = formatAdminDateTime('2026-11-21T15:30:00')
  assert.match(formatted, /21\s+nov\./)
  assert.match(formatted, /15:30/)
  assert.equal(formatAdminDateTime(''), '·')
  assert.equal(formatAdminDateTime('not-a-date'), '·')
})
