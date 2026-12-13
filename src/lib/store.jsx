import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { applyDemoClose } from './demoClose.js'
import { applyDemoCatalogueAction } from './demoCatalogue.js'
import {
  WEEK,
  balances as seedBalances,
  business as seedBusiness,
  notifications as seedNotifications,
  previousClose,
  previousWeeks,
  seedCredits,
  seedCategories,
  seedProducts,
  seedTransactions,
  user as seedUser,
} from '../data/demo.js'
import {
  aiApi,
  assistantApi,
  authApi,
  catalogApi,
  clearToken,
  customersApi,
  financialAccountsApi,
  hasSession,
  readToken,
  notificationsApi,
  receivablesApi,
  reconciliationApi,
  reportsApi,
  salesApi,
  setUnauthorizedHandler,
  transactionsApi,
  whatsappApi,
  writeToken,
} from './api.js'
import {
  adaptCategory,
  adaptClose,
  adaptFinancialAccount,
  adaptNotification,
  adaptProduct,
  adaptReceivable,
  adaptSale,
  adaptTransaction,
  initials,
  resolveLiveIdentity,
} from './adapters.js'
import { stripQuantityForUpdate } from './productPayload.js'
import {
  applyBackendWeeklyTotals,
  dailySeriesForRange,
  isoDate,
  monthBounds,
  parseIso,
  percentDelta,
  shiftWeek,
  statsForRange,
  transactionsPartial as hasPartialTransactions,
  weekBounds,
} from './metrics.js'

const StoreContext = createContext(null)
const STORAGE_KEY = 'bizsense.reglages.v1'
const MODE_KEY = 'bizsense.mode'

export const WEEKS = [
  { key: WEEK.start, start: WEEK.start, end: WEEK.end, label: 'Semaine 46', current: true },
  ...previousWeeks.map((w, i) => ({
    key: w.start,
    start: w.start,
    end: w.end,
    label: `Semaine ${45 - i}`,
    current: false,
    sales: w.sales,
    expenses: w.expenses,
  })),
]

const EMPTY_LIVE = {
  status: 'idle',
  error: null,
  transactions: [],
  sales: [],
  products: [],
  categories: [],
  financialAccounts: [],
  receivables: [],
  closes: [],
  analyses: [],
  notifications: [],
  weeklySummary: null,
  whatsappStatus: null,
  financeError: null,
  loadedAt: null,
}

/** Clé d'idempotence côté navigateur, sans dépendance à un polyfill. */
function idempotencyKey() {
  try {
    if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
      return crypto.randomUUID()
    }
  } catch {
    /* contexte non sécurisé : repli ci-dessous */
  }
  return `web-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`
}

function readStored() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

function readMode() {
  try {
    const raw = localStorage.getItem(MODE_KEY)
    return raw === 'demo' ? 'demo' : 'live'
  } catch {
    return 'live'
  }
}

function persistMode(mode) {
  try {
    localStorage.setItem(MODE_KEY, mode)
  } catch {
    /* stockage indisponible */
  }
}

const stored = readStored()

const demoInitialState = {
  business: { ...seedBusiness, ...(stored?.business || {}) },
  user: seedUser,
  transactions: seedTransactions,
  credits: seedCredits,
  products: seedProducts,
  categories: seedCategories,
  balances: seedBalances,
  notifications: seedNotifications,
  weekKey: WEEK.start,
  settings: {
    weeklySummaries: true,
    overdueAlerts: true,
    reconciliationReminders: true,
    ...(stored?.settings || {}),
  },
  lastSaved: '15 nov. 08:42',
  lastClose: previousClose,
}

function nowLabel() {
  const d = new Date()
  const hh = String(d.getHours()).padStart(2, '0')
  const mm = String(d.getMinutes()).padStart(2, '0')
  return `15 nov. ${hh}:${mm}`
}

function clockLabel(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })
}

