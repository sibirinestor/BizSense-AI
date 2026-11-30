import { useEffect, useMemo, useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminBrand } from '../components/AdminBrand.jsx'
import { AdminGate } from '../components/AdminGate.jsx'
import { safeAdminNext } from '../router/adminRoutes.js'
import { useAdminRouter } from '../router/adminRouter.jsx'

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
      <path d="M3 12s3.4-6 9-6 9 6 9 6-3.4 6-9 6-9-6-9-6Z" />
      <circle cx="12" cy="12" r="2.6" />
    </svg>
  )
}

function loginErrorMessage(error) {
  if (!error) return 'Connexion impossible. Réessayez dans un instant.'
  if (error.isNetwork) return error.message
  if (error.status === 401) return error.message || 'E-mail ou mot de passe incorrect.'
  if (error.status === 403) {
    return 'Ce compte n’est pas autorisé à accéder à l’administration.'
  }
  return error.message || 'Connexion impossible. Réessayez dans un instant.'
}

export default function AdminLogin() {
  const auth = useAdminAuth()
  const { query, navigate } = useAdminRouter()

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [mfaCode, setMfaCode] = useState('')
  const [needsMfa, setNeedsMfa] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState(null)
  const [enrollment, setEnrollment] = useState(null)

  const next = useMemo(() => safeAdminNext(query.next), [query.next])

  useEffect(() => {
    if (auth.isAuthenticated) navigate(next, { replace: true })
  }, [auth.isAuthenticated, next, navigate])

  async function handleSubmit(event) {
    event.preventDefault()
    if (submitting) return

    const normalizedEmail = email.trim()
    if (!normalizedEmail || !password) {
      setFormError('Renseignez votre adresse e-mail et votre mot de passe.')
      return
    }

    setSubmitting(true)
    setFormError(null)
    try {
      await auth.login(normalizedEmail, password, mfaCode.trim() || null)
    } catch (error) {
      if (error?.code === 'mfa_enrollment_required' && error.enrollmentToken) {
        await beginEnrollment(error.enrollmentToken)
      } else {
        if (String(error?.message || '').includes('Code de vérification')) setNeedsMfa(true)
        setFormError(loginErrorMessage(error))
      }
    } finally {
      setSubmitting(false)
    }
  }

  async function beginEnrollment(enrollmentToken) {
    setFormError(null)
    try {
      const setup = await auth.api.mfaEnroll(enrollmentToken)
      setEnrollment({
        enrollmentToken,
        secret: setup.secret,
        uri: setup.provisioning_uri,
        activationToken: setup.activation_token,
        code: '',
        error: null,
        busy: false,
      })
    } catch (error) {
      setFormError(loginErrorMessage(error))
    }
  }

  async function completeEnrollment(event) {
    event.preventDefault()
    if (!enrollment || enrollment.busy) return
    setEnrollment((current) => ({ ...current, busy: true, error: null }))
    try {
      await auth.api.mfaActivate(enrollment.activationToken, enrollment.code.trim())
      await auth.refreshSession()
    } catch (error) {
      setEnrollment((current) => ({
        ...current,
        busy: false,
        error: error?.message || 'Activation MFA impossible.',
      }))
    }
  }

  if (auth.isAuthenticated) {
    return (
      <AdminGate
        busy
        title="Redirection"
        text="Ouverture de votre espace administrateur…"
      />
    )
  }

  if (auth.isLoading) {
    return (
      <AdminGate
        busy
        title="Vérification de la session"
        text="Nous vérifions votre session administrateur auprès du serveur."
      />
    )
  }

  const sessionNotice = !formError && auth.error ? auth.error.message : null

  if (enrollment) {
    return (
      <div className="admin-auth">
        <main className="admin-auth__main">
          <section className="admin-login" aria-labelledby="admin-enroll-title">
            <header className="admin-login__head">
              <p className="admin-eyebrow">Sécurité obligatoire</p>
              <h1 id="admin-enroll-title" className="admin-login__title">
                Activer la MFA
              </h1>
              <p className="admin-login__sub">
                Votre mot de passe a été vérifié. Ajoutez maintenant un second facteur avant d’accéder à l’administration.
              </p>
            </header>
            <p className="admin-modal__description">Secret à saisir dans votre application d’authentification :</p>
            <p className="admin-kv__mono">{enrollment.secret}</p>
            <form className="admin-login__form" onSubmit={completeEnrollment}>
              <div className="admin-field">
                <label className="admin-field__label" htmlFor="admin-enroll-code">Code à 6 chiffres</label>
                <input
                  id="admin-enroll-code"
                  className="admin-input"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  value={enrollment.code}
                  onChange={(event) =>
                    setEnrollment((current) => ({ ...current, code: event.target.value, error: null }))
                  }
                  disabled={enrollment.busy}
                  required
                  autoFocus
                />
                <span className="admin-field__hint">
                  La MFA est obligatoire pour tous les comptes administrateurs en production.
                </span>
              </div>
              {enrollment.error ? (
                <div className="admin-alert" role="alert">
                  <p>{enrollment.error}</p>
                </div>
              ) : null}
              <button
                type="submit"
                className="admin-btn admin-btn--primary admin-btn--block"
                disabled={enrollment.busy || enrollment.code.trim().length !== 6}
              >
                {enrollment.busy ? 'Activation…' : 'Activer et continuer'}
              </button>
            </form>
          </section>
        </main>
      </div>
    )
  }

  return (
    <div className="admin-auth">
      <aside className="admin-auth__aside">
        <AdminBrand tone="light" />

        <div className="admin-auth__message">
          <p className="admin-eyebrow admin-eyebrow--light">Espace administration</p>
          <p className="admin-auth__headline">Le centre de contrôle de BizSense AI.</p>
          <p className="admin-auth__lead">
            Supervision de la plateforme, accès encadrés et traçabilité des actions sensibles.
          </p>
        </div>

        <ul className="admin-auth__assurances">
          <li>
            <span className="admin-assurance__dot" aria-hidden="true" />
            Accès réservé aux comptes plateforme
          </li>
          <li>
            <span className="admin-assurance__dot" aria-hidden="true" />
            Permissions vérifiées par le serveur
          </li>
          <li>
            <span className="admin-assurance__dot" aria-hidden="true" />
            Actions sensibles journalisées
          </li>
        </ul>

        <p className="admin-auth__foot">BizSense AI · Administration de la plateforme</p>
      </aside>

      <main className="admin-auth__main">
        <section className="admin-login" aria-labelledby="admin-login-title">
          <header className="admin-login__head">
            <p className="admin-eyebrow">Administration</p>
            <h1 id="admin-login-title" className="admin-login__title">
              Connexion
            </h1>
            <p className="admin-login__sub">
              Identifiez-vous avec votre compte administrateur BizSense AI.
            </p>
          </header>

          {sessionNotice ? (
            <div className="admin-notice" role="status">
              <Icon name="shield" size={17} />
              <p>{sessionNotice}</p>
            </div>
          ) : null}

          {formError ? (
            <div className="admin-alert" id="admin-login-error" role="alert">
              <Icon name="help" size={18} />
              <p>{formError}</p>
            </div>
          ) : null}

          <form className="admin-login__form" onSubmit={handleSubmit}>
            <div className="admin-field">
              <label className="admin-field__label" htmlFor="admin-email">
                Adresse e-mail
              </label>
              <input
                id="admin-email"
                className="admin-input"
                type="email"
                name="email"
                autoComplete="username"
                inputMode="email"
                autoCapitalize="none"
                spellCheck={false}
                placeholder="vous@bizsense.ai"
                value={email}
                onChange={(event) => {
                  setEmail(event.target.value)
                  if (formError) setFormError(null)
                }}
                disabled={submitting}
                aria-describedby={formError ? 'admin-login-error' : undefined}
                autoFocus
                required
              />
            </div>

            <div className="admin-field">
              <label className="admin-field__label" htmlFor="admin-password">
                Mot de passe
              </label>
              <div className="admin-input-wrap">
                <input
                  id="admin-password"
                  className="admin-input admin-input--password"
                  type={showPassword ? 'text' : 'password'}
                  name="password"
                  autoComplete="current-password"
                  placeholder="Votre mot de passe"
                  value={password}
                  onChange={(event) => {
                    setPassword(event.target.value)
                    if (formError) setFormError(null)
                  }}
                  disabled={submitting}
                  aria-describedby={formError ? 'admin-login-error' : undefined}
                  required
                />
                <button
                  type="button"
                  className="admin-input-reveal"
                  onClick={() => setShowPassword((value) => !value)}
                  aria-label={showPassword ? 'Masquer le mot de passe' : 'Afficher le mot de passe'}
                  aria-pressed={showPassword}
                  disabled={submitting}
                >
                  <EyeIcon open={showPassword} />
                </button>
              </div>
            </div>

            {needsMfa ? (
              <div className="admin-field">
                <label className="admin-field__label" htmlFor="admin-mfa">Code de vérification MFA</label>
                <input
                  id="admin-mfa"
                  className="admin-input"
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  placeholder="Code à 6 chiffres ou code de récupération"
                  value={mfaCode}
                  onChange={(event) => {
                    setMfaCode(event.target.value)
                    if (formError) setFormError(null)
                  }}
                  disabled={submitting}
                  required
                />
                <span className="admin-field__hint">Vous pouvez aussi saisir un code de récupération.</span>
              </div>
            ) : null}

            <button
              type="submit"
              className="admin-btn admin-btn--primary admin-btn--block admin-login__submit"
              disabled={submitting || !email.trim() || !password || (needsMfa && !mfaCode.trim())}
            >
              {submitting ? (
                <>
                  <span className="admin-spinner admin-spinner--sm" aria-hidden="true" />
                  Connexion…
                </>
              ) : (
                <>
                  Se connecter
                  <Icon name="arrowRight" size={16} />
                </>
              )}
            </button>
          </form>

          <p className="admin-login__note">
            <Icon name="shield" size={14} />
            Les connexions et les actions sensibles sont journalisées.
          </p>
        </section>

        <p className="admin-auth__legal">BizSense AI · Administration de la plateforme</p>
      </main>
    </div>
  )
}
