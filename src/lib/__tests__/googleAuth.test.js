import test from 'node:test'
import assert from 'node:assert/strict'
import { webcrypto, createHash } from 'node:crypto'
import {
  GOOGLE_AUTH_ENDPOINT,
  GOOGLE_CALLBACK_PATH,
  GOOGLE_STATE_STORAGE_KEY,
  GOOGLE_STATE_TTL_MS,
  base64UrlEncode,
  buildGoogleAuthUrl,
  clearGoogleCallbackUrl,
  createPkcePair,
  describeGoogleAuthError,
  describeGoogleCallbackError,
  isGoogleCallbackPath,
  readGoogleAuthState,
  readGoogleCallback,
  saveGoogleAuthState,
  startGoogleAuth,
  takeGoogleAuthState,
} from '../googleAuth.js'

function makeStorage() {
  const map = new Map()
  return {
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, String(value)),
    removeItem: (key) => map.delete(key),
    get size() {
      return map.size
    },
  }
}

test('base64UrlEncode : sans remplissage ni caractères URL-unsafe', () => {
  const bytes = new Uint8Array([0, 1, 2, 255, 250, 254])
  const encoded = base64UrlEncode(bytes)
  assert.ok(!encoded.includes('='))
  assert.ok(!/[+/]/.test(encoded))
  assert.equal(encoded, Buffer.from(bytes).toString('base64url'))
})

test('createPkcePair : verifier 43 caractères, challenge S256 exact, état aléatoire', async () => {
  const pair = await createPkcePair(webcrypto)
  assert.equal(pair.verifier.length, 43)
  assert.equal(pair.challenge.length, 43)
  assert.ok(!/[+/=]/.test(pair.verifier))
  assert.ok(!/[+/=]/.test(pair.challenge))
  assert.notEqual(pair.verifier, pair.challenge)
  assert.ok(pair.state.length >= 16)
  const expected = createHash('sha256').update(pair.verifier).digest('base64url')
  assert.equal(pair.challenge, expected)

  const other = await createPkcePair(webcrypto)
  assert.notEqual(other.verifier, pair.verifier)
  assert.notEqual(other.state, pair.state)
})

test('createPkcePair : Web Crypto absent lève une erreur claire', async () => {
  await assert.rejects(() => createPkcePair({}), /Web Crypto is unavailable/)
})

test('buildGoogleAuthUrl : paramètres OAuth2 + PKCE corrects', () => {
  const url = new URL(
    buildGoogleAuthUrl({
      clientId: 'client-id.apps.googleusercontent.com',
      redirectUri: 'https://bizsense-ai.pages.dev/auth/google/callback',
      codeChallenge: 'challenge-123',
      state: 'state-123',
    }),
  )
  assert.ok(url.toString().startsWith(GOOGLE_AUTH_ENDPOINT + '?'))
  assert.equal(url.searchParams.get('client_id'), 'client-id.apps.googleusercontent.com')
  assert.equal(url.searchParams.get('redirect_uri'), 'https://bizsense-ai.pages.dev/auth/google/callback')
  assert.equal(url.searchParams.get('response_type'), 'code')
  assert.equal(url.searchParams.get('scope'), 'openid email profile')
  assert.equal(url.searchParams.get('code_challenge'), 'challenge-123')
  assert.equal(url.searchParams.get('code_challenge_method'), 'S256')
  assert.equal(url.searchParams.get('state'), 'state-123')
  assert.equal(url.searchParams.get('prompt'), 'select_account')
})

test('buildGoogleAuthUrl : paramètres manquants rejetés', () => {
  assert.throws(() => buildGoogleAuthUrl({}), /clientId is required/)
  assert.throws(
    () =>
      buildGoogleAuthUrl({
        clientId: 'x',
        redirectUri: 'https://app/callback',
        codeChallenge: 'c',
        state: '',
      }),
    /state is required/,
  )
})

test('startGoogleAuth : mémorise le verifier et retourne l’URL Google', async () => {
  const storage = makeStorage()
  const redirectUri = 'http://127.0.0.1:5173/auth/google/callback'
  const url = new URL(
    await startGoogleAuth({
      clientId: 'client-id',
      redirectUri,
      acceptTerms: true,
      win: null,
      storage,
      cryptoImpl: webcrypto,
    }),
  )

  const stored = readGoogleAuthState(storage)
  assert.ok(stored)
  assert.equal(stored.verifier.length, 43)
  assert.equal(stored.redirectUri, redirectUri)
  assert.equal(stored.acceptTerms, true)
  assert.equal(stored.state, url.searchParams.get('state'))

  const expectedChallenge = createHash('sha256')
    .update(stored.verifier)
    .digest('base64url')
  assert.equal(url.searchParams.get('code_challenge'), expectedChallenge)
  assert.equal(url.searchParams.get('code_challenge_method'), 'S256')
  assert.equal(url.searchParams.get('redirect_uri'), redirectUri)

  // Ni le verifier ni le challenge ne sont transmis au serveur BizSense.
  assert.equal(url.searchParams.get('code_verifier'), null)
})

test('startGoogleAuth : sans stockage de session, erreur claire', async () => {
  await assert.rejects(
    () =>
      startGoogleAuth({
        clientId: 'x',
        redirectUri: 'https://app/callback',
        win: null,
        storage: null,
        cryptoImpl: webcrypto,
      }),
    /Session storage is unavailable/,
  )
})

