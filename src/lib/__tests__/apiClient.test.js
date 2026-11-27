import test from 'node:test'
import assert from 'node:assert/strict'
import {
  ApiError,
  DEFAULT_API_URL,
  RELATIVE_API_URL,
  createApiClient,
  createTokenStore,
  resolveBaseUrl,
} from '../apiClient.js'

function jsonResponse(data, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => (data === null ? '' : JSON.stringify(data)),
  }
}

test('resolveBaseUrl utilise l’URL de développement par défaut', () => {
  assert.equal(resolveBaseUrl(undefined), DEFAULT_API_URL)
  assert.equal(resolveBaseUrl(''), DEFAULT_API_URL)
  assert.equal(resolveBaseUrl('   '), DEFAULT_API_URL)
  assert.equal(DEFAULT_API_URL, 'http://127.0.0.1:8000')
})

test('resolveBaseUrl respecte VITE_API_URL et retire les slashs finaux', () => {
  assert.equal(resolveBaseUrl('http://localhost:9000'), 'http://localhost:9000')
  assert.equal(resolveBaseUrl('http://localhost:9000///'), 'http://localhost:9000')
  assert.equal(resolveBaseUrl(' https://api.exemple.com/ '), 'https://api.exemple.com')
})

test('resolveBaseUrl reste en same-origin sur un site publié', () => {
  // Aucune URL figée dans le bundle : le proxy /api de Cloudflare Pages relaie.
  assert.equal(RELATIVE_API_URL, '')
  assert.equal(resolveBaseUrl(undefined, 'bizsense-ai.pages.dev'), RELATIVE_API_URL)
  assert.equal(resolveBaseUrl('', 'bizsense-ai.pages.dev'), RELATIVE_API_URL)
  // Un build de développement publié par erreur n'appelle jamais localhost.
  assert.equal(
    resolveBaseUrl('http://127.0.0.1:8000', 'bizsense-ai.pages.dev'),
    RELATIVE_API_URL,
  )
  // Une origine explicite (autre hébergement, futur domaine) reste respectée.
  assert.equal(
    resolveBaseUrl('https://api.exemple.com', 'bizsense-ai.pages.dev'),
    'https://api.exemple.com',
  )
  // En local, une valeur explicite (proxy Vite, backend distant) est respectée.
  assert.equal(resolveBaseUrl('http://localhost:9000', 'localhost'), 'http://localhost:9000')
})

test('createTokenStore lit, écrit et supprime le jeton', () => {
  const map = new Map()
  const storage = {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, v),
    removeItem: (k) => map.delete(k),
  }
  const store = createTokenStore(storage)

  assert.equal(store.read(), null)
  store.write('jeton-123')
  assert.equal(store.read(), 'jeton-123')
  store.clear()
  assert.equal(store.read(), null)
})

test('createTokenStore résiste à un stockage indisponible', () => {
  const storage = {
    getItem: () => {
      throw new Error('refusé')
    },
    setItem: () => {
      throw new Error('refusé')
    },
    removeItem: () => {
      throw new Error('refusé')
    },
  }
  const store = createTokenStore(storage)
  assert.equal(store.read(), null)
  assert.doesNotThrow(() => store.write('x'))
  assert.doesNotThrow(() => store.clear())
})

test('le client ajoute le JWT aux requêtes authentifiées', async () => {
  let captured
  const client = createApiClient({
    baseUrl: 'http://api.test',
    getToken: () => 'abc.def.ghi',
    fetchImpl: async (url, options) => {
      captured = { url, options }
      return jsonResponse({ ok: true })
    },
  })

  const data = await client.get('/api/auth/me')

  assert.deepEqual(data, { ok: true })
  assert.equal(captured.url, 'http://api.test/api/auth/me')
  assert.equal(captured.options.method, 'GET')
  assert.equal(captured.options.headers.get('Authorization'), 'Bearer abc.def.ghi')
  assert.equal(captured.options.body, undefined)
})

test('le client n’envoie pas d’en-tête Authorization sans jeton', async () => {
  let captured
  const client = createApiClient({
    baseUrl: 'http://api.test',
    getToken: () => null,
    fetchImpl: async (url, options) => {
      captured = options
      return jsonResponse([])
    },
  })

  await client.get('/api/products')
  assert.equal(captured.headers.has('Authorization'), false)
})