export function appReducer(state, action) {
  const catalogueState = applyDemoCatalogueAction(state, action)
  if (catalogueState) return catalogueState
  switch (action.type) {
    case 'add-transaction': {
      const tx = action.payload
      const next = {
        ...state,
        transactions: [tx, ...state.transactions],
        lastSaved: nowLabel(),
      }

      if (tx.type === 'transfer') {
        // Un transfert interne déplace de l'argent entre deux comptes :
        // le total de trésorerie ne bouge pas.
        const from = tx.transferFrom
        const to = tx.transferTo
        const balances = { ...state.balances }
        if (from in balances && to in balances) {
          balances[from] -= tx.amount
          balances[to] += tx.amount
          next.balances = balances
        }
      }

      if (
        tx.type === 'sale' ||
        tx.type === 'expense' ||
        tx.type === 'repayment' ||
        tx.type === 'contribution' ||
        tx.type === 'withdrawal'
      ) {
        const sign = tx.type === 'expense' || tx.type === 'withdrawal' ? -1 : 1
        const balances = { ...state.balances }
        if (tx.method === 'cash') balances.cash += sign * tx.amount
        if (tx.method === 'tmoney') balances.tmoney += sign * tx.amount
        if (tx.method === 'flooz') balances.flooz += sign * tx.amount
        next.balances = balances
      }

      if (tx.type === 'credit' && tx.customer) {
        const credit = {
          id: `cr-${Date.now()}`,
          name: tx.customer,
          phone: tx.phone || '·',
          neighborhood: state.business.neighborhood,
          balance: tx.amount,
          dueDate: tx.dueDate || tx.date,
          status: 'upcoming',
          reminded: false,
          activity: [{ date: tx.date, label: tx.description, amount: tx.amount }],
        }
        next.credits = [credit, ...state.credits]
      }

      return next
    }

    case 'record-repayment': {
      const { creditId, amount, method, date, time } = action.payload
      const credit = state.credits.find((c) => c.id === creditId)
      if (!credit) return state

      const balances = { ...state.balances }
      if (method === 'cash') balances.cash += amount
      if (method === 'tmoney') balances.tmoney += amount
      if (method === 'flooz') balances.flooz += amount

      const remaining = Math.max(0, credit.balance - amount)
      const tx = {
        id: `tx-${Date.now()}`,
        date,
        time,
        description: `Remboursement · ${credit.name.split(' ')[0]}`,
        type: 'repayment',
        method,
        amount,
        status: 'recorded',
      }

      return {
        ...state,
        balances,
        transactions: [tx, ...state.transactions],
        credits: state.credits
          .map((c) =>
            c.id === creditId
              ? {
                  ...c,
                  balance: remaining,
                  status: remaining === 0 ? 'settled' : c.status,
                  activity: [{ date, label: 'Remboursement', amount: -amount }, ...c.activity],
                }
              : c,
          )
          .filter((c) => c.balance > 0),
        lastSaved: nowLabel(),
      }
    }

    case 'remind': {
      return {
        ...state,
        credits: state.credits.map((c) => (c.id === action.payload ? { ...c, reminded: true } : c)),
      }
    }

    case 'save-settings': {
      return {
        ...state,
        business: { ...state.business, ...action.payload.business },
        settings: { ...state.settings, ...action.payload.settings },
        lastSaved: nowLabel(),
      }
    }

    case 'save-local-settings': {
      return {
        ...state,
        settings: { ...state.settings, ...action.payload },
        lastSaved: nowLabel(),
      }
    }

    case 'set-week':
      return { ...state, weekKey: action.payload }

    case 'confirm-close':
      return applyDemoClose(state, action.payload, nowLabel())

    case 'touch':
      return { ...state, lastSaved: nowLabel() }

    case 'read-notifications':
      return { ...state, notifications: [] }

    default:
      return state
  }
}

