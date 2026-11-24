/**
 * Client HTTP centralisé, sans dépendance React ni Vite,
 * afin de rester testable avec `node --test`.
 */

export const DEFAULT_API_URL = 'http://127.0.0.1:8000'

export function resolveBaseUrl(raw) {
  const value = (raw || '').trim()
  if (!value) return DEFAULT_API_URL
  return value.replace(/\/+$/, '')
}

/**
 * Stockage du jeton, isolé pour rester testable sans navigateur.
 * En production, un cookie httpOnly serait préférable au localStorage.
 */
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
  'Verification token required': 'Jeton de vérification manquant.',
  'Verification token expired': 'Le jeton de vérification a expiré.',
  'Invalid verification token': 'Le jeton de vérification est invalide.',
  'Invalid verification token type': 'Le jeton de vérification est invalide.',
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
        return 'Données invalides envoyées au serveur.'
      }
    } else if (typeof data.message === 'string') raw = data.message
  } else if (typeof data === 'string' && data.trim()) {
    raw = data.trim()
  }

  if (raw) return BACKEND_MESSAGES_FR[raw] || raw
  return `Erreur serveur (${status})`
}

export function createApiClient({
  baseUrl = DEFAULT_API_URL,
  getToken = () => null,
  onUnauthorized = () => {},
  fetchImpl,
} = {}) {
  const root = resolveBaseUrl(baseUrl)
  const doFetch = fetchImpl || ((...args) => fetch(...args))

  async function request(path, { method = 'GET', body, headers } = {}) {
    const url = `${root}${path.startsWith('/') ? path : `/${path}`}`
    const finalHeaders = new Headers(headers || {})
    const isForm = typeof FormData !== 'undefined' && body instanceof FormData

    if (body !== undefined && body !== null && !isForm && !finalHeaders.has('Content-Type')) {
      finalHeaders.set('Content-Type', 'application/json')
    }

    const token = getToken()
    if (token) finalHeaders.set('Authorization', `Bearer ${token}`)

    let response
    try {
      response = await doFetch(url, {
        method,
        headers: finalHeaders,
        body: body === undefined || body === null ? undefined : isForm ? body : JSON.stringify(body),
      })
    } catch (error) {
      throw new ApiError(
        'Impossible de joindre le serveur. Vérifiez que le backend est démarré.',
        { isNetwork: true, data: null },
      )
    }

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
      // Une session existante est purgée uniquement si un jeton était présent.
      // Un échec de connexion ne doit pas être présenté comme une session expirée.
      if (token) onUnauthorized()
      throw new ApiError(
        token ? 'Session expirée. Veuillez vous reconnecter.' : extractMessage(data, 401),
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
