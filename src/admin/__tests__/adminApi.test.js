import test from 'node:test'
import assert from 'node:assert/strict'
import { createAdminApi } from '../api/adminApi.js'
import { AdminMerchantValidationError } from '../lib/adminMerchants.js'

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

test('la connexion admin suit le contrat backend et ne lit jamais le jeton marchand', async () => {
  const storage = memoryStorage({ 'bizsense.auth.token': 'merchant-token' })
  const calls = []
  let unauthorizedCount = 0

  const api = createAdminApi({
    storage,
    baseUrl: 'http://api.test',
    onUnauthorized: () => {
      unauthorizedCount += 1
    },
    fetchImpl: async (url, options) => {
      calls.push({ url, options })
      return jsonResponse({
        access_token: 'admin-token',
        token_type: 'admin_access',
        expires_in: 86400,
        role: 'admin',
      })
    },
  })

  const data = await api.login({ email: '  Admin@BizSense.AI ', password: ' secret ' })

  assert.equal(data.access_token, 'admin-token')
  assert.equal(calls.length, 1)
  assert.equal(calls[0].url, 'http://api.test/api/admin/auth/login')
  assert.equal(calls[0].options.method, 'POST')
  assert.equal(calls[0].options.headers.has('Authorization'), false)
  assert.deepEqual(JSON.parse(calls[0].options.body), {
    email: 'admin@bizsense.ai',
    password: ' secret ',
  })
  assert.equal(storage.getItem('bizsense.admin.token'), 'admin-token')
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
  assert.equal(unauthorizedCount, 0)
})

test('la connexion admin transmet le code MFA TOTP ou de récupération', async () => {
  const calls = []
  const api = createAdminApi({
    storage: memoryStorage(),
    baseUrl: 'http://api.test',
    fetchImpl: async (url, options) => {
      calls.push({ url, options })
      return jsonResponse({
        access_token: 'admin-token',
        token_type: 'admin_access',
        expires_in: 86400,
        role: 'super_admin',
      })
    },
  })

  await api.login({
    email: 'admin@bizsense.ai',
    password: 'secret',
    mfa_code: '123456',
  })

  assert.deepEqual(JSON.parse(calls[0].options.body), {
    email: 'admin@bizsense.ai',
    password: 'secret',
    mfa_code: '123456',
  })
})

test('un 401 de connexion reste un échec d’identifiants, sans purger le jeton marchand', async () => {
  const storage = memoryStorage({ 'bizsense.auth.token': 'merchant-token' })
  let unauthorizedCount = 0

  const api = createAdminApi({
    storage,
    baseUrl: 'http://api.test',
    onUnauthorized: () => {
      unauthorizedCount += 1
    },
    fetchImpl: async () => jsonResponse({ detail: 'Invalid email or password' }, 401),
  })

  await assert.rejects(api.login({ email: 'admin@bizsense.ai', password: 'faux' }), (error) => {
    assert.equal(error.status, 401)
    assert.equal(error.message, 'E-mail ou mot de passe incorrect.')
    return true
  })

  assert.equal(storage.getItem('bizsense.admin.token'), null)
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
  assert.equal(unauthorizedCount, 0)
})

test('la connexion traduit le rate limit sans exposer de détail interne', async () => {
  const storage = memoryStorage()
  const api = createAdminApi({
    storage,
    baseUrl: 'http://api.test',
    fetchImpl: async () =>
      jsonResponse({ detail: 'Too many administrative login attempts. Please retry later.' }, 429),
  })

  await assert.rejects(api.login({ email: 'admin@bizsense.ai', password: 'faux' }), (error) => {
    assert.equal(error.status, 429)
    assert.equal(error.message, 'Trop de tentatives de connexion. Réessayez dans quelques minutes.')
    return true
  })
  assert.equal(storage.getItem('bizsense.admin.token'), null)
})

test('le client admin ignore totalement le jeton marchand', async () => {
  const storage = memoryStorage({ 'bizsense.auth.token': 'merchant-token' })
  let authorization = 'absent'

  const api = createAdminApi({
    storage,
    baseUrl: 'http://api.test',
    fetchImpl: async (url, options) => {
      authorization = options.headers.has('Authorization')
        ? options.headers.get('Authorization')
        : 'absent'
      return jsonResponse({ detail: 'Not authenticated' }, 401)
    },
  })

  await assert.rejects(api.me(), (error) => error.status === 401)
  assert.equal(authorization, 'absent')
  assert.equal(storage.getItem('bizsense.admin.token'), null)
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
})

