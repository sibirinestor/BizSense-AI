/**
 * Client HTTP centralisé, sans dépendance React ni Vite,
 * afin de rester testable avec `node --test`.
 */

export const DEFAULT_API_URL = 'http://127.0.0.1:8000'
// Base relative : en production, les appels passent par le proxy same-origin
// `/api/*` de Cloudflare Pages (functions/api/[[path]].js). L'URL du backend
// n'est donc jamais figée dans le bundle du navigateur.
export const RELATIVE_API_URL = ''

function isLocalHostname(hostname) {
  const host = (hostname || '').toLowerCase()
  return !host || host === 'localhost' || host === '127.0.0.1' || host === '::1' || host === '[::1]'
}

/**
 * Résout la base de l'API :
 * - une valeur explicite (`VITE_API_BASE_URL`) est toujours respectée ;
 * - en local sans valeur, le backend de développement est appelé ;
 * - sur un site publié sans valeur (ou avec une valeur localhost héritée d'un
 *   build de développement), on reste en same-origin via le proxy `/api`, pour
 *   ne jamais appeler `localhost` depuis le navigateur d'un commerçant.
 */
export function resolveBaseUrl(raw, hostname) {
  const value = (raw || '').trim()
  const local = isLocalHostname(hostname)
  const pointsToLocalhost = /^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(:|\/|$)/i.test(value)
  if (value && (local || !pointsToLocalhost)) {
    return value.replace(/\/+$/, '')
  }
  if (!local) return RELATIVE_API_URL
  return DEFAULT_API_URL
}

/**
 * Stockage du jeton, isolé pour rester testable sans navigateur.
 * En production, un cookie httpOnly serait préférable au localStorage.
 */
export function readCookie(name) {
  if (typeof document === 'undefined' || !document.cookie) return null
  const prefix = `${name}=`
  for (const part of document.cookie.split(';')) {
    const value = part.trim()
    if (value.startsWith(prefix)) {
      try {
        return decodeURIComponent(value.slice(prefix.length))
      } catch {
        return null
      }
    }
  }
  return null
}

export function hasSessionCookie(admin = false) {
  return readCookie(admin ? 'bizsense_admin_session_present' : 'bizsense_session_present') === '1'
}

export function createTokenStore(storage, key = 'bizsense.auth.token') {
  const target = storage || (typeof localStorage !== 'undefined' ? localStorage : null)

  return {
    read() {
      try {
        return target ? target.getItem(key) : null
      } catch {
        return null
      }
    },
    write(token) {
      try {
        if (!target) return
        if (token) target.setItem(key, token)
        else target.removeItem(key)
      } catch {
        /* stockage indisponible */
      }
    },
    clear() {
      this.write(null)
    },
  }
}

export class ApiError extends Error {
  constructor(message, { status = 0, data = null, isNetwork = false, isUnauthorized = false } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.data = data
    this.isNetwork = isNetwork
    this.isUnauthorized = isUnauthorized
  }
}

const BACKEND_MESSAGES_FR = {
  'Email already registered': 'Cette adresse e-mail possède déjà un compte.',
  'Phone number already registered': 'Ce numéro de téléphone est déjà utilisé.',
  'Invalid email or password': 'E-mail ou mot de passe incorrect.',
  'Inactive user': 'Ce compte est désactivé.',
  'Verification token required': 'Code de vérification manquant.',
  'Verification token expired': 'Le code de vérification a expiré.',
  'Invalid verification token': 'Le code de vérification est invalide.',
  'Invalid verification token type': 'Le code de vérification est invalide.',
  'Reset token expired': 'Le lien de réinitialisation a expiré.',
  'Invalid reset token': 'Le lien de réinitialisation est invalide.',
  'Invalid reset token type': 'Le lien de réinitialisation est invalide.',
  'Invalid or expired reset token': 'Ce lien de réinitialisation est invalide ou a expiré.',
  'User not found': 'Utilisateur introuvable.',
  'Business not found': 'Commerce introuvable.',
  'Product not found': 'Produit introuvable.',
  'Category not found': 'Catégorie introuvable.',
  'Sale not found': 'Vente introuvable.',
  'Invalid sale': 'La vente est invalide.',
  'Sale cannot be confirmed': 'Cette vente ne peut pas être confirmée.',
  'Sale cannot be cancelled': 'Cette vente ne peut pas être annulée.',
  'name is required': 'Le nom est obligatoire.',
  'value is required': 'Cette valeur est obligatoire.',
  'quantity must be positive': 'La quantité doit être supérieure à zéro.',
  'Invalid email address': 'Adresse e-mail invalide.',
}

