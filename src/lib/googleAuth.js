/**
 * Connexion Google OAuth2 Authorization Code + PKCE, sans script Google.
 *
 * Le navigateur génère la paire PKCE et l'état anti-CSRF, puis redirige vers
 * Google. Au retour, le backend échange le code contre l'identité vérifiée :
 * le client secret ne quitte jamais le serveur et aucun script tiers n'est
 * chargé dans la page (la CSP reste inchangée).
 *
 * Toute la logique d'URL et de stockage vit ici, en JS pur, pour rester
 * testable avec `node --test` sans DOM ni JSX.
 */

export const GOOGLE_AUTH_ENDPOINT = 'https://accounts.google.com/o/oauth2/v2/auth'
export const GOOGLE_CALLBACK_PATH = '/auth/google/callback'
export const GOOGLE_STATE_STORAGE_KEY = 'bizsense.google.oauth'
// Un code d'autorisation Google est court (10 minutes). On garde une marge
// pour un aller-retour lent, sans laisser traîner un verifier indéfiniment.
export const GOOGLE_STATE_TTL_MS = 15 * 60 * 1000
const GOOGLE_SCOPE = 'openid email profile'

function defaultWindow() {
  return typeof window === 'undefined' ? null : window
}

function defaultStorage(win) {
  try {
    return win?.sessionStorage || null
  } catch {
    return null
  }
}

function webCrypto(cryptoImpl) {
  const value =
    cryptoImpl || (typeof globalThis !== 'undefined' ? globalThis.crypto : undefined)
  if (!value || typeof value.getRandomValues !== 'function' || !value.subtle) {
    throw new Error('Web Crypto is unavailable')
  }
  return value
}

function requireText(value, name) {
  const text = typeof value === 'string' ? value.trim() : ''
  if (!text) throw new Error(`${name} is required`)
  return text
}