test('un 401 sur /me purge uniquement la session admin', async () => {
  const storage = memoryStorage({
    'bizsense.admin.token': 'admin-token',
    'bizsense.auth.token': 'merchant-token',
  })
  let unauthorizedCount = 0

  const api = createAdminApi({
    storage,
    baseUrl: 'http://api.test',
    onUnauthorized: () => {
      unauthorizedCount += 1
    },
    fetchImpl: async (url, options) => {
      assert.equal(options.headers.get('Authorization'), 'Bearer admin-token')
      return jsonResponse({ detail: 'Administrative session revoked' }, 401)
    },
  })

  await assert.rejects(api.me(), (error) => {
    assert.equal(error.status, 401)
    assert.equal(error.isUnauthorized, true)
    return true
  })

  assert.equal(unauthorizedCount, 1)
  assert.equal(storage.getItem('bizsense.admin.token'), null)
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
})

test('un 401 tardif sur un ancien jeton ne purge pas une session plus récente', async () => {
  const storage = memoryStorage({ 'bizsense.admin.token': 'admin-token-old' })
  let unauthorizedCount = 0
  let authorizationSent = null
  let resolveRequest = null

  const api = createAdminApi({
    storage,
    baseUrl: 'http://api.test',
    onUnauthorized: () => {
      unauthorizedCount += 1
    },
    fetchImpl: async (url, options) => {
      authorizationSent = options.headers.get('Authorization')
      return new Promise((resolve) => {
        resolveRequest = () => resolve(jsonResponse({ detail: 'Session expirée' }, 401))
      })
    },
  })

  const pending = api.me()
  assert.equal(typeof resolveRequest, 'function')

  // Une nouvelle connexion remplace le jeton pendant que l'ancienne requête est en vol.
  storage.setItem('bizsense.admin.token', 'admin-token-new')
  resolveRequest()

  await assert.rejects(pending, (error) => {
    assert.equal(error.status, 401)
    assert.equal(error.isUnauthorized, true)
    return true
  })

  assert.equal(authorizationSent, 'Bearer admin-token-old')
  assert.equal(storage.getItem('bizsense.admin.token'), 'admin-token-new')
  assert.equal(unauthorizedCount, 0)
})

test('un 403 ne déclenche pas la purge automatique du jeton admin', async () => {
  const storage = memoryStorage({ 'bizsense.admin.token': 'admin-token' })
  let unauthorizedCount = 0

  const api = createAdminApi({
    storage,
    baseUrl: 'http://api.test',
    onUnauthorized: () => {
      unauthorizedCount += 1
    },
    fetchImpl: async () =>
      jsonResponse({ detail: 'Merchant account cannot access administration' }, 403),
  })

  await assert.rejects(api.me(), (error) => {
    assert.equal(error.status, 403)
    assert.equal(error.isUnauthorized, false)
    return true
  })

  assert.equal(unauthorizedCount, 0)
  assert.equal(storage.getItem('bizsense.admin.token'), 'admin-token')
})

test('une erreur réseau conserve le jeton admin pour une nouvelle tentative', async () => {
  const storage = memoryStorage({ 'bizsense.admin.token': 'admin-token' })
  let unauthorizedCount = 0

  const api = createAdminApi({
    storage,
    baseUrl: 'http://api.test',
    onUnauthorized: () => {
      unauthorizedCount += 1
    },
    fetchImpl: async () => {
      throw new TypeError('réseau indisponible')
    },
  })

  await assert.rejects(api.me(), (error) => {
    assert.equal(error.isNetwork, true)
    assert.equal(error.status, 0)
    return true
  })

  assert.equal(unauthorizedCount, 0)
  assert.equal(storage.getItem('bizsense.admin.token'), 'admin-token')
})

test('une réponse de connexion hors contrat est rejetée sans stocker de jeton', async () => {
  const storage = memoryStorage({ 'bizsense.auth.token': 'merchant-token' })
  const api = createAdminApi({
    storage,
    baseUrl: 'http://api.test',
    fetchImpl: async () =>
      jsonResponse({
        access_token: 'merchant-like-token',
        token_type: 'access',
        expires_in: 3600,
        role: 'admin',
      }),
  })

  await assert.rejects(api.login({ email: 'admin@bizsense.ai', password: 'secret' }), (error) => {
    assert.equal(error.status, 502)
    return true
  })

  assert.equal(storage.getItem('bizsense.admin.token'), null)
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
})