function extractMessage(data, status) {
  let raw = null

  if (data && typeof data === 'object') {
    if (typeof data.detail === 'string') raw = data.detail
    else if (data.detail && typeof data.detail === 'object' && !Array.isArray(data.detail)) {
      if (typeof data.detail.message === 'string') raw = data.detail.message
      else if (typeof data.detail.detail === 'string') raw = data.detail.detail
    } else if (Array.isArray(data.detail) && data.detail.length) {
      const first = data.detail[0]
      if (first && typeof first.msg === 'string') {
        raw = first.msg.replace(/^Value error, /, '')
      } else {
        return 'Certaines informations sont invalides.'
      }
    } else if (typeof data.message === 'string') raw = data.message
  } else if (typeof data === 'string' && data.trim()) {
    raw = data.trim()
  }

  if (raw) return BACKEND_MESSAGES_FR[raw] || raw
  if (status === 404) return 'Cette information est introuvable.'
  if (status === 405) return 'Cette action n’est pas encore disponible. Réessayez dans un instant.'
  return 'Un problème est survenu. Réessayez dans un instant.'
}

export function createApiClient({
  baseUrl = DEFAULT_API_URL,
  getToken = () => null,
  onUnauthorized = () => {},
  fetchImpl,
  cookieAuth = false,
  csrfCookie = 'bizsense_csrf',
} = {}) {
  // Une base vide explicite signifie « même origine » (proxy Cloudflare).
  // Ne pas repasser par resolveBaseUrl('') sans hostname, qui choisit le
  // backend local en développement. `undefined` conserve le défaut local.
  const root = baseUrl === '' ? RELATIVE_API_URL : resolveBaseUrl(baseUrl)
  const doFetch = fetchImpl || ((...args) => fetch(...args))

  async function request(path, { method = 'GET', body, headers, signal, timeoutMs } = {}) {
    const url = `${root}${path.startsWith('/') ? path : `/${path}`}`
    const finalHeaders = new Headers(headers || {})
    const isForm = typeof FormData !== 'undefined' && body instanceof FormData

    if (body !== undefined && body !== null && !isForm && !finalHeaders.has('Content-Type')) {
      finalHeaders.set('Content-Type', 'application/json')
    }

    const token = cookieAuth ? null : getToken()
    if (token) finalHeaders.set('Authorization', `Bearer ${token}`)
    if (cookieAuth) {
      finalHeaders.set('X-BizSense-Session-Mode', 'cookie')
      if (!['GET', 'HEAD', 'OPTIONS'].includes(String(method).toUpperCase())) {
        const csrf = readCookie(csrfCookie)
        if (csrf) finalHeaders.set('X-CSRF-Token', csrf)
      }
    }

    // Timeout client optionnel : on conserve le signal fourni (annulation manuelle)
    // et on y ajoute une annulation automatique après ``timeoutMs``.
    let timeoutId = null
    let combinedSignal = signal
    if (timeoutMs && timeoutMs > 0) {
      const controller = new AbortController()
      combinedSignal = controller.signal
      if (signal) {
        if (signal.aborted) controller.abort()
        else signal.addEventListener('abort', () => controller.abort(), { once: true })
      }
      timeoutId = setTimeout(() => controller.abort(), timeoutMs)
    }

    let response
    let timedOut = false
    try {
      response = await doFetch(url, {
        method,
        headers: finalHeaders,
        body: body === undefined || body === null ? undefined : isForm ? body : JSON.stringify(body),
        credentials: cookieAuth ? 'include' : undefined,
        signal: combinedSignal,
      })
    } catch (error) {
      if (timeoutId) clearTimeout(timeoutId)
      const aborted = combinedSignal && combinedSignal.aborted
      if (aborted && !(signal && signal.aborted)) timedOut = true
      throw new ApiError(
        timedOut
          ? 'Le tour vocal a pris trop de temps. Réessayez avec le même message : rien ne sera enregistré en double.'
          : 'Impossible de joindre BizSense. Vérifiez votre connexion puis réessayez.',
        { isNetwork: true, data: null },
      )
    }
    if (timeoutId) clearTimeout(timeoutId)

    const text = typeof response.text === 'function' ? await response.text() : ''
    let data = null
    if (text) {
      try {
        data = JSON.parse(text)
      } catch {
        data = text
      }
    }

    if (response.status === 401) {
      // Une session existante est purgée uniquement si un jeton était présent
      // ou si le navigateur utilise les cookies. Un échec de connexion ne doit
      // pas être présenté comme une session expirée.
      const isLogin =
        path.startsWith('/api/auth/login') ||
        path.startsWith('/api/auth/google') ||
        path.startsWith('/api/admin/auth/login')
      if (token || (cookieAuth && !isLogin)) onUnauthorized()
      throw new ApiError(
        token || (cookieAuth && !isLogin)
          ? 'Session expirée. Veuillez vous reconnecter.'
          : extractMessage(data, 401),
        { status: 401, data, isUnauthorized: true },
      )
    }

    if (!response.ok) {
      throw new ApiError(extractMessage(data, response.status), {
        status: response.status,
        data,
      })
    }

    return data
  }

  return {
    baseUrl: root,
    request,
    get: (path) => request(path),
    post: (path, body) => request(path, { method: 'POST', body: body === undefined ? null : body }),
    patch: (path, body) => request(path, { method: 'PATCH', body: body === undefined ? null : body }),
    delete: (path) => request(path, { method: 'DELETE' }),
  }
}