test('le client sérialise le corps JSON et le Content-Type', async () => {
  let captured
  const client = createApiClient({
    baseUrl: 'http://api.test',
    fetchImpl: async (url, options) => {
      captured = options
      return jsonResponse({ id: 'p1' }, 201)
    },
  })

  const created = await client.post('/api/products', { name: 'Riz', sale_price: 500 })
  assert.deepEqual(created, { id: 'p1' })
  assert.equal(captured.headers.get('Content-Type'), 'application/json')
  assert.deepEqual(JSON.parse(captured.body), {
    name: 'Riz',
    sale_price: 500,
  })
})

test('un 401 déclenche la déconnexion centralisée et une ApiError dédiée', async () => {
  let unauthorizedCalls = 0
  const client = createApiClient({
    baseUrl: 'http://api.test',
    getToken: () => 'expiré',
    onUnauthorized: () => {
      unauthorizedCalls += 1
    },
    fetchImpl: async () => jsonResponse({ detail: 'Token expired' }, 401),
  })

  await assert.rejects(
    () => client.get('/api/transactions'),
    (error) => {
      assert.ok(error instanceof ApiError)
      assert.equal(error.status, 401)
      assert.equal(error.isUnauthorized, true)
      assert.match(error.message, /Session expirée/)
      return true
    },
  )
  assert.equal(unauthorizedCalls, 1)
})

test('une erreur réseau produit un message explicite', async () => {
  const client = createApiClient({
    baseUrl: 'http://api.test',
    fetchImpl: async () => {
      throw new TypeError('fetch failed')
    },
  })

  await assert.rejects(
    () => client.get('/health'),
    (error) => {
      assert.equal(error.isNetwork, true)
      assert.equal(error.status, 0)
      assert.match(error.message, /Impossible de joindre BizSense/)
      return true
    },
  )
})

test('une action pas encore disponible reste lisible', async () => {
  const client = createApiClient({
    baseUrl: 'http://api.test',
    fetchImpl: async () => jsonResponse(null, 405),
  })

  await assert.rejects(
    () => client.post('/api/transactions', {}),
    (error) => {
      assert.equal(error.status, 405)
      assert.match(error.message, /pas encore disponible/i)
      return true
    },
  )
})

test('les erreurs de validation FastAPI sont restituées en français', async () => {
  const client = createApiClient({
    baseUrl: 'http://api.test',
    fetchImpl: async () =>
      jsonResponse({ detail: [{ loc: ['body', 'name'], msg: 'value is required', type: 'value_error' }] }, 422),
  })

  await assert.rejects(
    () => client.post('/api/products', { name: '' }),
    (error) => {
      assert.equal(error.status, 422)
      assert.equal(error.message, 'Cette valeur est obligatoire.')
      return true
    },
  )
})

test('un 401 de connexion n’est pas présenté comme une session expirée', async () => {
  let unauthorizedCalls = 0
  const client = createApiClient({
    baseUrl: 'http://api.test',
    getToken: () => null,
    onUnauthorized: () => {
      unauthorizedCalls += 1
    },
    fetchImpl: async () => jsonResponse({ detail: 'Invalid email or password' }, 401),
  })

  await assert.rejects(
    () => client.post('/api/auth/login', { email: 'a@b.c', password: 'x' }),
    (error) => {
      assert.equal(error.isUnauthorized, true)
      assert.equal(error.message, 'E-mail ou mot de passe incorrect.')
      return true
    },
  )
  assert.equal(unauthorizedCalls, 0)
})

test('un détail texte connu du backend est traduit', async () => {
  const client = createApiClient({
    baseUrl: 'http://api.test',
    fetchImpl: async () => jsonResponse({ detail: 'Email already registered' }, 409),
  })

  await assert.rejects(
    () => client.post('/api/auth/register', {}),
    (error) => {
      assert.equal(error.status, 409)
      assert.equal(error.message, 'Cette adresse e-mail possède déjà un compte.')
      return true
    },
  )
})

test('une réponse vide (204) ne casse pas le parsing', async () => {
  const client = createApiClient({
    baseUrl: 'http://api.test',
    fetchImpl: async () => jsonResponse(null, 204),
  })
  assert.equal(await client.delete('/api/products/p1'), null)
})

