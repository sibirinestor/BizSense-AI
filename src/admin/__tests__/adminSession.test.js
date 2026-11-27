import test from 'node:test'
import assert from 'node:assert/strict'
import { createAdminApi } from '../api/adminApi.js'
import {
  createAdminSessionController,
  normalizeAdminSession,
} from '../auth/adminSession.js'

const ME = {
  id: 'usr_admin_1',
  email: 'admin@bizsense.ai',
  display_name: 'Awa Diallo',
  role: 'admin',
  is_active: true,
  permissions: ['admin:user:read', 'admin:dashboard:read', 'admin:user:read'],
}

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

function createHarness(handler, initialStorage = {}) {
  const storage = memoryStorage(initialStorage)
  const calls = []
  const api = createAdminApi({
    storage,
    baseUrl: 'http://api.test',
    fetchImpl: async (url, options) => {
      calls.push({ url, options })
      return handler(url, options)
    },
  })
  const controller = createAdminSessionController({ api })
  return { storage, calls, api, controller }
}

test('sans jeton, l’initialisation est anonyme et n’appelle pas le serveur', async () => {
  const { controller, calls } = createHarness(() => {
    throw new Error('aucun appel réseau attendu')
  })

  await controller.start()

  assert.equal(controller.getState().status, 'anonymous')
  assert.equal(controller.getState().admin, null)
  assert.equal(calls.length, 0)
})

test('l’initialisation avec jeton expose un chargement avant la réponse /me', async () => {
  let resolveMe
  const pending = new Promise((resolve) => {
    resolveMe = resolve
  })
  const { controller } = createHarness(() => pending, {
    'bizsense.admin.token': 'admin-token',
  })

  const started = controller.start()

  assert.equal(controller.getState().status, 'loading')
  assert.equal(controller.getState().admin, null)
  assert.deepEqual(controller.getState().permissions, [])

  resolveMe(jsonResponse(ME))
  await started

  assert.equal(controller.getState().status, 'authenticated')
  assert.equal(controller.getState().admin.email, 'admin@bizsense.ai')
})

test('un jeton admin valide initialise l’identité et les permissions triées', async () => {
  const { controller, storage, calls } = createHarness(
    () => jsonResponse(ME),
    {
      'bizsense.admin.token': 'admin-token',
      'bizsense.auth.token': 'merchant-token',
    },
  )

  await controller.start()

  const state = controller.getState()
  assert.equal(state.status, 'authenticated')
  assert.equal(state.admin.email, 'admin@bizsense.ai')
  assert.equal(state.admin.role, 'admin')
  assert.deepEqual(state.permissions, ['admin:dashboard:read', 'admin:user:read'])
  assert.equal(calls.length, 1)
  assert.equal(calls[0].url, 'http://api.test/api/admin/auth/me')
  assert.equal(calls[0].options.headers.get('Authorization'), 'Bearer admin-token')
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
})

test('une session expirée purge uniquement le jeton admin', async () => {
  const { controller, storage } = createHarness(
    () => jsonResponse({ detail: 'Administrative session revoked' }, 401),
    {
      'bizsense.admin.token': 'admin-token',
      'bizsense.auth.token': 'merchant-token',
    },
  )

  await controller.start()

  const state = controller.getState()
  assert.equal(state.status, 'anonymous')
  assert.equal(state.error.kind, 'expired')
  assert.equal(storage.getItem('bizsense.admin.token'), null)
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
})

test('un compte non autorisé (403) est refusé et le jeton admin est purgé', async () => {
  const { controller, storage } = createHarness(
    () => jsonResponse({ detail: 'Merchant account cannot access administration' }, 403),
    {
      'bizsense.admin.token': 'admin-token',
      'bizsense.auth.token': 'merchant-token',
    },
  )

  await controller.start()

  const state = controller.getState()
  assert.equal(state.status, 'anonymous')
  assert.equal(state.error.kind, 'forbidden')
  assert.equal(storage.getItem('bizsense.admin.token'), null)
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
})

test('une erreur réseau conserve le jeton et expose un état réessayable', async () => {
  const { controller, storage } = createHarness(
    () => {
      throw new TypeError('réseau indisponible')
    },
    {
      'bizsense.admin.token': 'admin-token',
      'bizsense.auth.token': 'merchant-token',
    },
  )

  await controller.start()

  const state = controller.getState()
  assert.equal(state.status, 'error')
  assert.equal(state.error.kind, 'network')
  assert.match(state.error.message, /Impossible de vérifier la session/)
  assert.equal(storage.getItem('bizsense.admin.token'), 'admin-token')
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
})

test('une réponse /me invalide ne fabrique pas de session', async () => {
  const { controller, storage } = createHarness(
    () => jsonResponse({}, 200),
    { 'bizsense.admin.token': 'admin-token' },
  )

  await controller.start()

  const state = controller.getState()
  assert.equal(state.status, 'error')
  assert.equal(state.error.kind, 'invalid')
  assert.equal(storage.getItem('bizsense.admin.token'), 'admin-token')
})

test('un rôle marchand renvoyé par erreur est refusé', async () => {
  const { controller, storage } = createHarness(
    () => jsonResponse({ ...ME, role: 'merchant_owner' }, 200),
    { 'bizsense.admin.token': 'admin-token' },
  )

  await controller.start()

  assert.equal(controller.getState().status, 'anonymous')
  assert.equal(controller.getState().error.kind, 'forbidden')
  assert.equal(storage.getItem('bizsense.admin.token'), null)
})