export function StoreProvider({ children }) {
  const [mode, setMode] = useState(readMode)
  const [auth, setAuth] = useState(() =>
    readToken()
      ? { status: 'loading', user: null, businessIds: [] }
      : { status: 'anonymous', user: null, businessIds: [] },
  )
  const [authMessage, setAuthMessage] = useState(null)
  const [live, setLive] = useState(EMPTY_LIVE)
  const [app, setApp] = useState(demoInitialState)
  const [toasts, setToasts] = useState([])

  const timers = useRef(new Map())
  const bootstrapped = useRef(false)
  const authRef = useRef(auth)
  const modeRef = useRef(mode)

  authRef.current = auth
  modeRef.current = mode

  const isLive = mode === 'live'
  const isAuthenticated = auth.status === 'authenticated'

  const notify = useCallback((title, text) => {
    const id = `t-${Date.now()}-${Math.random().toString(16).slice(2, 6)}`
    setToasts((list) => [...list.slice(-2), { id, title, text }])
    const timer = setTimeout(() => {
      setToasts((list) => list.filter((t) => t.id !== id))
      timers.current.delete(id)
    }, 4200)
    timers.current.set(id, timer)
  }, [])

  const dismissToast = useCallback((id) => {
    setToasts((list) => list.filter((t) => t.id !== id))
    const timer = timers.current.get(id)
    if (timer) {
      clearTimeout(timer)
      timers.current.delete(id)
    }
  }, [])

  useEffect(() => {
    const map = timers.current
    return () => {
      map.forEach((t) => clearTimeout(t))
      map.clear()
    }
  }, [])

  // Fin de session : jeton retiré, retour à l'écran de connexion.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      writeToken(null)
      setAuth({ status: 'anonymous', user: null, businessIds: [] })
      setAuthMessage('Votre session a expiré. Reconnectez-vous pour continuer.')
      setLive(EMPTY_LIVE)
      setMode('live')
      persistMode('live')
    })
  }, [])

  // Les réglages de démonstration ne doivent jamais être confondus avec des données réelles.
  useEffect(() => {
    if (mode !== 'demo') return
    try {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ business: app.business, settings: app.settings }),
      )
    } catch {
      /* stockage indisponible : la démo reste fonctionnelle */
    }
  }, [mode, app.business, app.settings])

  const refresh = useCallback(async (explicitBusinessId) => {
    const businessId = explicitBusinessId ?? authRef.current.businessIds[0]
    setLive((prev) => ({ ...prev, status: 'loading', error: null }))
    try {
      const [transactions, sales, products, categories] = await Promise.all([
        transactionsApi.list(businessId),
        salesApi.list(businessId),
        catalogApi.listProducts(businessId),
        catalogApi.listCategories(businessId),
      ])
      // Les données financières complètent le tableau de bord sans le rendre
      // dépendant : un rôle sans accès finance conserve les ventes et le catalogue.
      const [accountsResult, receivablesResult, closesResult, analysesResult, whatsappResult, notificationsResult] =
        await Promise.allSettled([
          financialAccountsApi.list(businessId),
          receivablesApi.list(businessId),
          reconciliationApi.list(businessId),
          aiApi.list(businessId),
          whatsappApi.status(),
          notificationsApi.list({ limit: 50 }),
        ])
      const financeError =
        [accountsResult, receivablesResult, closesResult].find((r) => r.status === 'rejected')
          ?.reason?.message || null
      setLive({
        status: 'ready',
        error: null,
        transactions: (transactions || []).map(adaptTransaction),
        sales: (sales || []).map(adaptSale),
        products: (products || []).map(adaptProduct),
        categories: (categories || []).map(adaptCategory),
        financialAccounts:
          accountsResult.status === 'fulfilled'
            ? (accountsResult.value || []).map(adaptFinancialAccount)
            : [],
        receivables:
          receivablesResult.status === 'fulfilled'
            ? (receivablesResult.value || []).map(adaptReceivable)
            : [],
        closes:
          closesResult.status === 'fulfilled'
            ? (closesResult.value || []).map(adaptClose)
            : [],
        analyses: analysesResult.status === 'fulfilled' ? analysesResult.value || [] : [],
        whatsappStatus:
          whatsappResult.status === 'fulfilled' ? whatsappResult.value || null : null,
        notifications:
          notificationsResult.status === 'fulfilled'
            ? (notificationsResult.value?.items || []).map(adaptNotification)
            : [],
        financeError,
        loadedAt: new Date().toISOString(),
      })
      return { ok: true }
    } catch (error) {
      if (error.status === 401) return { ok: false, error }
      setLive((prev) => ({
        ...prev,
        status: 'error',
        error: error.message || 'Impossible de charger les informations de votre commerce.',
      }))
      return { ok: false, error }
    }
  }, [])

  const applySession = useCallback((me, { switchToLive = true } = {}) => {
    // L6-9 : conserver tels quels les éventuels objet commerce / adhésions
    // exposés par le backend (absents sur l'ancien contrat `/me`) pour
    // dériver nom du commerce et rôle sans les inventer.
    setAuth({
      status: 'authenticated',
      user: me.user,
      businessIds: me.business_ids,
      business: me.business || me.current_business || null,
      businesses: Array.isArray(me.businesses) ? me.businesses : null,
      memberships: me.memberships || me.business_memberships || null,
      yourRole: me.your_role || me.membership?.role || me.business_role || null,
      businessName: me.business_name || null,
    })
    setAuthMessage(null)
    // Au rechargement, le mode démonstration choisi par l'utilisateur est conservé.
    // Une connexion explicite, elle, bascule toujours vers les données réelles.
    if (switchToLive) {
      setMode('live')
      persistMode('live')
    }
  }, [])

  const loadSession = useCallback(async () => {
    try {
      const me = await authApi.me()
      if (!me.user.is_verified && !me.user.phone_verified) {
        writeToken(null)
        // En mode cookie, le jeton n'est plus effaçable par JavaScript :
        // révoquer la session côté serveur pour ne pas la laisser active.
        authApi.logout().catch(() => {})
        setAuth({ status: 'anonymous', user: null, businessIds: [] })
        setAuthMessage(
          'Ce compte n’est pas encore vérifié. Saisissez le code reçu par e-mail ou par WhatsApp, ou demandez un nouvel envoi.',
        )
        return
      }
      applySession(me, { switchToLive: false })
      await refresh(me.business_ids[0])
    } catch (error) {
      if (error.status !== 401) {
        setAuth({ status: 'anonymous', user: null, businessIds: [] })
        setAuthMessage(
          error.isNetwork
            ? 'Impossible de joindre BizSense. Vérifiez votre connexion puis réessayez.'
            : error.message,
        )
      }
    }
  }, [applySession, refresh])

  useEffect(() => {
    if (bootstrapped.current) return
    bootstrapped.current = true
    if (hasSession() || readToken()) loadSession()
  }, [loadSession])

  const login = useCallback(
    async (email, password) => {
      const token = await authApi.login({ email, password })
      writeToken(token.access_token)
      try {
        const me = await authApi.me()
        if (!me.user.is_verified && !me.user.phone_verified) {
          writeToken(null)
          authApi.logout().catch(() => {})
          const err = new Error(
            'Votre compte n’est pas encore vérifié. Saisissez votre code de vérification ou demandez un nouvel envoi.',
          )
          err.code = 'verification_required'
          err.email = email
          throw err
        }
        applySession(me)
        await refresh(me.business_ids[0])
        return me
      } catch (error) {
        writeToken(null)
        throw error
      }
    },
    [applySession, refresh],
  )

  // Adopte une session déjà prouvée (ex. inscription vérifiée par code WhatsApp)
  // sans redemander un second code à l'utilisateur.
  const adoptSession = useCallback(
    async (token) => {
      if (token !== undefined) writeToken(token)
      try {
        const me = await authApi.me()
        if (!me.user.is_verified && !me.user.phone_verified) {
          writeToken(null)
          authApi.logout().catch(() => {})
          const error = new Error('Compte non vérifié.')
          error.code = 'verification_required'
          throw error
        }
        applySession(me)
        await refresh(me.business_ids[0])
        return me
      } catch (error) {
        if (token !== undefined && error.code !== 'verification_required') writeToken(null)
        throw error
      }
    },
    [applySession, refresh],
  )

  const register = useCallback(
    async (payload) => {
      const created = await authApi.register(payload)
      // Le backend peut renvoyer un jeton de vérification en développement.
      if (created?.verification_token) {
        await authApi.verify(created.verification_token)
        return adoptSession(created.access_token)
      }
      if (created?.verification_required) {
        if (created?.phone_verification_required) {
          // Inscription sans e-mail : la preuve se fait sur WhatsApp. Le jeton
          // reste en mémoire pour demander le code, puis il est adopté.
          writeToken(created.access_token)
          const err = new Error(
            'Compte créé. Saisissez le code reçu sur WhatsApp pour activer votre espace.',
          )
          err.code = 'phone_verification_required'
          err.phone = payload.phone_number
          err.accessToken = created.access_token
          throw err
        }
        const canRequestOtp = Boolean(created?.user?.id)
        if (canRequestOtp) {
          // Conserver la session temporaire en mémoire/cookie pour permettre
          // la vérification par OTP e-mail (/api/auth/verification/*) tout en
          // maintenant l'écran d'activation tant que le compte n'est pas vérifié.
          writeToken(created.access_token)
        } else {
          writeToken(null)
          authApi.logout().catch(() => {})
        }
        setAuth({ status: 'anonymous', user: null, businessIds: [] })
        const message =
          created?.message ||
          'Compte créé. Vérifiez votre e-mail pour activer votre compte, puis connectez-vous.'
        setAuthMessage(message)
        const err = new Error(message)
        err.code = 'verification_required'
        err.email = payload.email
        err.canRequestOtp = canRequestOtp
        throw err
      }
      return adoptSession(created.access_token)
    },
    [adoptSession],
  )

  const loginWithOtp = useCallback(
    async (phoneNumber, code) => {
      const session = await authApi.verifyLoginCode(phoneNumber, code)
      writeToken(session.access_token)
      applySession(session)
      await refresh(session.business_ids?.[0])
      return session
    },
    [applySession, refresh],
  )

  // Le backend échange le code Google et renvoie une session BizSense classique.
  // En mode cookie, `access_token` est nul : le cookie HttpOnly suffit.
  const loginWithGoogle = useCallback(
    async ({ code, codeVerifier, redirectUri, acceptTerms = true }) => {
      const session = await authApi.googleLogin({
        code,
        code_verifier: codeVerifier,
        redirect_uri: redirectUri,
        accept_terms: Boolean(acceptTerms),
      })
      if (session?.created) {
        notify(
          'Compte créé avec Google',
          'Votre espace est prêt. Complétez le nom de votre commerce dans Paramètres.',
        )
      }
      return adoptSession(session?.access_token ?? null)
    },
    [adoptSession, notify],
  )

  const logout = useCallback(() => {
    // Lancer la révocation avant effacer le token local ; ne pas bloquer l’UI.
    authApi.logout().catch(() => {})
    clearToken()
    setAuth({ status: 'anonymous', user: null, businessIds: [] })
    setAuthMessage(null)
    setLive(EMPTY_LIVE)
    setMode('live')
    persistMode('live')
    notify('Déconnecté', 'Vous êtes déconnecté de votre commerce.')
  }, [notify])

  const enterDemo = useCallback(() => {
    setMode('demo')
    persistMode('demo')
  }, [])

  const enterLive = useCallback(() => {
    setMode('live')
    persistMode('live')
    if ((hasSession() || readToken()) && authRef.current.status !== 'authenticated') loadSession()
  }, [loadSession])

  const dispatchAction = useCallback(
    (action) => {
      if (modeRef.current === 'live') {
        if (action.type === 'set-week') {
          setApp((prev) => ({ ...prev, weekKey: action.payload }))
          return
        }
        notify(
          'Action indisponible',
          'Cette action ne modifie pas vos données. Utilisez l’assistant ou ajoutez l’opération depuis le formulaire.',
        )
        return
      }
      setApp((prev) => appReducer(prev, action))
    },
    [notify],
  )

  const businessId = useCallback(() => authRef.current.businessIds[0], [])

  const refreshCurrent = useCallback(() => refresh(businessId()), [businessId, refresh])

  /* En mode réel, la semaine sélectionnée peut être antérieure à la semaine
     courante : on charge ses opérations (et celles de la semaine précédente
     pour les écarts) depuis l'API, puis on les fusionne au registre déjà
     chargé. Sans cela, seules les 200 dernières opérations seraient filtrées. */
  useEffect(() => {
    if (mode !== 'live') return undefined
    const businessId = auth.businessIds?.[0]
    if (!businessId) return undefined
    const currentBounds = weekBounds(new Date())
    const knownStarts = Array.from({ length: 8 }, (_, i) => shiftWeek(currentBounds, -i).start)
    const weeksAgo = knownStarts.includes(app.weekKey)
      ? Math.round((parseIso(currentBounds.start).getTime() - parseIso(app.weekKey).getTime()) / (7 * 86400000))
      : 0
    const selected = shiftWeek(currentBounds, -weeksAgo)
    const previous = shiftWeek(selected, -1)
    let cancelled = false
    ;(async () => {
      try {
        const [selectedRows, previousRows] = await Promise.all([
          transactionsApi.list(businessId, { from: selected.start, to: selected.end, limit: 500 }),
          transactionsApi.list(businessId, { from: previous.start, to: previous.end, limit: 500 }),
        ])
        if (cancelled) return
        const incoming = [...(selectedRows || []), ...(previousRows || [])].map(adaptTransaction)
        if (!incoming.length) return
        setLive((prev) => {
          const byId = new Map(prev.transactions.map((tx) => [tx.id, tx]))
          incoming.forEach((tx) => byId.set(tx.id, tx))
          const merged = [...byId.values()].sort((a, b) =>
            `${b.date}${b.time || ''}`.localeCompare(`${a.date}${a.time || ''}`),
          )
          return { ...prev, transactions: merged }
        })
      } catch (error) {
        if (!cancelled) {
          notify(
            'Période indisponible',
            error?.message || 'Impossible de charger les opérations de cette semaine.',
          )
        }
      }
    })()
    return () => {
      cancelled = true
    }
  }, [mode, app.weekKey, auth, notify])

  /* ------------------------------- Mutations ------------------------------- */

  const createProduct = useCallback(
    async (payload) => {
      if (modeRef.current !== 'live') {
        const product = {
          id: `local-${Date.now()}`,
          name: payload.name,
          categoryId: payload.category_id || null,
          unit: payload.unit,
          purchasePrice: payload.purchase_price ?? null,
          salePrice: payload.sale_price ?? null,
          imageUrl: payload.image_url || null,
          trackStock: Boolean(payload.track_stock),
          quantity: payload.initial_quantity ?? 0,
          isActive: true,
        }
        dispatchAction({ type: 'demo-add-product', payload: product })
        return product
      }
      await catalogApi.createProduct(businessId(), payload)
      await refreshCurrent()
    },
    [businessId, refreshCurrent],
  )

  const updateProduct = useCallback(
    async (id, payload) => {
      if (modeRef.current !== 'live') {
        const patch = {}
        if ('name' in payload) patch.name = payload.name
        if ('category_id' in payload) patch.categoryId = payload.category_id
        if ('unit' in payload) patch.unit = payload.unit
        if ('purchase_price' in payload) patch.purchasePrice = payload.purchase_price
        if ('sale_price' in payload) patch.salePrice = payload.sale_price
        if ('image_url' in payload) patch.imageUrl = payload.image_url
        if ('track_stock' in payload) patch.trackStock = payload.track_stock
        if ('quantity' in payload) patch.quantity = payload.quantity
        if ('is_active' in payload) patch.isActive = payload.is_active
        dispatchAction({ type: 'demo-update-product', payload: { id, patch } })
        return
      }
      // L6 produits : un PATCH ne transporte jamais `quantity` (rejetée par
      // le backend) ; `track_stock` reste accepté.
      await catalogApi.updateProduct(businessId(), id, stripQuantityForUpdate(payload))
      await refreshCurrent()
    },
    [businessId, refreshCurrent],
  )

  const toggleProduct = useCallback(
    async (id, isActive) => {
      if (modeRef.current !== 'live') {
        dispatchAction({ type: 'demo-update-product', payload: { id, patch: { isActive } } })
        return
      }
      await catalogApi.updateProduct(businessId(), id, { is_active: isActive })
      await refreshCurrent()
    },
    [businessId, refreshCurrent],
  )

  const createCategory = useCallback(
    async (name) => {
      if (modeRef.current !== 'live') {
        const category = { id: `local-cat-${Date.now()}`, name, isActive: true }
        dispatchAction({ type: 'demo-add-category', payload: category })
        return category
      }
      await catalogApi.createCategory(businessId(), { name })
      await refreshCurrent()
    },
    [businessId, refreshCurrent],
  )

  const renameCategory = useCallback(
    async (id, name) => {
      if (modeRef.current !== 'live') {
        dispatchAction({ type: 'demo-rename-category', payload: { id, name } })
        return
      }
      await catalogApi.updateCategory(businessId(), id, { name })
      await refreshCurrent()
    },
    [businessId, refreshCurrent],
  )

  const deleteCategory = useCallback(
    async (id) => {
      if (modeRef.current !== 'live') {
        dispatchAction({ type: 'demo-delete-category', payload: { id } })
        return
      }
      await catalogApi.deleteCategory(businessId(), id)
      await refreshCurrent()
    },
    [businessId, refreshCurrent],
  )

  const confirmSale = useCallback(
    async (id) => {
      await salesApi.confirm(businessId(), id, null)
      await refreshCurrent()
    },
    [businessId, refreshCurrent],
  )

  const cancelSale = useCallback(
    async (id) => {
      await salesApi.cancel(businessId(), id)
      await refreshCurrent()
    },
    [businessId, refreshCurrent],
  )

  const createFinancialAccount = useCallback(
    async (payload) => {
      const account = await financialAccountsApi.create(businessId(), payload)
      await refreshCurrent()
      return account
    },
    [businessId, refreshCurrent],
  )

  const repayReceivable = useCallback(
    async (receivableId, payload) => {
      const result = await receivablesApi.repay(
        businessId(),
        receivableId,
        payload,
        idempotencyKey(),
      )
      await refreshCurrent()
      return result
    },
    [businessId, refreshCurrent],
  )

  const closeAccount = useCallback(
    async (payload) => {
      const close = await reconciliationApi.close(businessId(), payload, idempotencyKey())
      await refreshCurrent()
      return close
    },
    [businessId, refreshCurrent],
  )

  const createTransaction = useCallback(
    async (payload) => {
      const created = await transactionsApi.create(businessId(), payload, idempotencyKey())
      await refreshCurrent()
      return created
    },
    [businessId, refreshCurrent],
  )

  const createCreditSale = useCallback(
    async ({ customerName, amount, dueDate, description }) => {
      const currentBusinessId = businessId()
      const normalized = customerName.trim().toLowerCase().replace(/\s+/g, ' ')
      const findCustomer = (rows) =>
        (rows || []).find(
          (customer) =>
            (customer.name || '').trim().toLowerCase().replace(/\s+/g, ' ') === normalized,
        )

      let customer = findCustomer(
        await customersApi.search(currentBusinessId, customerName),
      )
      if (!customer) {
        try {
          customer = await customersApi.create(currentBusinessId, {
            name: customerName.trim(),
          })
        } catch (error) {
          // Un autre onglet a pu créer le même client entre-temps.
          if (error.status !== 409) throw error
          customer = findCustomer(
            await customersApi.search(currentBusinessId, customerName),
          )
          if (!customer) throw error
        }
      }

      const sale = await salesApi.create(currentBusinessId, {
        customer_id: customer.id,
        sale_date: new Date().toISOString(),
        due_date: new Date(`${dueDate}T12:00:00`).toISOString(),
        lines: [
          {
            description: description.trim(),
            quantity: 1,
            unit_price: amount,
          },
        ],
        amount_paid: 0,
        currency: 'XOF',
        source_channel: 'web',
      })
      await salesApi.confirm(currentBusinessId, sale.id, null)
      await refreshCurrent()
      return sale
    },
    [businessId, refreshCurrent],
  )

  const correctTransaction = useCallback(
    async (id, payload) => {
      const updated = await transactionsApi.correct(businessId(), id, payload)
      await refreshCurrent()
      return updated
    },
    [businessId, refreshCurrent],
  )

  const cancelTransaction = useCallback(
    async (id, payload) => {
      const updated = await transactionsApi.cancel(businessId(), id, payload)
      await refreshCurrent()
      return updated
    },
    [businessId, refreshCurrent],
  )

  const runAnalysis = useCallback(
    async (closeId) => {
      const analysis = await aiApi.explain(businessId(), closeId, idempotencyKey())
      await refreshCurrent()
      return analysis
    },
    [businessId, refreshCurrent],
  )

  const fetchWeeklySummary = useCallback(
    async (weekStart) => {
      const summary = await reportsApi.weeklySummary(businessId(), weekStart)
      setLive((prev) => ({ ...prev, weeklySummary: summary }))
      return summary
    },
    [businessId],
  )

  const refreshNotifications = useCallback(async () => {
    if (!isLive) return { ok: true }
    try {
      const result = await notificationsApi.list({ limit: 50 })
      setLive((prev) => ({
        ...prev,
        notifications: (result?.items || []).map(adaptNotification),
      }))
      return { ok: true, unreadCount: result?.unread_count ?? 0 }
    } catch (error) {
      return { ok: false, error }
    }
  }, [isLive])

  const markNotificationRead = useCallback(
    async (id) => {
      if (!isLive) {
        dispatchAction({ type: 'read-notifications' })
        return { ok: true }
      }
      try {
        await notificationsApi.markRead(id)
        setLive((prev) => ({
          ...prev,
          notifications: (prev.notifications || []).map((item) =>
            item.id === id ? { ...item, status: 'read', read: true } : item,
          ),
        }))
        return { ok: true }
      } catch (error) {
        return { ok: false, error }
      }
    },
    [isLive],
  )

  const markAllNotificationsRead = useCallback(async () => {
    if (!isLive) {
      dispatchAction({ type: 'read-notifications' })
      return { ok: true }
    }
    try {
      await notificationsApi.markAllRead()
      setLive((prev) => ({
        ...prev,
        notifications: (prev.notifications || []).map((item) => ({
          ...item,
          status: 'read',
          read: true,
        })),
      }))
      return { ok: true }
    } catch (error) {
      return { ok: false, error }
    }
  }, [isLive])

  const sendAssistantMessage = useCallback(
    async (text, idempotencyKey) => {
      // Véritable assistant web (même moteur que WhatsApp) : le commerce est
      // résolu côté serveur depuis la session. L'ancien endpoint /simulate
      // répondait 404 hors mode simulé et présentait une simulation comme un
      // assistant réel.
      // L6-5 : la clé d'idempotence du brouillon (fournie par l'appelant,
      // conservée entre réessais) évite une seconde opération si la réponse
      // est perdue puis renvoyée avec la même clé.
      const result = idempotencyKey
        ? await assistantApi.textTurn({ text }, idempotencyKey)
        : await assistantApi.textTurn({ text })
      await refreshCurrent()
      const reply = typeof result?.reply === 'string' ? result.reply : ''
      return {
        outbound_messages: reply ? [{ body_text: reply }] : [],
        state: result?.state,
        reply,
        conversation_id: result?.conversation_id || null,
        pending_confirmation_id: result?.pending_confirmation_id || null,
        pending_kind: result?.pending_kind || null,
        requires_confirmation: Boolean(result?.requires_confirmation),
        requires_clarification: Boolean(result?.requires_clarification),
      }
    },
    [refreshCurrent],
  )

  const saveLocalPreferences = useCallback(
    (settings) => {
      setApp((prev) => appReducer(prev, { type: 'save-local-settings', payload: settings }))
    },
    [],
  )

  /* ------------------------------ Valeurs dérivées ------------------------------ */

  const liveWeeks = useMemo(() => {
    const bounds = weekBounds(new Date())
    return Array.from({ length: 8 }, (_, i) => {
      const shifted = shiftWeek(bounds, -i)
      return {
        key: shifted.start,
        start: shifted.start,
        end: shifted.end,
        label: i === 0 ? 'Semaine en cours' : i === 1 ? 'Semaine dernière' : `Il y a ${i} semaines`,
        current: i === 0,
      }
    })
  }, [])

  const liveWeek = liveWeeks[0]

  const demoWeek = WEEKS.find((w) => w.key === app.weekKey) || WEEKS[0]
  const selectedLiveWeek = liveWeeks.find((w) => w.key === app.weekKey) || liveWeek
  const week = isLive ? selectedLiveWeek : demoWeek
  const weeks = isLive ? liveWeeks : WEEKS

  // L6-9 : nom du commerce et rôle lus sur le payload backend quand il les
  // expose (objet business / adhésion), sinon replis neutres — jamais le
  // préfixe de l'e-mail comme nom de commerce, jamais « Propriétaire »
  // fabriqué pour un collaborateur.
  const identity = resolveLiveIdentity({
    user: auth.user,
    business: auth.business,
    businesses: auth.businesses,
    memberships: auth.memberships,
    yourRole: auth.yourRole,
    business_name: auth.businessName,
    businessId: auth.businessIds?.[0],
  })
  const liveBusiness = identity.business || {}

  const business = isLive
    ? {
        name: identity.businessName,
        type: liveBusiness.sector || liveBusiness.type || 'Non renseigné',
        city: liveBusiness.city || 'Non renseigné',
        neighborhood: liveBusiness.neighborhood || 'Non renseigné',
        phone: auth.user?.phone_number || 'Non renseigné',
        currency: liveBusiness.currency || 'FCFA (XOF)',
        language: 'Français',
        timezone: liveBusiness.timezone || 'Africa/Lomé',
        workspace: 'Espace boutique',
      }
    : app.business

  const user = isLive
    ? {
        name: identity.userName,
        greetingName: identity.greetingName,
        role: identity.roleLabel,
        initials: initials(identity.userName),
        email: auth.user?.email || null,
      }
    : seedUser

  const transactions = isLive ? live.transactions : app.transactions
  const credits = isLive
    ? live.receivables.filter((receivable) => receivable.balance > 0)
    : app.credits
  const financialAccounts = isLive ? live.financialAccounts : []
  const closes = isLive ? live.closes : []

  // Les soldes réels proviennent uniquement des comptes financiers du backend.
  // Aucun compte initialisé → aucun solde affiché, jamais un zéro inventé.
  const liveCash = financialAccounts
    .filter((account) => account.accountType === 'cash')
    .reduce((total, account) => total + account.theoreticalBalance, 0)
  const liveMobile = financialAccounts
    .filter((account) => account.accountType === 'mobile_money')
    .reduce((total, account) => total + account.theoreticalBalance, 0)
  const balances = isLive
    ? financialAccounts.length
      ? { cash: liveCash, tmoney: liveMobile, flooz: 0 }
      : null
    : app.balances

  const capabilities = {
    balances: isLive ? financialAccounts.length > 0 : true,
    credits: true,
    reconciliation: true,
    catalogue: isLive,
    assistant: true,
    reports: true,
  }

  const pendingSales = isLive
    ? live.sales.filter((sale) => sale.status === 'pending_confirmation')
    : []

  const today = isoDate(new Date())
  const todayStats = statsForRange(transactions, today, today)

  const value = {
    // mode & session
    mode,
    isLive,
    isAuthenticated,
    auth,
    authMessage,
    login,
    loginWithOtp,
    loginWithGoogle,
    adoptSession,
    register,
    logout,
    enterDemo,
    enterLive,

    // données
    business,
    businessId: auth.businessIds?.[0] || null,
    user,
    transactions,
    credits,
    balances,
    financialAccounts,
    closes,
    analyses: isLive ? live.analyses : [],
    weeklySummary: isLive ? live.weeklySummary : null,
    whatsappStatus: isLive ? live.whatsappStatus : null,
    financeError: isLive ? live.financeError : null,
    notifications: isLive ? live.notifications : app.notifications,
    unreadNotifications: isLive
      ? (live.notifications || []).filter((item) => item.status === 'unread' || item.read === false).length
      : (app.notifications || []).length,
    sales: isLive ? live.sales : [],
    // Toutes les créances (soldées incluses) pour le taux de recouvrement ;
    // `credits` reste l'encours actif consommé par les vues existantes.
    creditsAll: isLive ? live.receivables : app.credits,
    pendingSales,
    products: isLive ? live.products : app.products || [],
    categories: isLive ? live.categories : app.categories || [],
    todayStats,

    // chargement
    dataStatus: live.status,
    // L6-4 : seuil de pagination backend atteint — les lignes (et les totaux
    // purement locaux) peuvent être incomplets.
    transactionsPartial: isLive ? hasPartialTransactions(live.transactions) : false,
    dataError: live.error,
    loadedAt: live.loadedAt,
    refresh: refreshCurrent,

    // période
    week,
    weeks,
    isCurrentWeek: week.current,

    // réglages locaux
    settings: app.settings,
    lastSaved: isLive ? clockLabel(live.loadedAt) : app.lastSaved,
    lastClose: isLive ? null : app.lastClose,
    saveLocalPreferences,

    // actions
    dispatch: dispatchAction,
    notify,
    toasts,
    dismissToast,
    createProduct,
    updateProduct,
    toggleProduct,
    createCategory,
    renameCategory,
    deleteCategory,
    confirmSale,
    cancelSale,
    createFinancialAccount,
    repayReceivable,
    closeAccount,
    createTransaction,
    createCreditSale,
    correctTransaction,
    cancelTransaction,
    runAnalysis,
    fetchWeeklySummary,
    refreshNotifications,
    markNotificationRead,
    markAllNotificationsRead,
    sendAssistantMessage,
    capabilities,
  }

  return <StoreContext.Provider value={value}>{children}</StoreContext.Provider>
}