test('la déconnexion appelle l’endpoint admin avec le jeton admin', async () => {
  const storage = memoryStorage({
    'bizsense.admin.token': 'admin-token',
    'bizsense.auth.token': 'merchant-token',
  })
  let captured

  const api = createAdminApi({
    storage,
    baseUrl: 'http://api.test',
    fetchImpl: async (url, options) => {
      captured = { url, options }
      return jsonResponse({ ok: true })
    },
  })

  const data = await api.logout()

  assert.deepEqual(data, { ok: true })
  assert.equal(captured.url, 'http://api.test/api/admin/auth/logout')
  assert.equal(captured.options.method, 'POST')
  assert.equal(captured.options.headers.get('Authorization'), 'Bearer admin-token')
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
})

test('get conserve le jeton admin, renvoie la réponse brute et repasse le signal', async () => {
  const storage = memoryStorage({ 'bizsense.admin.token': 'admin-token' })
  let signal

  const api = createAdminApi({
    storage,
    baseUrl: 'http://api.test',
    fetchImpl: async (url, options) => {
      signal = options.signal
      assert.equal(url, 'http://api.test/api/admin/dashboard')
      assert.equal(options.method, 'GET')
      assert.equal(options.headers.get('Authorization'), 'Bearer admin-token')
      return jsonResponse({ ok: 'dashboard' })
    },
  })

  const abort = new AbortController().signal
  const data = await api.get('/api/admin/dashboard', { signal: abort })

  assert.deepEqual(data, { ok: 'dashboard' })
  assert.equal(signal, abort)
  assert.equal(storage.getItem('bizsense.admin.token'), 'admin-token')
})

test('dashboard appelle le bon endpoint pour /api/admin/dashboard', async () => {
  const api = createAdminApi({
    storage: memoryStorage({ 'bizsense.admin.token': 'admin-token' }),
    baseUrl: 'http://api.test',
    fetchImpl: async (url) => {
      assert.equal(url, 'http://api.test/api/admin/dashboard')
      return jsonResponse({ totals: {}, series: {} })
    },
  })

  const data = await api.dashboard()
  assert.deepEqual(data, { totals: {}, series: {} })
})

test('integrations et whatsappStatus ciblent leurs endpoints vérifiés par le backend', async () => {
  const paths = []
  const api = createAdminApi({
    storage: memoryStorage({ 'bizsense.admin.token': 'admin-token' }),
    baseUrl: 'http://api.test',
    fetchImpl: async (url) => {
      paths.push(url)
      return jsonResponse({ services: [] })
    },
  })

  await api.integrations()
  await api.whatsappStatus()

  assert.deepEqual(paths, [
    'http://api.test/api/admin/integrations',
    'http://api.test/api/admin/whatsapp/status',
  ])
})

test('auditLogs construit la query page/page_size existante', async () => {
  const urls = []
  const api = createAdminApi({
    storage: memoryStorage({ 'bizsense.admin.token': 'admin-token' }),
    baseUrl: 'http://api.test',
    fetchImpl: async (url) => {
      urls.push(url)
      return jsonResponse({ items: [], pagination: { total: 0 } })
    },
  })

  await api.auditLogs({ page: 2, pageSize: 6 })

  assert.match(urls[0], /^http:\/\/api\.test\/api\/admin\/audit-logs\?/)
  assert.match(urls[0], /page=2/)
  assert.match(urls[0], /page_size=6/)
})

test('transactions et conversations ciblent les endpoints backend existants', async () => {
  const urls = []
  const api = createAdminApi({
    storage: memoryStorage({ 'bizsense.admin.token': 'admin-token' }),
    baseUrl: 'http://api.test',
    fetchImpl: async (url) => {
      urls.push(url)
      return jsonResponse({ items: [], pagination: {} })
    },
  })

  await api.transactions({ type: 'cash_sale', channel: 'web', page: 2, page_size: 25 })
  await api.whatsappConversations({ page: 1, page_size: 25 })
  await api.whatsappConversation('conv_1', 'Supervision')

  assert.match(urls[0], /\/api\/admin\/transactions\?/)
  assert.match(urls[0], /type=cash_sale/)
  assert.match(urls[0], /channel=web/)
  assert.match(urls[1], /\/api\/admin\/whatsapp\/conversations\?page=1&page_size=25/)
  assert.match(urls[2], /\/api\/admin\/whatsapp\/conversations\/conv_1\?reason=/)
})

