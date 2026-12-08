import { useEffect, useRef, useState } from 'react'
import { Icon, Logo } from '../components/Icon.jsx'
import VerificationPanel from '../components/VerificationPanel.jsx'
import { Segmented } from '../components/ui.jsx'
import { useStore } from '../lib/store.jsx'
import { accessApi, authApi } from '../lib/api.js'
import {
  clearAccessFragment,
  isDefinitiveAccessFailure,
  readAccessToken,
} from '../lib/accessLink.js'
import {
  clearGoogleCallbackUrl,
  describeGoogleAuthError,
  describeGoogleCallbackError,
  readGoogleCallback,
  startGoogleAuth,
  takeGoogleAuthState,
} from '../lib/googleAuth.js'
import { PRIVACY_URL, TERMS_URL } from '../lib/siteConfig.js'
import {
  OTP_CODE_LENGTH,
  OTP_REQUIRED,
  SESSION_READY,
  confirmPhoneActivation,
  isOtpComplete,
  loginWithPhoneCode,
  normalizeOtpInput,
  otpGuidance,
  startPhoneActivation,
  submitPhoneRegistration,
} from '../lib/merchantAuthFlow.js'

const BENEFITS = [
  ['transactions', 'Le même registre que votre assistant WhatsApp.'],
  ['store', 'Votre catalogue, vos ventes et vos opérations, au même endroit.'],
  ['shield', 'Chaque commerce ne voit que ses propres données.'],
]

function EyeIcon({ open }) {
  // Mot de passe masqué : œil ouvert (action « afficher »).
  // Mot de passe visible : œil barré (action « masquer »).
  if (open) {
    return (
      <svg
        width="18"
        height="18"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
        focusable="false"
      >
        <path d="M3 12s3.4-6 9-6c2 0 3.8.8 5.2 1.9M21 12s-3.4 6-9 6c-2 0-3.8-.8-5.2-1.9" />
        <path d="m4 4 16 16" />
      </svg>
    )
  }

  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M3 12s3.4-6 9-6c2 0 3.8.8 5.2 1.9M21 12s-3.4 6-9 6c-2 0-3.8-.8-5.2-1.9" />
      <circle cx="12" cy="12" r="2.6" />
    </svg>
  )
}

function GoogleMark() {
  return (
    <svg
      className="auth-google__mark"
      width="18"
      height="18"
      viewBox="0 0 18 18"
      aria-hidden="true"
      focusable="false"
    >
      <path
        fill="#4285F4"
        d="M17.64 9.205c0-.639-.057-1.252-.164-1.841H9v3.481h4.844a4.14 4.14 0 0 1-1.796 2.716v2.259h2.908c1.702-1.567 2.684-3.875 2.684-6.615Z"
      />
      <path
        fill="#34A853"
        d="M9 18c2.43 0 4.467-.806 5.956-2.18l-2.908-2.259c-.806.54-1.837.86-3.048.86-2.344 0-4.328-1.584-5.036-3.711H.957v2.332A8.997 8.997 0 0 0 9 18Z"
      />
      <path
        fill="#FBBC05"
        d="M3.964 10.71A5.41 5.41 0 0 1 3.682 9c0-.593.102-1.17.282-1.71V4.958H.957A8.996 8.996 0 0 0 0 9c0 1.452.348 2.827.957 4.042l3.007-2.332Z"
      />
      <path
        fill="#EA4335"
        d="M9 3.58c1.321 0 2.508.454 3.44 1.345l2.582-2.58C13.463.891 11.426 0 9 0A8.997 8.997 0 0 0 .957 4.958L3.964 7.29C4.672 5.163 6.656 3.58 9 3.58Z"
      />
    </svg>
  )
}

function normalizeGoogleConfig(config) {
  const enabled = Boolean(
    config?.enabled && config?.client_id && config?.redirect_uri,
  )
  return {
    enabled,
    clientId: enabled ? config.client_id : '',
    redirectUri: enabled ? config.redirect_uri : '',
  }
}

function PasswordField({
  id,
  label,
  value,
  onChange,
  placeholder,
  autoComplete,
  describedBy,
  disabled,
  required,
}) {
  const [visible, setVisible] = useState(false)

  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className="auth-input-wrap">
        <input
          id={id}
          className="input"
          type={visible ? 'text' : 'password'}
          autoComplete={autoComplete}
          value={value}
          onChange={onChange}
          placeholder={placeholder}
          disabled={disabled}
          required={required}
          aria-describedby={describedBy}
          aria-invalid={describedBy ? true : undefined}
        />
        <button
          type="button"
          className="auth-input-reveal"
          onClick={() => setVisible((current) => !current)}
          aria-label={visible ? 'Masquer le mot de passe' : 'Afficher le mot de passe'}
          aria-pressed={visible}
          disabled={disabled}
        >
          <EyeIcon open={visible} />
        </button>
      </div>
    </div>
  )
}

function AuthFeedback({ notice, error }) {
  return (
    <div className="auth-feedback" aria-live="polite">
      {error ? (
        <p className="auth-error" id="auth-error" role="alert">
          {error}
        </p>
      ) : notice ? (
        <p className="auth-notice" id="auth-info" role="status">
          {notice}
        </p>
      ) : null}
    </div>
  )
}

const LIVE_SALES = [
  { label: 'Vente de riz', amount: 12500 },
  { label: 'Vente de boissons', amount: 4800 },
  { label: 'Vente épicerie', amount: 7300 },
  { label: 'Vente produits frais', amount: 2500 },
]

const LIVE_WEEK_BARS = [42, 63, 54, 78, 61, 92, 70]