export function useStore() {
  const ctx = useContext(StoreContext)
  if (!ctx) throw new Error('useStore doit être utilisé dans StoreProvider')
  return ctx
}

/* ---------------- Sélecteurs ---------------- */

export function availableBalance(state) {
  if (!state.balances) return null
  return state.balances.cash + state.balances.tmoney + state.balances.flooz
}

export function mobileMoney(state) {
  if (!state.balances) return null
  return state.balances.tmoney + state.balances.flooz
}

/** Totaux de la période affichée, calculés depuis le registre. */
export function weekStats(state) {
  const week = state.week

  if (state.mode === 'demo' && !week.current) {
    const sales = week.sales
    const expenses = week.expenses
    return {
      sales,
      expenses,
      net: sales - expenses,
      repayments: 0,
      creditSales: 0,
      moneyIn: sales,
      moneyOut: expenses,
      count: null,
      salesCount: null,
      expensesCount: null,
      repaymentCount: null,
      salesDelta: week.salesDelta ?? 0,
      expensesDelta: week.expensesDelta ?? 0,
      totalsSource: 'local',
      partial: false,
      archived: true,
    }
  }

  const localCurrent = statsForRange(state.transactions, week.start, week.end)

  // En démonstration, la semaine précédente provient des totaux archivés de demo.js
  // (le registre de démonstration ne contient qu'une semaine).
  if (state.mode === 'demo') {
    const previous = previousWeeks[0] || { sales: 0, expenses: 0 }
    return {
      ...localCurrent,
      salesDelta: percentDelta(localCurrent.sales, previous.sales),
      expensesDelta: percentDelta(localCurrent.expenses, previous.expenses),
      totalsSource: 'local',
      partial: false,
      archived: false,
    }
  }

  // L6-4 : en réel, les totaux monétaires de la semaine viennent du résumé
  // backend quand il correspond à la période affichée ; le calcul local ne
  // sert que de repli, signalé `partial` quand la pagination est atteinte.
  const current = applyBackendWeeklyTotals(localCurrent, state.weeklySummary, week)
  const previousBounds = shiftWeek(week, -1)
  const previous = statsForRange(state.transactions, previousBounds.start, previousBounds.end)

  return {
    ...current,
    salesDelta: percentDelta(current.sales, previous.sales),
    expensesDelta: percentDelta(current.expenses, previous.expenses),
    partial: hasPartialTransactions(state.transactions) && current.totalsSource !== 'backend',
    archived: false,
  }
}