test('auditLogs accepte les filtres pris en charge par le backend', async () => {
  const urls = []
  const api = createAdminApi({
    storage: memoryStorage({ 'bizsense.admin.token': 'admin-token' }),
    baseUrl: 'http://api.test',
    fetchImpl: async (url) => {
      urls.push(url)
      return jsonResponse({ items: [], pagination: {} })
    },
  })

  await api.auditLogs({ page: 1, pageSize: 25, action: 'admin.login', status: 'failure' })

  assert.match(urls[0], /action=admin\.login/)
  assert.match(urls[0], /status=failure/)
  assert.match(urls[0], /page_size=25/)
})

test('rôles et paramètres ciblent les endpoints backend existants', async () => {
  const urls = []
  const api = createAdminApi({
    storage: memoryStorage({ 'bizsense.admin.token': 'admin-token' }),
    baseUrl: 'http://api.test',
    fetchImpl: async (url) => {
      urls.push(url)
      return jsonResponse({})
    },
  })

  await api.roles()
  await api.adminAccounts()
  await api.permissionOverrides()
  await api.platformSettings()

  assert.deepEqual(urls, [
    'http://api.test/api/admin/roles',
    'http://api.test/api/admin/roles/admins',
    'http://api.test/api/admin/roles/permissions',
    'http://api.test/api/admin/settings',
  ])
})

test('un 401 sur dashboard active le nettoyage de session sans effet autre', async () => {
  const storage = memoryStorage({
    'bizsense.admin.token': 'admin-token',
    'bizsense.auth.token': 'merchant-token',
  })
  let unauthorizedCount = 0

  const api = createAdminApi({
    storage,
    baseUrl: 'http://api.test',
    onUnauthorized: () => {
      unauthorizedCount += 1
    },
    fetchImpl: async () => jsonResponse({ detail: 'Administrative session revoked' }, 401),
  })

  await assert.rejects(api.dashboard(), (error) => {
    assert.equal(error.status, 401)
    assert.equal(error.isUnauthorized, true)
    return true
  })

  assert.equal(unauthorizedCount, 1)
  assert.equal(storage.getItem('bizsense.admin.token'), null)
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
})

test('merchants construit les filtres réels et envoie le jeton admin', async () => {
  const calls = []
  const api = createAdminApi({
    storage: memoryStorage({ 'bizsense.admin.token': 'admin-token' }),
    baseUrl: 'http://api.test',
    fetchImpl: async (url, options) => {
      calls.push({ url, options })
      return jsonResponse({ items: [], pagination: {} })
    },
  })

  await api.merchants({ search: 'Boutique', status: 'suspended', page: 2, page_size: 50, secret: 'x' })

  assert.equal(
    calls[0].url,
    'http://api.test/api/admin/merchants?search=Boutique&status=suspended&page=2&page_size=50',
  )
  assert.equal(calls[0].options.headers.get('Authorization'), 'Bearer admin-token')
  assert.equal(calls[0].options.method, 'GET')
})

test('merchant cible la fiche et refuse un identifiant non sûr', async () => {
  const urls = []
  const api = createAdminApi({
    storage: memoryStorage({ 'bizsense.admin.token': 'admin-token' }),
    baseUrl: 'http://api.test',
    fetchImpl: async (url) => {
      urls.push(url)
      return jsonResponse({ id: 'usr_1' })
    },
  })

  await api.merchant('usr_1')
  assert.equal(urls[0], 'http://api.test/api/admin/merchants/usr_1')
  assert.throws(() => api.merchant('../admin'), AdminMerchantValidationError)
})

test('setMerchantStatus envoie PATCH avec un motif nettoyé et validé', async () => {
  let captured = null
  const api = createAdminApi({
    storage: memoryStorage({ 'bizsense.admin.token': 'admin-token' }),
    baseUrl: 'http://api.test',
    fetchImpl: async (url, options) => {
      captured = { url, options }
      return jsonResponse({ id: 'usr_1', is_active: false })
    },
  })

  await api.setMerchantStatus('usr_1', {
    status: 'suspended',
    reason: '  Suspension pour fraude avérée  ',
  })

  assert.equal(captured.url, 'http://api.test/api/admin/merchants/usr_1/status')
  assert.equal(captured.options.method, 'PATCH')
  assert.equal(captured.options.headers.get('Authorization'), 'Bearer admin-token')
  assert.deepEqual(JSON.parse(captured.options.body), {
    status: 'suspended',
    reason: 'Suspension pour fraude avérée',
  })

  assert.throws(
    () => api.setMerchantStatus('usr_1', { status: 'active', reason: 'trop court' }),
    AdminMerchantValidationError,
  )
  assert.throws(
    () => api.setMerchantStatus('usr_1', { status: 'deleted', reason: 'Motif suffisamment long' }),
    AdminMerchantValidationError,
  )
})

