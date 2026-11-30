import { ApiError } from '../../lib/apiClient.js'
import { createAdminApi } from '../api/adminApi.js'
import { isAdminRole } from '../lib/adminPermissions.js'

const EMPTY_STATE = Object.freeze({
  status: 'anonymous',
  admin: null,
  permissions: [],
  error: null,
})

const ERROR_MESSAGES = Object.freeze({
  expired: 'Votre session administratrice a expiré. Reconnectez-vous.',
  forbidden: 'Ce compte n’est pas autorisé à accéder à l’administration.',
  network: 'Impossible de vérifier la session. Vérifiez votre connexion puis réessayez.',
  invalid: 'La réponse du serveur est invalide. Réessayez dans un instant.',
  server: 'Le serveur n’a pas pu vérifier la session. Réessayez dans un instant.',
})

export function classifyAdminError(error) {
  if (error?.isNetwork) return 'network'
  if (error?.status === 401) return 'expired'
  if (error?.status === 403) return 'forbidden'
  if (error?.status === 502) return 'invalid'
  return 'server'
}

export function adminErrorMessage(kind) {
  return ERROR_MESSAGES[kind] || ERROR_MESSAGES.server
}

export function normalizeAdminSession(me) {
  if (!me || typeof me !== 'object' || typeof me.id !== 'string' || !me.id) {
    throw new ApiError('Réponse de session invalide.', { status: 502, data: me })
  }
  if (!isAdminRole(me.role)) {
    throw new ApiError('Ce compte n’est pas autorisé à accéder à l’administration.', {
      status: 403,
      data: me,
    })
  }
  if (me.is_active === false) {
    throw new ApiError('Ce compte administrateur est désactivé.', { status: 403, data: me })
  }

  const permissions = Array.isArray(me.permissions)
    ? [...new Set(me.permissions.filter((item) => typeof item === 'string' && item))].sort()
    : []

  return {
    admin: {
      id: me.id,
      email: typeof me.email === 'string' ? me.email : null,
      display_name: typeof me.display_name === 'string' ? me.display_name : null,
      role: me.role,
      is_active: me.is_active !== false,
      mfa_enabled: me.mfa_enabled === true,
    },
    permissions,
  }
}

/**
 * Contrôleur de session administrateur, sans React, afin de rester testable
 * avec `node --test`. Le contexte React ne fait que s'abonner à cet état.
 */
export function createAdminSessionController({ api = createAdminApi() } = {}) {
  if (!api || !api.tokenStore) {
    throw new Error('createAdminSessionController requiert api.tokenStore')
  }

  const tokenStore = api.tokenStore
  const listeners = new Set()

  let state = tokenStore.read()
    ? { status: 'loading', admin: null, permissions: [], error: null }
    : { ...EMPTY_STATE }
  let generation = 0
  let refreshPromise = null
  let started = false

  function getState() {
    return state
  }

  function emit(patch) {
    state = { ...state, ...patch }
    listeners.forEach((listener) => listener(state))
    return state
  }

  function subscribe(listener) {
    listeners.add(listener)
    return () => listeners.delete(listener)
  }

  function anonymous(error = null) {
    return emit({ ...EMPTY_STATE, error })
  }

  function expireSession() {
    generation += 1
    refreshPromise = null
    tokenStore.clear()
    anonymous({ kind: 'expired', message: ERROR_MESSAGES.expired })
  }

  api.setUnauthorizedHandler?.(expireSession)

  function hasSession() {
    if (typeof api.hasSession === 'function') return api.hasSession()
    return Boolean(tokenStore.read())
  }

  function loadSession(gen) {
    emit({ status: 'loading', error: null })

    return api
      .me()
      .then((me) => {
        if (gen !== generation) return null
        const session = normalizeAdminSession(me)
        emit({
          status: 'authenticated',
          admin: session.admin,
          permissions: session.permissions,
          error: null,
        })
        return session
      })
      .catch((error) => {
        if (gen === generation) {
          const kind = classifyAdminError(error)
          if (kind === 'expired' || kind === 'forbidden') {
            tokenStore.clear()
            anonymous({ kind, message: adminErrorMessage(kind) })
          } else {
            emit({
              status: 'error',
              admin: null,
              permissions: [],
              error: {
                kind,
                message: adminErrorMessage(kind),
                status: typeof error?.status === 'number' ? error.status : 0,
              },
            })
          }
        }
        throw error
      })
  }

  function refreshSession() {
    if (refreshPromise) return refreshPromise

    if (!hasSession()) {
      anonymous()
      return Promise.resolve(null)
    }

    const gen = generation
    const pending = loadSession(gen)
    let tracked
    tracked = pending.then(
      (value) => {
        if (refreshPromise === tracked) refreshPromise = null
        return value
      },
      (error) => {
        if (refreshPromise === tracked) refreshPromise = null
        throw error
      },
    )
    refreshPromise = tracked
    return tracked
  }

  function start() {
    if (started) {
      return refreshPromise || Promise.resolve(getState())
    }
    started = true

    if (!hasSession()) {
      anonymous()
      return Promise.resolve(getState())
    }

    // L'initialisation ne doit pas produire de rejet non géré dans un effet React.
    return refreshSession().catch(() => getState())
  }

  function login(email, password, mfaCode = null) {
    const gen = ++generation
    refreshPromise = null
    tokenStore.clear()
    anonymous()

    return api.login({ email, password, mfa_code: mfaCode }).then(
      (data) => {
        if (gen !== generation) return null
        if (data?.mfa_enrollment_required) {
          anonymous()
          const error = new Error('Configuration MFA requise avant la connexion.')
          error.code = 'mfa_enrollment_required'
          error.enrollmentToken = data.enrollment_token
          error.expiresIn = data.mfa_enrollment_expires_in
          throw error
        }
        if (data?.access_token) tokenStore.write(data.access_token)
        return loadSession(gen)
      },
      (error) => {
        if (gen === generation) {
          tokenStore.clear()
          anonymous()
        }
        throw error
      },
    )
  }

  function logout() {
    generation += 1
    refreshPromise = null
    const request = hasSession() ? api.logout().catch(() => null) : Promise.resolve(null)

    return request.then(() => {
      tokenStore.clear()
      anonymous()
      return getState()
    })
  }

  return {
    api,
    getState,
    subscribe,
    start,
    login,
    logout,
    refreshSession,
    expireSession,
  }
}