/** Encode des octets en base64url, sans remplissage (`=`). */
export function base64UrlEncode(bytes) {
  let binary = ''
  for (const byte of bytes) binary += String.fromCharCode(byte)
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

/**
 * Génère le verifier, son challenge S256 et l'état anti-CSRF.
 *
 * Le verifier fait 43 caractères (32 octets), la longueur minimale exigée par
 * PKCE et acceptée par le schéma backend (43 à 128).
 */
export async function createPkcePair(cryptoImpl) {
  const crypto = webCrypto(cryptoImpl)

  const verifierBytes = new Uint8Array(32)
  crypto.getRandomValues(verifierBytes)
  const verifier = base64UrlEncode(verifierBytes)

  const digest = await crypto.subtle.digest(
    'SHA-256',
    new TextEncoder().encode(verifier),
  )
  const challenge = base64UrlEncode(new Uint8Array(digest))

  const stateBytes = new Uint8Array(16)
  crypto.getRandomValues(stateBytes)
  const state = base64UrlEncode(stateBytes)

  return { verifier, challenge, state }
}

/** Construit l'URL d'autorisation Google à partir de la config serveur. */
export function buildGoogleAuthUrl({
  clientId,
  redirectUri,
  codeChallenge,
  state,
  prompt = 'select_account',
}) {
  const params = new URLSearchParams({
    client_id: requireText(clientId, 'clientId'),
    redirect_uri: requireText(redirectUri, 'redirectUri'),
    response_type: 'code',
    scope: GOOGLE_SCOPE,
    code_challenge: requireText(codeChallenge, 'codeChallenge'),
    code_challenge_method: 'S256',
    state: requireText(state, 'state'),
    prompt,
  })
  return `${GOOGLE_AUTH_ENDPOINT}?${params.toString()}`
}

/** Mémorise l'état PKCE le temps du passage chez Google (même onglet). */
export function saveGoogleAuthState(
  { state, verifier, redirectUri, acceptTerms = true },
  storage,
  now = Date.now(),
) {
  if (!storage) throw new Error('Session storage is unavailable')
  const payload = {
    state: requireText(state, 'state'),
    verifier: requireText(verifier, 'verifier'),
    redirectUri: requireText(redirectUri, 'redirectUri'),
    acceptTerms: Boolean(acceptTerms),
    createdAt: now,
  }
  storage.setItem(GOOGLE_STATE_STORAGE_KEY, JSON.stringify(payload))
}

/** Relit l'état PKCE sans le consommer ; `null` si absent, invalide ou expiré. */
export function readGoogleAuthState(storage, now = Date.now()) {
  if (!storage) return null
  let raw = null
  try {
    raw = storage.getItem(GOOGLE_STATE_STORAGE_KEY)
  } catch {
    return null
  }
  if (!raw) return null

  let payload = null
  try {
    payload = JSON.parse(raw)
  } catch {
    return null
  }
  if (!payload || typeof payload !== 'object') return null

  const { state, verifier, redirectUri, acceptTerms, createdAt } = payload
  if (
    typeof state !== 'string' ||
    !state ||
    typeof verifier !== 'string' ||
    !verifier ||
    typeof redirectUri !== 'string' ||
    !redirectUri ||
    typeof createdAt !== 'number' ||
    !Number.isFinite(createdAt)
  ) {
    return null
  }
  if (Math.abs(now - createdAt) > GOOGLE_STATE_TTL_MS) return null

  return {
    state,
    verifier,
    redirectUri,
    acceptTerms: acceptTerms === true,
    createdAt,
  }
}

/** Relit puis efface l'état PKCE : un code ne peut pas être rejoué. */
export function takeGoogleAuthState(
  storage = defaultStorage(defaultWindow()),
  now = Date.now(),
) {
  const value = readGoogleAuthState(storage, now)
  try {
    storage?.removeItem(GOOGLE_STATE_STORAGE_KEY)
  } catch {
    /* stockage indisponible : rien à effacer */
  }
  return value
}

function normalizedPath(pathname) {
  const value = String(pathname || '/')
  if (value.length > 1 && value.endsWith('/')) return value.replace(/\/+$/, '')
  return value
}

/** Vrai si l'URL courante est le callback Google. */
export function isGoogleCallbackPath(pathname) {
  return normalizedPath(pathname) === GOOGLE_CALLBACK_PATH
}

/**
 * Lit `code`, `state` et l'éventuelle erreur du callback Google.
 * Retourne `null` sur toute autre page.
 */
export function readGoogleCallback(win = defaultWindow()) {
  if (!win || !isGoogleCallbackPath(win.location?.pathname)) return null
  const params = new URLSearchParams(win.location?.search || '')
  const code = (params.get('code') || '').trim()
  const error = (params.get('error') || '').trim()
  if (!code && !error) return null
  return {
    code,
    state: (params.get('state') || '').trim(),
    error,
    errorDescription: (params.get('error_description') || '').trim(),
  }
}

/**
 * Retire le code du callback de l'URL et de l'historique.
 * Retourne `false` si l'URL n'est pas un callback ou si l'historique échoue.
 */
export function clearGoogleCallbackUrl(
  win = defaultWindow(),
  replacement = 'connexion',
) {
  if (!win || !isGoogleCallbackPath(win.location?.pathname)) return false
  try {
    win.history.replaceState(null, '', replacement ? `/#${replacement}` : '/')
    return true
  } catch {
    return false
  }
}

/** Démarre le flux : mémorise PKCE puis retourne l'URL Google à ouvrir. */
export async function startGoogleAuth({
  clientId,
  redirectUri,
  acceptTerms = true,
  win = defaultWindow(),
  storage,
  cryptoImpl,
} = {}) {
  const target = win || defaultWindow()
  const store = storage || defaultStorage(target)
  const pair = await createPkcePair(cryptoImpl)
  saveGoogleAuthState(
    {
      state: pair.state,
      verifier: pair.verifier,
      redirectUri,
      acceptTerms,
    },
    store,
  )
  return buildGoogleAuthUrl({
    clientId,
    redirectUri,
    codeChallenge: pair.challenge,
    state: pair.state,
  })
}

/** Message affiché quand Google renvoie une erreur d'autorisation. */
export function describeGoogleCallbackError(error) {
  switch (String(error || '').trim()) {
    case 'access_denied':
      return 'Connexion Google annulée.'
    case 'temporarily_unavailable':
    case 'server_error':
      return 'Google est momentanément indisponible. Réessayez dans un instant.'
    default:
      return 'La connexion Google a échoué. Réessayez.'
  }
}

/** Message affiché quand l'échange du code côté backend échoue. */
export function describeGoogleAuthError(error) {
  const code = error?.data?.detail?.code || error?.data?.code
  if (code === 'email_verification_required') {
    return 'Cette adresse e-mail est déjà associée à un compte non vérifié. Connectez-vous avec votre mot de passe ou votre numéro WhatsApp pour le vérifier, puis réessayez avec Google.'
  }
  if (code === 'signup_required') {
    return 'Aucun compte n’existe encore pour cette adresse. Ouvrez « Créer un compte », acceptez les conditions, puis réessayez avec Google.'
  }
  if (error?.status === 429) {
    return 'Trop de tentatives de connexion. Réessayez dans un moment.'
  }
  if (error?.status === 503) {
    return 'La connexion Google n’est pas disponible pour le moment.'
  }
  if (error?.status === 401 || error?.status === 400) {
    return 'La connexion Google a échoué ou a été annulée. Réessayez.'
  }
  if (error?.isNetwork) {
    return 'Impossible de joindre BizSense. Vérifiez votre connexion puis réessayez.'
  }
  const message = typeof error?.message === 'string' ? error.message.trim() : ''
  return message || 'La connexion Google a échoué. Réessayez.'
}