test('Lot C : revokeMerchantSessions cible l’endpoint Super Admin avec motif strict', async () => {
  let captured
  const api = createAdminApi({
    storage: memoryStorage({ 'bizsense.admin.token': 'admin-token' }),
    baseUrl: 'http://api.test',
    fetchImpl: async (url, options) => {
      captured = { url, options }
      return jsonResponse({ user_id: 'usr_1', revoked: true, auth_token_version: 3 })
    },
  })

  const result = await api.revokeMerchantSessions('usr_1', 'Révocation pour incident de sécurité avéré')
  assert.equal(result.revoked, true)
  assert.equal(captured.url, 'http://api.test/api/admin/superadmin/merchants/usr_1/revoke-sessions')
  assert.deepEqual(JSON.parse(captured.options.body), {
    reason: 'Révocation pour incident de sécurité avéré',
  })
  assert.throws(
    () => api.revokeMerchantSessions('usr_1', 'trop court'),
    AdminMerchantValidationError,
  )
  assert.throws(
    () => api.revokeMerchantSessions('id invalide!', 'Révocation pour incident de sécurité avéré'),
    AdminMerchantValidationError,
  )
})

test('Lot D : clôture/renouvellement d’abonnement ciblent les endpoints du cycle de vie avec motif strict', async () => {
  const calls = []
  const api = createAdminApi({
    storage: memoryStorage({ 'bizsense.admin.token': 'admin-token' }),
    baseUrl: 'http://api.test',
    fetchImpl: async (url, options) => {
      calls.push({ url, options })
      return jsonResponse({ id: 'sub_1', status: 'expired' })
    },
  })

  await api.closeSuperadminSubscription('sub_1', { reason: 'Période terminée constatée Lot D' })
  assert.equal(calls[0].url, 'http://api.test/api/admin/superadmin/subscriptions/sub_1/close')
  assert.deepEqual(JSON.parse(calls[0].options.body), {
    reason: 'Période terminée constatée Lot D',
    target_status: 'expired',
  })

  await api.renewSuperadminSubscription('sub_1', 'Renouvellement manuel Lot D')
  assert.equal(calls[1].url, 'http://api.test/api/admin/superadmin/subscriptions/sub_1/renew')
  assert.deepEqual(JSON.parse(calls[1].options.body), { reason: 'Renouvellement manuel Lot D' })

  assert.throws(
    () => api.closeSuperadminSubscription('sub_1', { reason: 'trop court' }),
    AdminMerchantValidationError,
  )
  assert.throws(
    () => api.renewSuperadminSubscription('sub_1', 'trop court'),
    AdminMerchantValidationError,
  )
})

test('security-events et admin-actions ciblent les endpoints vérifiés', async () => {
  const urls = []
  const api = createAdminApi({
    storage: memoryStorage({ 'bizsense.admin.token': 'admin-token' }),
    baseUrl: 'http://api.test',
    fetchImpl: async (url) => {
      urls.push(url)
      return jsonResponse({ items: [], pagination: {} })
    },
  })

  await api.merchantSecurityEvents('usr_1', { page: 2, page_size: 10 })
  await api.merchantAdminActions('usr_1', { page: 1, page_size: 8 })

  assert.equal(urls[0], 'http://api.test/api/admin/merchants/usr_1/security-events?page=2&page_size=10')
  assert.equal(urls[1], 'http://api.test/api/admin/merchants/usr_1/admin-actions?page=1&page_size=8')
})

test('un 401 sur merchants purge uniquement la session admin', async () => {
  const storage = memoryStorage({
    'bizsense.admin.token': 'admin-token',
    'bizsense.auth.token': 'merchant-token',
  })
  let unauthorizedCount = 0
  const api = createAdminApi({
    storage,
    baseUrl: 'http://api.test',
    onUnauthorized: () => {
      unauthorizedCount += 1
    },
    fetchImpl: async () => jsonResponse({ detail: 'Administrative session revoked' }, 401),
  })

  await assert.rejects(api.merchants(), (error) => error.status === 401)
  assert.equal(unauthorizedCount, 1)
  assert.equal(storage.getItem('bizsense.admin.token'), null)
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
})