test('ApiError expose retry_after_seconds pour un détail structuré', async () => {
  const client = createApiClient({
    baseUrl: 'http://api.test',
    fetchImpl: async () =>
      jsonResponse(
        {
          detail: {
            message: 'Verification resend cooldown active. Please retry later.',
            retry_after_seconds: 42,
          },
        },
        429,
      ),
  })

  await assert.rejects(
    () => client.post('/api/auth/resend-verification', { email: 'a@b.c' }),
    (error) => {
      assert.equal(error.status, 429)
      assert.equal(error.data.detail.retry_after_seconds, 42)
      assert.match(error.message, /cooldown/i)
      return true
    },
  )
})

test('ApiError signale une panne réseau', async () => {
  const client = createApiClient({
    baseUrl: 'http://api.test',
    fetchImpl: async () => {
      throw new TypeError('fetch failed')
    },
  })

  await assert.rejects(
    () => client.post('/api/auth/verify', { token: 'abc' }),
    (error) => {
      assert.equal(error.isNetwork, true)
      assert.match(error.message, /Impossible de joindre BizSense/i)
      return true
    },
  )
})

test('baseUrl vide en production produit des appels relatifs sans localhost', async () => {
  const captured = []
  const client = createApiClient({
    baseUrl: '',
    fetchImpl: async (url, options) => {
      captured.push({ url, options })
      return jsonResponse({ ok: true })
    },
  })

  await client.get('/api/auth/me')

  assert.equal(captured.length, 1)
  assert.equal(captured[0].url, '/api/auth/me')
  assert.equal(captured[0].url.startsWith('http://127.0.0.1:8000'), false)
})

test('baseUrl explicite utilise cette origine API', async () => {
  let capturedUrl = ''
  const client = createApiClient({
    baseUrl: 'https://api.example.com',
    fetchImpl: async (url) => {
      capturedUrl = url
      return jsonResponse({ ok: true })
    },
  })

  await client.get('/api/auth/me')

  assert.equal(capturedUrl, 'https://api.example.com/api/auth/me')
})

test('développement local sans base explicite conserve le backend local', async () => {
  let capturedUrl = ''
  const client = createApiClient({
    fetchImpl: async (url) => {
      capturedUrl = url
      return jsonResponse({ ok: true })
    },
  })

  await client.get('/api/auth/me')

  assert.equal(capturedUrl, `${DEFAULT_API_URL}/api/auth/me`)
})

test('développement local avec base vide résolue reste sur le backend local', async () => {
  let capturedUrl = ''
  const client = createApiClient({
    baseUrl: resolveBaseUrl('', 'localhost'),
    fetchImpl: async (url) => {
      capturedUrl = url
      return jsonResponse({ ok: true })
    },
  })

  await client.get('/api/auth/me')

  assert.equal(capturedUrl, `${DEFAULT_API_URL}/api/auth/me`)
})

test('base vide conserve Authorization et Idempotency-Key', async () => {
  let captured
  const client = createApiClient({
    baseUrl: '',
    getToken: () => 'token-123',
    fetchImpl: async (url, options) => {
      captured = { url, options }
      return jsonResponse({ ok: true })
    },
  })

  await client.request('/api/transactions', {
    method: 'POST',
    body: { amount: 1000 },
    headers: { 'Idempotency-Key': 'idem-123' },
  })

  assert.equal(captured.url, '/api/transactions')
  assert.equal(captured.options.headers.get('Authorization'), 'Bearer token-123')
  assert.equal(captured.options.headers.get('Idempotency-Key'), 'idem-123')
  assert.equal(captured.options.headers.get('Content-Type'), 'application/json')
})

test('base vide conserve la gestion des erreurs réseau', async () => {
  const client = createApiClient({
    baseUrl: '',
    fetchImpl: async () => {
      throw new TypeError('fetch failed')
    },
  })

  await assert.rejects(
    () => client.get('/api/auth/me'),
    (error) => {
      assert.equal(error.isNetwork, true)
      assert.equal(error.status, 0)
      assert.match(error.message, /Impossible de joindre BizSense/i)
      return true
    },
  )
})