/* Aperçu vivant du registre : les ventes du jour s’additionnent au fil du temps. */
function LiveRegisterPreview() {
  const [count, setCount] = useState(3)
  const [reducedMotion] = useState(
    () =>
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches,
  )

  useEffect(() => {
    if (reducedMotion) return undefined
    const id = window.setInterval(() => setCount((value) => value + 1), 3600)
    return () => window.clearInterval(id)
  }, [reducedMotion])

  const cycleTotal = LIVE_SALES.reduce((sum, sale) => sum + sale.amount, 0)
  const fullCycles = Math.floor(count / LIVE_SALES.length)
  const remainder = LIVE_SALES.slice(0, count % LIVE_SALES.length).reduce((sum, sale) => sum + sale.amount, 0)
  const total = 38600 + fullCycles * cycleTotal + remainder
  const lastSale = LIVE_SALES[(count - 1) % LIVE_SALES.length]

  return (
    <div className="auth-live" aria-hidden="true">
      <div className="auth-live__head">
        <span className="auth-live__dot" />
        <span>Registre · aujourd’hui</span>
        <span className="auth-live__tag">En direct</span>
      </div>
      <div className="auth-live__row">
        <div>
          <p className="auth-live__label">Ventes du jour</p>
          <p className="auth-live__amount">
            {total.toLocaleString('fr-FR')} <span>FCFA</span>
          </p>
          <p className="auth-live__last" key={count}>
            <Icon name="plus" size={11} strokeWidth={2.6} />
            {lastSale.label} · +{lastSale.amount.toLocaleString('fr-FR')} FCFA
          </p>
        </div>
        <div className="auth-live__bars">
          {LIVE_WEEK_BARS.map((height, index) => (
            <span
              key={index}
              className={`auth-live__bar${height === 92 ? ' is-peak' : ''}`}
              style={{ height: `${height}%`, animationDelay: `${index * 90}ms` }}
            />
          ))}
        </div>
      </div>
    </div>
  )
}

function AuthAside({ titleTop, titleBottom, lead }) {
  return (
    <section className="auth-intro" aria-label="Présentation de BizSense AI">
      <div className="auth-intro__top">
        <Logo tone="light" />
        <span className="auth-intro__badge">Espace marchand</span>
      </div>

      <div className="auth-intro__message">
        <p className="auth-eyebrow auth-eyebrow--light">Vos chiffres, sans détour</p>
        <h1 className="auth-intro__headline">
          {titleTop}
          <br />
          {titleBottom}
        </h1>
        <p className="auth-intro__lead">{lead}</p>
      </div>

      <div className="auth-chat" aria-hidden="true">
        <p className="auth-chat__head">
          <Icon name="whatsapp" size={13} />
          Sur WhatsApp
        </p>
        <p className="auth-chat__bubble auth-chat__bubble--in">
          J’ai vendu 5 sacs de riz à 4 800, en cash.
          <span className="auth-chat__time">09:14</span>
        </p>
        <p className="auth-chat__bubble auth-chat__bubble--out">
          C’est enregistré ✅
          <span className="auth-chat__time">09:15</span>
        </p>
      </div>

      <LiveRegisterPreview />

      <ul className="auth-assurances">
        {BENEFITS.map(([icon, text]) => (
          <li key={text}>
            <Icon name={icon} size={14} />
            {text}
          </li>
        ))}
      </ul>

      <p className="auth-intro__foot">BizSense AI · Lomé, Togo</p>
    </section>
  )
}

function retryDelaySeconds(err) {
  const detail = err?.data?.detail
  const raw =
    detail && typeof detail === 'object'
      ? detail.retry_after_seconds
      : err?.data?.retry_after_seconds
  const seconds = Number(raw)
  return Number.isFinite(seconds) && seconds > 0 ? Math.ceil(seconds) : 60
}

const PENDING_KEY = 'bizsense.pendingVerification'

function readQueryToken(name) {
  if (typeof window === 'undefined') return ''
  return new URLSearchParams(window.location.search).get(name) || ''
}

function clearAuthQuery() {
  if (typeof window === 'undefined') return
  const url = new URL(window.location.href)
  url.searchParams.delete('verify_token')
  url.searchParams.delete('reset_token')
  window.history.replaceState({}, '', `${url.pathname}${url.search}${url.hash}`)
}

function readPending() {
  try {
    const raw = localStorage.getItem(PENDING_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed.email !== 'string' || !parsed.email) return null
    return {
      email: parsed.email,
      cooldownUntil: typeof parsed.cooldownUntil === 'number' ? parsed.cooldownUntil : 0,
    }
  } catch {
    return null
  }
}

function writePending(value) {
  try {
    if (!value) localStorage.removeItem(PENDING_KEY)
    else localStorage.setItem(PENDING_KEY, JSON.stringify(value))
  } catch {
    /* stockage indisponible */
  }
}