/** Rapport mensuel calculé sur le mois calendaire courant. */
export function monthStats(state) {
  const bounds = monthBounds(new Date())
  const current = statsForRange(state.transactions, bounds.start, bounds.end)
  const first = new Date()
  const previousMonthEnd = new Date(first.getFullYear(), first.getMonth(), 0)
  const previousBounds = monthBounds(previousMonthEnd)
  const previous = statsForRange(state.transactions, previousBounds.start, previousBounds.end)
  return {
    ...current,
    bounds,
    // Pas d'équivalent backend mensuel dans le résumé hebdomadaire : calcul
    // local, signalé partiel au-delà du seuil de pagination (L6-4).
    totalsSource: 'local',
    partial: state.mode === 'live' && hasPartialTransactions(state.transactions),
    salesDelta: percentDelta(current.sales, previous.sales),
    expensesDelta: percentDelta(current.expenses, previous.expenses),
  }
}

export function creditsStats(state) {
  // D3/G2 : les lignes live exclues par le backend (`isOpen === false`,
  // créances soldées ou incohérentes) ne comptent pas dans les encours ;
  // les lignes démo/locales (sans `isOpen`) gardent la règle montant > 0.
  const active = state.credits.filter((c) => c.balance > 0 && c.isOpen !== false)
  const overdue = active.filter((c) => c.status === 'overdue')
  return {
    total: active.reduce((s, c) => s + c.balance, 0),
    count: active.length,
    overdueTotal: overdue.reduce((s, c) => s + c.balance, 0),
    overdueCount: overdue.length,
    upcomingCount: active.filter((c) => c.status === 'upcoming').length,
    repaidThisWeek: state.transactions
      .filter(
        (t) =>
          t.type === 'repayment' && t.date >= state.week.start && t.date <= state.week.end,
      )
      .reduce((s, t) => s + t.amount, 0),
    available: true,
  }
}

/** Regroupement par jour pour le graphique de la période. */
export function dailySeries(state) {
  if (state.mode === 'live') {
    return dailySeriesForRange(state.transactions, state.week.start, state.week.end)
  }

  const days = []
  const start = new Date(2026, 10, 9)
  for (let i = 0; i < 7; i += 1) {
    const d = new Date(start)
    d.setDate(start.getDate() + i)
    const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
    const rows = state.transactions.filter((t) => t.date === iso)
    days.push({
      iso,
      letter: ['L', 'M', 'M', 'J', 'V', 'S', 'D'][i],
      sales: rows.filter((t) => t.type === 'sale').reduce((s, t) => s + t.amount, 0),
      expenses: rows.filter((t) => t.type === 'expense').reduce((s, t) => s + t.amount, 0),
    })
  }
  return days
}