test('état PKCE : aller-retour, consommation et expiration', () => {
  const storage = makeStorage()
  saveGoogleAuthState(
    {
      state: 'state-123',
      verifier: 'v'.repeat(43),
      redirectUri: 'https://app/auth/google/callback',
      acceptTerms: false,
    },
    storage,
    1_000,
  )

  const read = readGoogleAuthState(storage, 1_000)
  assert.deepEqual(read, {
    state: 'state-123',
    verifier: 'v'.repeat(43),
    redirectUri: 'https://app/auth/google/callback',
    acceptTerms: false,
    createdAt: 1_000,
  })

  // Expiré après le TTL.
  assert.equal(readGoogleAuthState(storage, 1_000 + GOOGLE_STATE_TTL_MS + 1), null)
  // Toujours présent si on ne consomme pas.
  assert.ok(readGoogleAuthState(storage, 1_000))

  const taken = takeGoogleAuthState(storage, 1_000)
  assert.equal(taken?.state, 'state-123')
  assert.equal(readGoogleAuthState(storage, 1_000), null)
  assert.equal(taken && takeGoogleAuthState(storage, 1_000), null)
})

test('état PKCE : entrées invalides ou corrompues → null', () => {
  const storage = makeStorage()
  assert.equal(readGoogleAuthState(storage), null)

  storage.setItem(GOOGLE_STATE_STORAGE_KEY, 'not-json')
  assert.equal(readGoogleAuthState(storage), null)

  storage.setItem(GOOGLE_STATE_STORAGE_KEY, JSON.stringify({ state: 'x' }))
  assert.equal(readGoogleAuthState(storage), null)

  storage.setItem(
    GOOGLE_STATE_STORAGE_KEY,
    JSON.stringify({
      state: 's',
      verifier: 'v'.repeat(43),
      redirectUri: 'https://app/cb',
      createdAt: 'nope',
    }),
  )
  assert.equal(readGoogleAuthState(storage), null)

  // take() nettoie même une entrée invalide.
  takeGoogleAuthState(storage)
  assert.equal(storage.size, 0)
})

test('isGoogleCallbackPath : exact, tolère une barre finale', () => {
  assert.equal(isGoogleCallbackPath(GOOGLE_CALLBACK_PATH), true)
  assert.equal(isGoogleCallbackPath(GOOGLE_CALLBACK_PATH + '/'), true)
  assert.equal(isGoogleCallbackPath('/auth/google/callback/x'), false)
  assert.equal(isGoogleCallbackPath('/connexion'), false)
})

test('readGoogleCallback : code/state/erreur du callback Google', () => {
  const win = {
    location: {
      pathname: GOOGLE_CALLBACK_PATH,
      search: '?code=abc%20123&state=s%2Ft&scope=openid',
    },
  }
  assert.deepEqual(readGoogleCallback(win), {
    code: 'abc 123',
    state: 's/t',
    error: '',
    errorDescription: '',
  })

  const denied = {
    location: {
      pathname: GOOGLE_CALLBACK_PATH + '/',
      search: '?error=access_denied&error_description=User+denied&state=x',
    },
  }
  assert.equal(readGoogleCallback(denied).error, 'access_denied')
  assert.equal(readGoogleCallback(denied).errorDescription, 'User denied')

  // Hors callback, ou sans code/erreur : rien à traiter.
  assert.equal(readGoogleCallback({ location: { pathname: '/connexion', search: '?code=x' } }), null)
  assert.equal(
    readGoogleCallback({ location: { pathname: GOOGLE_CALLBACK_PATH, search: '' } }),
    null,
  )
  assert.equal(readGoogleCallback(null), null)
})

test('clearGoogleCallbackUrl : nettoie l’URL sans rechargement', () => {
  const calls = []
  const win = {
    location: { pathname: GOOGLE_CALLBACK_PATH, search: '?code=secret' },
    history: { replaceState: (...args) => calls.push(args) },
  }
  assert.equal(clearGoogleCallbackUrl(win), true)
  assert.equal(calls.length, 1)
  assert.deepEqual(calls[0].slice(1), ['', '/#connexion'])

  // Hors callback : sans effet.
  assert.equal(clearGoogleCallbackUrl({ location: { pathname: '/' }, history: {} }), false)

  // Historique indisponible : sans planter.
  const broken = {
    location: { pathname: GOOGLE_CALLBACK_PATH },
    history: { replaceState: () => { throw new Error('SecurityError') } },
  }
  assert.equal(clearGoogleCallbackUrl(broken), false)
})

test('describeGoogleCallbackError : messages clairs, rien de sensible', () => {
  assert.equal(describeGoogleCallbackError('access_denied'), 'Connexion Google annulée.')
  assert.match(describeGoogleCallbackError('server_error'), /indisponible/)
  assert.match(describeGoogleCallbackError('autre'), /échoué/)
  assert.match(describeGoogleCallbackError(''), /échoué/)
})

test('describeGoogleAuthError : codes backend, statuts et réseau', () => {
  assert.match(
    describeGoogleAuthError({ status: 409, data: { detail: { code: 'email_verification_required' } } }),
    /non vérifié/,
  )
  assert.match(
    describeGoogleAuthError({ status: 409, data: { detail: { code: 'signup_required' } } }),
    /Créer un compte/,
  )
  assert.match(describeGoogleAuthError({ status: 429 }), /Trop de tentatives/)
  assert.match(describeGoogleAuthError({ status: 503 }), /disponible/)
  assert.match(describeGoogleAuthError({ status: 401 }), /échoué/)
  assert.match(describeGoogleAuthError({ isNetwork: true }), /connexion/i)
  assert.match(
    describeGoogleAuthError({ status: 403, message: 'Ce compte est désactivé.' }),
    /désactivé/,
  )
})