test('les appels simultanés à refreshSession ne déclenchent qu’une requête', async () => {
  let resolveResponse
  const pending = new Promise((resolve) => {
    resolveResponse = resolve
  })
  let meCalls = 0

  const { controller } = createHarness(
    () => {
      meCalls += 1
      return pending
    },
    { 'bizsense.admin.token': 'admin-token' },
  )

  const first = controller.refreshSession()
  const second = controller.refreshSession()

  assert.equal(first, second)
  assert.equal(meCalls, 1)

  resolveResponse(jsonResponse(ME))
  const [firstState, secondState] = await Promise.all([first, second])

  assert.equal(firstState.admin.email, 'admin@bizsense.ai')
  assert.equal(secondState.admin.email, 'admin@bizsense.ai')
  assert.equal(meCalls, 1)
  assert.equal(controller.getState().status, 'authenticated')
})

test('la connexion réussie initialise la session et ne touche pas au jeton marchand', async () => {
  const { controller, storage, calls } = createHarness(
    (url) => {
      if (url.endsWith('/api/admin/auth/login')) {
        return jsonResponse({
          access_token: 'admin-token',
          token_type: 'admin_access',
          expires_in: 86400,
          role: 'admin',
        })
      }
      if (url.endsWith('/api/admin/auth/me')) return jsonResponse(ME)
      throw new Error(`route inattendue: ${url}`)
    },
    { 'bizsense.auth.token': 'merchant-token' },
  )

  const session = await controller.login(' Admin@BizSense.AI ', 'secret')

  assert.equal(session.admin.role, 'admin')
  assert.equal(controller.getState().status, 'authenticated')
  assert.equal(storage.getItem('bizsense.admin.token'), 'admin-token')
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')

  const loginCall = calls.find((call) => call.url.endsWith('/login'))
  const meCall = calls.find((call) => call.url.endsWith('/me'))
  assert.equal(loginCall.options.headers.has('Authorization'), false)
  assert.equal(meCall.options.headers.get('Authorization'), 'Bearer admin-token')
})

test('des identifiants incorrects ne laissent aucune session admin', async () => {
  const { controller, storage } = createHarness(
    () => jsonResponse({ detail: 'Invalid email or password' }, 401),
    {
      'bizsense.admin.token': 'ancien-jeton',
      'bizsense.auth.token': 'merchant-token',
    },
  )

  await assert.rejects(controller.login('admin@bizsense.ai', 'faux'), (error) => {
    assert.equal(error.status, 401)
    return true
  })

  assert.equal(controller.getState().status, 'anonymous')
  assert.equal(storage.getItem('bizsense.admin.token'), null)
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
})

test('une réponse de connexion invalide ne laisse aucune session admin', async () => {
  const { controller, storage } = createHarness(
    () => jsonResponse({ access_token: 'x', token_type: 'access' }, 200),
    { 'bizsense.auth.token': 'merchant-token' },
  )

  await assert.rejects(controller.login('admin@bizsense.ai', 'secret'), (error) => {
    assert.equal(error.status, 502)
    return true
  })

  assert.equal(storage.getItem('bizsense.admin.token'), null)
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
})

test('la déconnexion révoque la session admin sans toucher à la session marchande', async () => {
  const { controller, storage, calls } = createHarness(
    () => jsonResponse({ ok: true }),
    {
      'bizsense.admin.token': 'admin-token',
      'bizsense.auth.token': 'merchant-token',
    },
  )

  await controller.start()
  await controller.logout()

  const logoutCall = calls.find((call) => call.url.endsWith('/logout'))
  assert.equal(logoutCall.options.headers.get('Authorization'), 'Bearer admin-token')
  assert.equal(controller.getState().status, 'anonymous')
  assert.equal(storage.getItem('bizsense.admin.token'), null)
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
})

test('une panne réseau pendant la déconnexion purge quand même la session locale', async () => {
  const { controller, storage } = createHarness(
    () => {
      throw new TypeError('réseau indisponible')
    },
    {
      'bizsense.admin.token': 'admin-token',
      'bizsense.auth.token': 'merchant-token',
    },
  )

  await controller.start()
  await controller.logout()

  assert.equal(controller.getState().status, 'anonymous')
  assert.equal(storage.getItem('bizsense.admin.token'), null)
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
})

test('un 401 ultérieur déclenche l’expiration de la session admin', async () => {
  let expired = false
  const { api, controller, storage } = createHarness(
    () => (expired ? jsonResponse({ detail: 'Token expired' }, 401) : jsonResponse(ME)),
    {
      'bizsense.admin.token': 'admin-token',
      'bizsense.auth.token': 'merchant-token',
    },
  )

  await controller.start()
  assert.equal(controller.getState().status, 'authenticated')

  expired = true
  await assert.rejects(api.me(), (error) => error.status === 401)

  assert.equal(controller.getState().status, 'anonymous')
  assert.equal(controller.getState().error.kind, 'expired')
  assert.equal(storage.getItem('bizsense.admin.token'), null)
  assert.equal(storage.getItem('bizsense.auth.token'), 'merchant-token')
})

test('normalizeAdminSession refuse une charge utile incomplète', () => {
  assert.throws(() => normalizeAdminSession({ role: 'admin' }), (error) => error.status === 502)
})