export default function Auth() {
  const {
    login,
    register,
    loginWithOtp,
    loginWithGoogle,
    adoptSession,
    enterDemo,
    authMessage,
  } = useStore()
  const [tab, setTab] = useState('login')
  // Un commerçant qui utilise WhatsApp n'a ni e-mail ni mot de passe : le
  // téléphone est le moyen de connexion par défaut.
  const [loginMethod, setLoginMethod] = useState('phone')
  const [phoneCodeSent, setPhoneCodeSent] = useState(false)
  const [phoneCode, setPhoneCode] = useState('')
  const [phonePending, setPhonePending] = useState(null)
  const [pendingCode, setPendingCode] = useState('')
  const [form, setForm] = useState({
    email: '',
    password: '',
    display_name: '',
    business_name: '',
    phone_number: '',
    business_sector: '',
    city: '',
    accept_terms: false,
  })
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState(false)
  const [pending, setPending] = useState(() => {
    if (readQueryToken('reset_token')) return null
    if (readQueryToken('verify_token')) {
      return readPending() || { email: '', cooldownUntil: 0 }
    }
    return readPending()
  })
  const [verifyToken, setVerifyToken] = useState(() => readQueryToken('verify_token'))
  const [recovery, setRecovery] = useState(() =>
    readQueryToken('reset_token') ? 'reset' : null,
  )
  const [resetToken, setResetToken] = useState(() => readQueryToken('reset_token'))
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [now, setNow] = useState(() => Date.now())
  const accessHandled = useRef(false)
  const accessTokenRef = useRef('')
  const [accessRetryable, setAccessRetryable] = useState(false)
  // Configuration Google connue après le premier chargement. Le bouton reste
  // visible même si le backend répond tardivement ou est momentanément
  // indisponible : un clic relit la configuration à la demande.
  const [googleConfig, setGoogleConfig] = useState(null)
  const googleHandled = useRef(false)

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])

  // Lien reçu sur WhatsApp : on consomme le jeton puis on demande le code.
  // Le lien seul ne connecte pas : la session vient uniquement de l'OTP.
  // Le fragment est nettoyé uniquement après une réponse définitive (succès ou
  // lien invalide/expiré/utilisé) pour éviter la perte définitive sur erreur
  // réseau temporaire tout en préservant l'usage unique.
  useEffect(() => {
    if (accessHandled.current) return
    const token = readAccessToken()
    if (!token) return
    accessHandled.current = true
    accessTokenRef.current = token
    setLoginMethod('phone')
    setTab('login')
    setBusy(true)
    accessApi
      .exchange(token)
      .then((res) => {
        clearAccessFragment(window, 'connexion')
        accessTokenRef.current = ''
        setPhoneCodeSent(true)
        // Le backend ne renvoie plus le numéro complet : il est saisi par
        // l'utilisateur, qui le connaît, pour éviter d'exposer la PII.
        if (res?.code) setPhoneCode(res.code)
        setInfo(
          res?.message ||
            'Un code de connexion vient d’être envoyé sur WhatsApp. Saisissez-le pour continuer.',
        )
      })
      .catch((err) => {
        const definitive = isDefinitiveAccessFailure(err?.status)
        if (definitive) {
          clearAccessFragment(window, 'connexion')
          accessTokenRef.current = ''
          setAccessRetryable(false)
        } else {
          // Erreur transitoire : le fragment est conservé pour permettre un nouvel
          // essai (rechargement de la page). Aucun rejeu automatique : un lien
          // consommé côté serveur reste consommé.
          accessHandled.current = false
          setAccessRetryable(true)
        }
        setError(
          definitive
            ? err?.message ||
                'Lien d’accès invalide ou expiré. Demandez un nouveau code avec votre numéro.'
            : 'La vérification du lien a été interrompue. Vérifiez votre connexion puis rechargez cette page pour réessayer.',
        )
      })
      .finally(() => setBusy(false))
  }, [])

  // La configuration est relue à chaque chargement de page. Le backend ne
  // met pas ces valeurs en cache : ajouter les identifiants dans `.env` prend
  // effet sans redémarrer le serveur.
  useEffect(() => {
    let active = true
    authApi
      .googleConfig()
      .then((config) => {
        if (active) setGoogleConfig(normalizeGoogleConfig(config))
      })
      .catch(() => {
        // Échec transitoire : le clic sur le bouton retentera la lecture.
        if (active) setGoogleConfig(null)
      })
    return () => {
      active = false
    }
  }, [])

  // Retour de Google : le code est échangé côté backend, puis la session
  // existante (cookie HttpOnly ou jeton) est adoptée comme après un login.
  useEffect(() => {
    if (googleHandled.current) return
    const callback = readGoogleCallback()
    if (!callback) return
    googleHandled.current = true
    // Le code ne doit jamais rester dans la barre d'adresse ni dans l'historique.
    clearGoogleCallbackUrl()
    const pendingGoogle = takeGoogleAuthState()

    if (callback.error) {
      setError(describeGoogleCallbackError(callback.error))
      return
    }
    if (!pendingGoogle || !callback.code || pendingGoogle.state !== callback.state) {
      setError(
        'La connexion Google a expiré ou la vérification de sécurité a échoué. Réessayez.',
      )
      return
    }

    setBusy(true)
    setInfo('Connexion Google en cours…')
    loginWithGoogle({
      code: callback.code,
      codeVerifier: pendingGoogle.verifier,
      redirectUri: pendingGoogle.redirectUri,
      acceptTerms: pendingGoogle.acceptTerms,
    })
      .catch((err) => {
        setInfo('')
        setError(describeGoogleAuthError(err))
      })
      .finally(() => setBusy(false))
  }, [loginWithGoogle])

  const cooldownRemaining = pending?.cooldownUntil
    ? Math.max(0, Math.ceil((pending.cooldownUntil - now) / 1000))
    : 0

  function update(key, value) {
    setForm((prev) => ({ ...prev, [key]: value }))
    setError('')
    setInfo('')
  }

  function retryAccessLink() {
    const token = accessTokenRef.current
    if (!token) return
    setError('')
    setInfo('')
    setAccessRetryable(false)
    setBusy(true)
    accessApi
      .exchange(token)
      .then((res) => {
        clearAccessFragment(window, 'connexion')
        accessTokenRef.current = ''
        setPhoneCodeSent(true)
        // Le backend ne renvoie plus le numéro complet : il est saisi par
        // l'utilisateur, qui le connaît, pour éviter d'exposer la PII.
        if (res?.code) setPhoneCode(res.code)
        setInfo(
          res?.message ||
            'Un code de connexion vient d’être envoyé sur WhatsApp. Saisissez-le pour continuer.',
        )
      })
      .catch((err) => {
        const definitive = isDefinitiveAccessFailure(err?.status)
        if (definitive) {
          clearAccessFragment(window, 'connexion')
          accessTokenRef.current = ''
          setError(
            err?.message ||
              'Lien d’accès invalide ou expiré. Demandez un nouveau code avec votre numéro.',
          )
        } else {
          setAccessRetryable(true)
          setError(
            'La vérification du lien a été interrompue. Vérifiez votre connexion puis réessayez.',
          )
        }
      })
      .finally(() => setBusy(false))
  }

  async function startGoogle() {
    if (busy) return
    setError('')
    setInfo('')
    setBusy(true)
    try {
      // Si la configuration n'est pas encore connue (backend indisponible au
      // chargement) ou désactivée, on la relit avant de quitter la page.
      let config = googleConfig
      if (!config?.enabled) {
        config = normalizeGoogleConfig(await authApi.googleConfig())
        setGoogleConfig(config)
      }
      if (!config.enabled) {
        setBusy(false)
        setError(
          'La connexion Google n’est pas disponible. Utilisez votre adresse e-mail ou votre numéro WhatsApp.',
        )
        return
      }
      const url = await startGoogleAuth({
        clientId: config.clientId,
        redirectUri: config.redirectUri,
        // Le bouton affiche explicitement l'acceptation des conditions :
        // un compte peut donc être créé automatiquement au retour de Google.
        acceptTerms: true,
      })
      window.location.assign(url)
    } catch {
      setBusy(false)
      setError(
        'Impossible de démarrer la connexion Google. Vérifiez votre connexion puis réessayez.',
      )
    }
  }

  async function requestLoginCode() {
    setError('')
    setInfo('')
    if (!form.phone_number.trim()) {
      setError('Indiquez votre numéro de téléphone.')
      return
    }
    setBusy(true)
    try {
      const res = await authApi.requestLoginCode(form.phone_number.trim())
      setPhoneCodeSent(true)
      if (res?.code) {
        setPhoneCode(res.code)
        setInfo('Code de démonstration pré-rempli.')
      } else {
        setInfo(
          res?.message ||
            'Si ce numéro correspond à un compte, un code vient d’être envoyé sur WhatsApp.',
        )
      }
    } catch (err) {
      setError(err?.message || 'Envoi du code impossible pour le moment.')
    } finally {
      setBusy(false)
    }
  }

  async function submitPhoneLogin(event) {
    event.preventDefault()
    setError('')
    setInfo('')
    setBusy(true)
    try {
      const result = await loginWithPhoneCode({
        phoneNumber: form.phone_number,
        code: phoneCode,
        loginWithOtp,
      })
      if (!result.ok) setError(result.error)
    } finally {
      setBusy(false)
    }
  }

  async function startPhoneVerification(phone) {
    setPhonePending({ phone })
    setPendingCode('')
    setBusy(true)
    try {
      const result = await startPhoneActivation({
        requestPhoneVerification: authApi.requestPhoneVerification,
      })
      if (!result.ok) {
        setError(result.error)
        return
      }
      if (result.devCode) setPendingCode(result.devCode)
      setInfo(result.message)
    } finally {
      setBusy(false)
    }
  }

  async function submitPhoneVerification(event) {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      const result = await confirmPhoneActivation({
        code: pendingCode,
        confirmPhoneVerification: authApi.confirmPhoneVerification,
        adoptSession,
      })
      if (!result.ok) setError(result.error)
    } finally {
      setBusy(false)
    }
  }

  function beginVerification(email, cooldownSeconds = 0, { canRequestOtp = false } = {}) {
    const next = {
      email,
      canRequestOtp: Boolean(canRequestOtp),
      cooldownUntil: cooldownSeconds > 0 ? Date.now() + cooldownSeconds * 1000 : 0,
    }
    setPending(next)
    writePending(next)
    setVerifyToken('')
    setError('')
  }

  function clearVerification() {
    setPending(null)
    writePending(null)
    setVerifyToken('')
    clearAuthQuery()
  }

  async function submit(event) {
    event.preventDefault()
    setError('')
    setInfo('')

    const email = form.email.trim()
    const phone = form.phone_number.trim()
    if (tab === 'login') {
      if (!email) {
        setError('Indiquez votre adresse e-mail.')
        return
      }
      if (!form.password) {
        setError('Indiquez votre mot de passe.')
        return
      }
    } else {
      if (!email && !phone) {
        setError('Indiquez votre numéro WhatsApp ou votre adresse e-mail.')
        return
      }
      if (email && form.password.length < 8) {
        setError('Le mot de passe doit contenir au moins 8 caractères.')
        return
      }
      if (!form.accept_terms) {
        setError(
          'Vous devez accepter les conditions d’utilisation et la politique de confidentialité.',
        )
        return
      }
    }

    setBusy(true)
    try {
      if (tab === 'login') {
        await login(email, form.password)
      } else if (!email) {
        // Inscription téléphone seul : ni e-mail, ni mot de passe.
        const result = await submitPhoneRegistration({
          register,
          phoneNumber: phone,
          displayName: form.display_name,
          businessName: form.business_name,
          businessSector: form.business_sector,
          city: form.city,
        })
        if (result.kind === OTP_REQUIRED) {
          setInfo(result.message)
          await startPhoneVerification(result.phone)
          return
        }
        if (result.kind !== SESSION_READY) {
          setError(result.error)
          return
        }
        return
      } else {
        await register({
          email: email || null,
          password: email ? form.password : null,
          display_name: form.display_name.trim() || null,
          business_name: form.business_name.trim() || null,
          phone_number: phone || null,
          business_sector: form.business_sector || null,
          city: form.city.trim() || null,
          accept_terms: true,
        })
      }
    } catch (err) {
      if (err?.code === 'phone_verification_required') {
        setInfo(err.message)
        await startPhoneVerification(err.phone || phone)
      } else if (err?.code === 'verification_required') {
        const email = err.email || form.email.trim()
        beginVerification(email, 60, { canRequestOtp: Boolean(err.canRequestOtp) })
        setInfo(
          err.message ||
            'Compte créé. Vérifiez votre e-mail via le code OTP ou le lien reçu, puis connectez-vous.',
        )
      } else {
        setError(err.message || 'Connexion impossible. Réessayez.')
      }
    } finally {
      setBusy(false)
    }
  }

  async function submitVerification(event) {
    event.preventDefault()
    setError('')
    setInfo('')
    const token = verifyToken.trim()
    if (!token) {
      setError('Ouvrez le lien reçu par e-mail ou collez le jeton de vérification.')
      return
    }
    setBusy(true)
    try {
      await authApi.verify(token)
      clearVerification()
      clearAuthQuery()
      setTab('login')
      setInfo('Compte vérifié. Vous pouvez maintenant vous connecter.')
      setVerifyToken('')
    } catch (err) {
      const msg = err?.message || 'Vérification impossible.'
      if (/expir/i.test(msg)) {
        setError('Le lien de vérification a expiré. Demandez un nouvel envoi.')
      } else {
        setError(msg)
      }
    } finally {
      setBusy(false)
    }
  }

  async function resendVerification() {
    if (!pending?.email || cooldownRemaining > 0) return
    setError('')
    setInfo('')
    setBusy(true)
    try {
      const res = await authApi.resendVerification(pending.email)
      const next = { ...pending, cooldownUntil: Date.now() + 60 * 1000 }
      setPending(next)
      writePending(next)
      if (res?.verification_token) {
        setInfo('Un nouveau lien de vérification vient d’être préparé. Consultez votre boîte e-mail.')
        // En dev, on facilite le flux sans compromettre la prod.
        setVerifyToken(res.verification_token)
      } else {
        setInfo(
          'Si un compte non vérifié correspond à cette adresse, un nouveau lien de vérification a été préparé. Vérifiez votre boîte e-mail.',
        )
      }
    } catch (err) {
      if (err?.status === 429) {
        const seconds = retryDelaySeconds(err)
        const next = { ...pending, cooldownUntil: Date.now() + seconds * 1000 }
        setPending(next)
        writePending(next)
        setError(`Veuillez patienter ${seconds}s avant de renvoyer le lien de vérification.`)
      } else {
        setError(err?.message || 'Impossible de renvoyer le lien de vérification pour le moment.')
      }
    } finally {
      setBusy(false)
    }
  }

  async function submitForgotPassword(event) {
    event.preventDefault()
    setError('')
    setInfo('')
    if (!form.email.trim()) {
      setError('Indiquez votre adresse e-mail.')
      return
    }
    setBusy(true)
    try {
      await authApi.forgotPassword(form.email.trim())
      setInfo(
        'Si un compte correspond à cette adresse, un lien de réinitialisation vient d’être préparé. Vérifiez votre boîte e-mail.',
      )
    } catch (err) {
      setError(err?.message || 'Demande impossible pour le moment.')
    } finally {
      setBusy(false)
    }
  }

  async function submitResetPassword(event) {
    event.preventDefault()
    setError('')
    setInfo('')
    if (!resetToken.trim()) {
      setError('Le lien de réinitialisation est incomplet. Demandez un nouveau lien.')
      return
    }
    if (newPassword.length < 8) {
      setError('Le nouveau mot de passe doit contenir au moins 8 caractères.')
      return
    }
    if (newPassword !== confirmPassword) {
      setError('Les deux mots de passe ne correspondent pas.')
      return
    }
    setBusy(true)
    try {
      await authApi.resetPassword(resetToken.trim(), newPassword)
      clearAuthQuery()
      setRecovery(null)
      setResetToken('')
      setNewPassword('')
      setConfirmPassword('')
      setTab('login')
      setInfo('Mot de passe réinitialisé. Vous pouvez vous connecter.')
    } catch (err) {
      setError(err?.message || 'Réinitialisation impossible. Demandez un nouveau lien.')
    } finally {
      setBusy(false)
    }
  }

  function closeRecovery() {
    clearAuthQuery()
    setRecovery(null)
    setResetToken('')
    setNewPassword('')
    setConfirmPassword('')
    setError('')
    setInfo('')
  }

  if (phonePending) {
    return (
      <div className="auth-screen">
        <AuthAside
          titleTop="Vérifiez"
          titleBottom="votre numéro."
          lead="Saisissez le code à 6 chiffres reçu sur WhatsApp. Ce code prouve que le numéro vous appartient et active votre espace."
        />

        <main className="auth-main">
          <section className="auth-card card" aria-label="Vérification du numéro">
            <div className="auth-card__head">
              <p className="auth-eyebrow">Vérification WhatsApp</p>
              <h2 className="auth-card__title">Entrez votre code.</h2>
              <p className="auth-card__sub">
                Numéro : <strong>{phonePending.phone}</strong>
              </p>
            </div>

            {info && (
              <p className="auth-notice" role="status" aria-live="polite">
                {info}
              </p>
            )}
            {error && (
              <p className="auth-error" role="alert">
                {error}
              </p>
            )}

            <form className="form-stack" onSubmit={submitPhoneVerification} aria-busy={busy}>
              <div className="field">
                <label htmlFor="phone-verify-code">Code reçu sur WhatsApp</label>
                <input
                  id="phone-verify-code"
                  className="input"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={OTP_CODE_LENGTH}
                  value={pendingCode}
                  onChange={(e) => {
                    setPendingCode(normalizeOtpInput(e.target.value))
                    setError('')
                  }}
                  placeholder="123456"
                  autoFocus
                  disabled={busy}
                  aria-describedby="phone-verify-code-hint"
                  aria-invalid={pendingCode.length > 0 && !isOtpComplete(pendingCode)}
                />
                <p className="auth-hint" id="phone-verify-code-hint" style={{ marginTop: 6 }}>
                  {otpGuidance(pendingCode)}
                </p>
              </div>

              <button
                type="submit"
                className="btn btn--primary btn--lg btn--block"
                disabled={busy || !isOtpComplete(pendingCode)}
              >
                {busy ? (
                  <>
                    <span className="auth-spinner" aria-hidden="true" />
                    Vérification…
                  </>
                ) : (
                  <>
                    Activer mon espace
                    <Icon name="arrowRight" size={14} />
                  </>
                )}
              </button>
            </form>

            <div style={{ display: 'flex', gap: 12, marginTop: 16, flexWrap: 'wrap' }}>
              <button
                type="button"
                className="btn btn--ghost"
                onClick={() => startPhoneVerification(phonePending.phone)}
                disabled={busy}
              >
                Renvoyer le code
              </button>
              <button
                type="button"
                className="btn btn--ghost"
                onClick={() => {
                  setPhonePending(null)
                  setPendingCode('')
                  setError('')
                  setInfo('')
                }}
                disabled={busy}
              >
                Retour
              </button>
            </div>
          </section>
          <p className="auth-legal">BizSense AI · Espace marchand</p>
        </main>
      </div>
    )
  }

  if (pending) {
    return (
      <div className="auth-screen">
        <AuthAside
          titleTop="Vérifiez"
          titleBottom="votre compte."
          lead="Ouvrez le lien reçu par e-mail pour activer votre espace. Si le message n’arrive pas, vérifiez vos indésirables puis demandez un nouvel envoi."
        />

        <main className="auth-main">
          <section className="auth-card card" aria-label="Vérification du compte">
            <div className="auth-card__head">
              <p className="auth-eyebrow">Vérification</p>
              <h2 className="auth-card__title">Vérification requise</h2>
              <p className="auth-card__sub">
                {pending.email ? (
                  <>
                    Compte : <strong>{pending.email}</strong>
                  </>
                ) : (
                  'Ouvrez le lien reçu par e-mail ou collez le jeton ci-dessous.'
                )}
              </p>
            </div>

            {info && (
            <p className="auth-notice" id="auth-info" role="status" aria-live="polite">
              {info}
            </p>
          )}
          {error && (
            <p className="auth-error" id="auth-error" role="alert">
              {error}
            </p>
          )}

          {pending.canRequestOtp && pending.email && (
            <div style={{ marginBottom: 20, paddingBottom: 16, borderBottom: '1px solid var(--border, #e5e7eb)' }}>
              <VerificationPanel
                title="Vérifier par code à 6 chiffres (e-mail)"
                channels={['email']}
                email={pending.email}
                defaultChannel="email"
                onVerified={async () => {
                  clearVerification()
                  try {
                    await adoptSession()
                  } catch {
                    setTab('login')
                    setInfo('Compte vérifié. Vous pouvez maintenant vous connecter.')
                  }
                }}
              />
            </div>
          )}

          <form
            className="form-stack"
            onSubmit={submitVerification}
            aria-busy={busy}
          >
            <div className="field">
              <label htmlFor="verify-token">Lien ou jeton de vérification</label>
              <input
                id="verify-token"
                className="input"
                value={verifyToken}
                onChange={(e) => {
                  setVerifyToken(e.target.value)
                  setError('')
                  setInfo('')
                }}
                placeholder="Collez le lien ou le jeton reçu par e-mail"
                autoComplete="one-time-code"
                disabled={busy}
                required
                aria-describedby={error ? 'auth-error' : undefined}
                aria-invalid={error ? true : undefined}
              />
            </div>

            <button
              type="submit"
              className="btn btn--primary btn--lg btn--block"
              disabled={busy || !verifyToken.trim()}
            >
              {busy ? (
                <>
                  <span className="auth-spinner" aria-hidden="true" />
                  Vérification…
                </>
              ) : (
                <>
                  Vérifier mon compte
                  <Icon name="arrowRight" size={14} />
                </>
              )}
            </button>
          </form>

          <div style={{ display: 'flex', gap: 12, marginTop: 16, flexWrap: 'wrap' }}>
            {pending.email && (
              <button
                type="button"
                className="btn btn--ghost"
                onClick={resendVerification}
                disabled={busy || cooldownRemaining > 0}
              >
                {cooldownRemaining > 0
                  ? `Renvoyer le lien (${cooldownRemaining}s)`
                  : 'Renvoyer le lien'}
              </button>
            )}
            <button
              type="button"
              className="btn btn--ghost"
              onClick={() => {
                clearVerification()
                setTab('login')
                setInfo('Vous pouvez vous connecter après vérification.')
              }}
              disabled={busy}
            >
              Retour à la connexion
            </button>
          </div>

          <p className="auth-hint" style={{ marginTop: 14 }}>
            Le lien arrive par e-mail. Pensez à vérifier vos indésirables. Si le lien ne s’ouvre
            pas, vous pouvez coller le jeton ci-dessus.
          </p>
          </section>
          <p className="auth-legal">BizSense AI · Espace marchand</p>
        </main>
      </div>
    )
  }

  if (recovery) {
    const isReset = recovery === 'reset'
    return (
      <div className="auth-screen">
        <AuthAside
          titleTop={isReset ? 'Nouveau' : 'Retrouvez'}
          titleBottom={isReset ? 'mot de passe.' : 'votre accès.'}
          lead={
            isReset
              ? 'Choisissez un nouveau mot de passe. Votre ancien mot de passe et les sessions ouvertes seront invalidés.'
              : 'Indiquez l’adresse e-mail de votre compte. Pour votre sécurité, la réponse est la même que le compte existe ou non.'
          }
        />

        <main className="auth-main">
          <section
            className="auth-card card"
            aria-label={isReset ? 'Réinitialisation du mot de passe' : 'Mot de passe oublié'}
          >
            <div className="auth-card__head">
              <p className="auth-eyebrow">
                {isReset ? 'Nouveau mot de passe' : 'Mot de passe oublié'}
              </p>
              <h2 className="auth-card__title">
                {isReset
                  ? 'Choisissez un nouveau mot de passe.'
                  : 'Recevoir un lien de réinitialisation.'}
              </h2>
              <p className="auth-card__sub">
                {isReset
                  ? 'Le lien est valable 30 minutes et ne peut servir qu’une fois.'
                  : 'Le lien sera envoyé si un compte actif correspond à cette adresse.'}
              </p>
            </div>

          {info && (
            <p className="auth-notice" id="auth-info" role="status" aria-live="polite">
              {info}
            </p>
          )}
          {error && (
            <p className="auth-error" id="auth-error" role="alert">
              {error}
            </p>
          )}

          <form
            className="form-stack"
            onSubmit={isReset ? submitResetPassword : submitForgotPassword}
            aria-busy={busy}
          >
            {isReset ? (
              <>
                <div className="field">
                  <label htmlFor="reset-token">Lien ou jeton de réinitialisation</label>
                  <input
                    id="reset-token"
                    className="input"
                    value={resetToken}
                    onChange={(e) => {
                      setResetToken(e.target.value)
                      setError('')
                    }}
                    placeholder="Collez le lien ou le jeton reçu par e-mail"
                    autoComplete="one-time-code"
                    disabled={busy}
                    aria-describedby={error ? 'auth-error' : undefined}
                    aria-invalid={error ? true : undefined}
                  />
                </div>
                <PasswordField
                  id="reset-password"
                  label="Nouveau mot de passe"
                  value={newPassword}
                  onChange={(e) => {
                    setNewPassword(e.target.value)
                    setError('')
                  }}
                  placeholder="8 caractères minimum"
                  autoComplete="new-password"
                  describedBy={error ? 'auth-error' : undefined}
                  disabled={busy}
                  required
                />
                <PasswordField
                  id="reset-confirm"
                  label="Confirmer le mot de passe"
                  value={confirmPassword}
                  onChange={(e) => {
                    setConfirmPassword(e.target.value)
                    setError('')
                  }}
                  placeholder="Saisissez-le à nouveau"
                  autoComplete="new-password"
                  describedBy={error ? 'auth-error' : undefined}
                  disabled={busy}
                  required
                />
              </>
            ) : (
              <div className="field">
                <label htmlFor="forgot-email">Adresse e-mail</label>
                <input
                  id="forgot-email"
                  className="input"
                  type="email"
                  autoComplete="email"
                  inputMode="email"
                  value={form.email}
                  onChange={(e) => update('email', e.target.value)}
                  placeholder="vous@exemple.com"
                  disabled={busy}
                  required
                  aria-describedby={error ? 'auth-error' : undefined}
                  aria-invalid={error ? true : undefined}
                />
              </div>
            )}

            <button
              type="submit"
              className="btn btn--primary btn--lg btn--block"
              disabled={
                busy ||
                (isReset
                  ? !resetToken.trim() || newPassword.length < 8 || newPassword !== confirmPassword
                  : !form.email.trim())
              }
            >
              {busy ? (
                <>
                  <span className="auth-spinner" aria-hidden="true" />
                  Envoi…
                </>
              ) : (
                <>
                  {isReset
                    ? 'Réinitialiser mon mot de passe'
                    : 'Envoyer le lien de réinitialisation'}
                  <Icon name="arrowRight" size={14} />
                </>
              )}
            </button>
          </form>

          <button
            type="button"
            className="btn btn--ghost"
            style={{ marginTop: 16 }}
            onClick={closeRecovery}
            disabled={busy}
          >
            Retour à la connexion
          </button>
          </section>
          <p className="auth-legal">BizSense AI · Espace marchand</p>
        </main>
      </div>
    )
  }

  return (
    <div className="auth-screen">
      <AuthAside
        titleTop="Vos chiffres réels."
        titleBottom="Enfin au même endroit."
        lead="Retrouvez vos ventes, votre catalogue et vos opérations en un seul endroit, sans double saisie."
      />

      <main className="auth-main">
        <section
          className={`auth-card card${tab === 'register' ? ' auth-card--register' : ''}${tab === 'login' && loginMethod === 'phone' ? ' auth-card--phone' : ''}${tab === 'login' && loginMethod === 'phone' && phoneCodeSent ? ' auth-card--otp' : ''}`}
          aria-label="Connexion à BizSense"
        >
        <Segmented
          track
          options={[
            { value: 'login', label: 'Se connecter' },
            { value: 'register', label: 'Créer un compte' },
          ]}
          value={tab}
          onChange={(value) => {
            setTab(value)
            setError('')
            setInfo('')
          }}
          ariaLabel="Connexion ou création de compte"
        />

        <div className="auth-card__head">
          <p className="auth-eyebrow">Espace marchand</p>
          <h2 className="auth-card__title">
            {tab === 'login' ? 'Bon retour parmi nous.' : 'Ouvrez votre espace.'}
          </h2>
          <p className="auth-card__sub">
            {tab === 'login'
              ? 'Connectez-vous pour retrouver les données de votre commerce.'
              : 'Un seul compte pour piloter votre commerce et parler à votre assistant.'}
          </p>
        </div>

        <AuthFeedback notice={info || authMessage} error={error} />

        {!(tab === 'login' && loginMethod === 'phone' && phoneCodeSent) && (
          <div className="auth-google">
            <button
              type="button"
              className="btn btn--block auth-google__btn"
              onClick={startGoogle}
              disabled={busy}
            >
              <GoogleMark />
              {tab === 'login' ? 'Continuer avec Google' : 'S’inscrire avec Google'}
            </button>
            <p className="auth-google__note">
              Un compte BizSense sera créé si nécessaire. En continuant, vous acceptez les{' '}
              <a href={TERMS_URL} target="_blank" rel="noreferrer">
                conditions d’utilisation
              </a>{' '}
              et la{' '}
              <a href={PRIVACY_URL} target="_blank" rel="noreferrer">
                politique de confidentialité
              </a>
              .
            </p>
            <div
              className="auth-divider"
              role="separator"
              aria-orientation="horizontal"
            >
              <span>ou</span>
            </div>
          </div>
        )}

        {tab === 'login' && (
          <Segmented
            track
            options={[
              { value: 'phone', label: 'Téléphone' },
              { value: 'email', label: 'E-mail' },
            ]}
            value={loginMethod}
            onChange={(value) => {
              setLoginMethod(value)
              setPhoneCodeSent(false)
              setPhoneCode('')
              setError('')
              setInfo('')
            }}
            ariaLabel="Moyen de connexion"
          />
        )}

        {tab === 'login' && loginMethod === 'phone' ? (
          <form className="form-stack auth-phone-login" onSubmit={submitPhoneLogin} aria-busy={busy}>
            <div className="field">
              <label htmlFor="login-phone">Numéro WhatsApp</label>
              <input
                id="login-phone"
                className="input"
                type="tel"
                inputMode="tel"
                autoComplete="tel"
                autoFocus
                value={form.phone_number}
                onChange={(e) => update('phone_number', e.target.value)}
                placeholder="+228 90 00 12 34"
                disabled={busy || phoneCodeSent}
              />
            </div>

            {phoneCodeSent && (
              <div className="field">
                <label htmlFor="login-code">Code reçu sur WhatsApp</label>
                <input
                  id="login-code"
                  className="input auth-otp-input"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={OTP_CODE_LENGTH}
                  value={phoneCode}
                  onChange={(e) => {
                    setPhoneCode(normalizeOtpInput(e.target.value))
                    setError('')
                  }}
                  placeholder="123456"
                  aria-describedby="login-code-hint"
                  aria-invalid={phoneCode.length > 0 && !isOtpComplete(phoneCode)}
                />
                <p className="auth-hint auth-hint--compact" id="login-code-hint">
                  {otpGuidance(phoneCode)}
                </p>
              </div>
            )}

            {accessRetryable && (
              <button
                type="button"
                className="btn btn--ghost btn--block"
                onClick={retryAccessLink}
                disabled={busy}
              >
                Réessayer la vérification du lien
              </button>
            )}

            {!phoneCodeSent ? (
              <button
                type="button"
                className="btn btn--primary btn--lg btn--block"
                onClick={requestLoginCode}
                disabled={busy || !form.phone_number.trim()}
              >
                {busy ? (
                  <>
                    <span className="auth-spinner" aria-hidden="true" />
                    Envoi du code…
                  </>
                ) : (
                  <>
                    Recevoir mon code
                    <Icon name="arrowRight" size={14} />
                  </>
                )}
              </button>
            ) : (
              <div className="auth-phone-login__actions">
                <button
                  type="submit"
                  className="btn btn--primary btn--lg btn--block"
                  disabled={busy || !isOtpComplete(phoneCode)}
                >
                  {busy ? (
                    <>
                      <span className="auth-spinner" aria-hidden="true" />
                      Connexion…
                    </>
                  ) : (
                    <>
                      Se connecter
                      <Icon name="arrowRight" size={14} />
                    </>
                  )}
                </button>
                <button type="button" className="btn--link" onClick={requestLoginCode} disabled={busy}>
                  Renvoyer le code
                </button>
              </div>
            )}
          </form>
        ) : (
          <form className="form-stack" onSubmit={submit} aria-busy={busy}>
            <div className={tab === 'register' ? 'auth-fields-grid' : undefined}>
              {tab === 'register' && (
                <>
                  <div className="field">
                    <label htmlFor="auth-name">Votre nom (facultatif)</label>
                    <input
                      id="auth-name"
                      className="input"
                      autoComplete="name"
                      value={form.display_name}
                      onChange={(e) => update('display_name', e.target.value)}
                      placeholder="Ex. : Ama Mensah"
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="auth-business">Nom du commerce (facultatif)</label>
                    <input
                      id="auth-business"
                      className="input"
                      autoComplete="organization"
                      value={form.business_name}
                      onChange={(e) => update('business_name', e.target.value)}
                      placeholder="Ex. : Boutique Ama"
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="auth-phone">Numéro WhatsApp</label>
                    <input
                      id="auth-phone"
                      className="input"
                      type="tel"
                      inputMode="tel"
                      autoComplete="tel"
                      value={form.phone_number}
                      onChange={(e) => update('phone_number', e.target.value)}
                      placeholder="+228 90 00 12 34"
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="auth-sector">Secteur (facultatif)</label>
                    <select
                      id="auth-sector"
                      className="input"
                      value={form.business_sector}
                      onChange={(e) => update('business_sector', e.target.value)}
                    >
                      <option value="">Choisir…</option>
                      <option value="commerce">Commerce / boutique</option>
                      <option value="restauration">Restauration</option>
                      <option value="services">Services</option>
                      <option value="artisanat">Artisanat</option>
                      <option value="autre">Autre</option>
                    </select>
                  </div>
                  <div className="field">
                    <label htmlFor="auth-city">Ville (facultatif)</label>
                    <input
                      id="auth-city"
                      className="input"
                      autoComplete="address-level2"
                      value={form.city}
                      onChange={(e) => update('city', e.target.value)}
                      placeholder="Lomé"
                    />
                  </div>
                </>
              )}

              <div className="field">
                <label htmlFor="auth-email">
                  Adresse e-mail {tab === 'register' ? '(facultatif)' : ''}
                </label>
                <input
                  id="auth-email"
                  className="input"
                  type="email"
                  autoComplete="email"
                  inputMode="email"
                  autoCapitalize="none"
                  spellCheck={false}
                  autoFocus={tab === 'login'}
                  value={form.email}
                  onChange={(e) => update('email', e.target.value)}
                  placeholder="vous@exemple.com"
                  disabled={busy}
                  required={tab === 'login'}
                  aria-describedby={error ? 'auth-error' : undefined}
                  aria-invalid={error ? true : undefined}
                />
                {tab === 'register' && (
                  <p className="auth-hint" style={{ marginTop: 6 }}>
                    Facultatif : sans e-mail, vous vous connectez avec votre numéro WhatsApp.
                  </p>
                )}
              </div>
            </div>

            {(tab === 'login' || form.email.trim()) && (
              <PasswordField
                id="auth-password"
                label="Mot de passe"
                value={form.password}
                onChange={(e) => update('password', e.target.value)}
                placeholder={tab === 'login' ? 'Votre mot de passe' : '8 caractères minimum'}
                autoComplete={tab === 'login' ? 'current-password' : 'new-password'}
                describedBy={error ? 'auth-error' : undefined}
                disabled={busy}
                required
              />
            )}

            {tab === 'register' && (
              <label className="auth-consent" htmlFor="auth-terms">
                <input
                  id="auth-terms"
                  type="checkbox"
                  checked={form.accept_terms}
                  onChange={(e) => update('accept_terms', e.target.checked)}
                  disabled={busy}
                />
                <span>
                  J’accepte les{' '}
                  <a href={TERMS_URL} target="_blank" rel="noreferrer">
                    conditions d’utilisation
                  </a>{' '}
                  et la{' '}
                  <a href={PRIVACY_URL} target="_blank" rel="noreferrer">
                    politique de confidentialité
                  </a>
                  .
                </span>
              </label>
            )}

            {tab === 'login' && (
              <button
                type="button"
                className="btn--link"
                style={{ alignSelf: 'flex-start' }}
                onClick={() => {
                  setRecovery('forgot')
                  setError('')
                  setInfo('')
                }}
              >
                Mot de passe oublié ?
              </button>
            )}

            <button
              type="submit"
              className="btn btn--primary btn--lg btn--block"
              disabled={
                busy ||
                (tab === 'login'
                  ? !form.email.trim() || !form.password
                  : !form.accept_terms || (!form.email.trim() && !form.phone_number.trim()))
              }
            >
              {busy ? (
                <>
                  <span className="auth-spinner" aria-hidden="true" />
                  {tab === 'login' ? 'Connexion…' : 'Création du compte…'}
                </>
              ) : (
                <>
                  {tab === 'login' ? 'Se connecter' : 'Créer mon compte'}
                  <Icon name="arrowRight" size={14} />
                </>
              )}
            </button>
          </form>
        )}

        {tab === 'register' && (
          <p className="auth-hint">
            Un code de vérification vous sera envoyé sur WhatsApp. Sans e-mail, vous vous
            connecterez toujours avec ce numéro.
          </p>
        )}

        <div className="auth-demo">
          <button type="button" className="btn--link" onClick={enterDemo}>
            Découvrir l’aperçu sans compte
            <Icon name="arrowRight" size={12} />
          </button>
          <p className="auth-hint">
            L’aperçu utilise des données d’exemple, séparées de votre commerce.
          </p>
        </div>

        <p className="auth-card__note">
          <Icon name="shield" size={14} />
          Vos informations restent privées et votre session est protégée.
        </p>

        <a className="auth-home-link" href="#accueil">
          <Icon name="chevronLeft" size={13} />
          Retour à l’accueil
        </a>
        </section>
        <p className="auth-legal">BizSense AI · Espace marchand</p>
      </main>
    </div>
  )
}
