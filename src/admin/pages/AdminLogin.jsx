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
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState(null)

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
      await auth.login(normalizedEmail, password)
    } catch (error) {
      setFormError(loginErrorMessage(error))
    } finally {
      setSubmitting(false)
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

            <button
              type="submit"
              className="admin-btn admin-btn--primary admin-btn--block admin-login__submit"
              disabled={submitting || !email.trim() || !password}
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
