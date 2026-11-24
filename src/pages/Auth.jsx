import { useEffect, useState } from 'react'
import { Icon, Logo } from '../components/Icon.jsx'
import { Segmented } from '../components/ui.jsx'
import { useStore } from '../lib/store.jsx'
import { apiBaseUrl, authApi } from '../lib/api.js'

const BENEFITS = [
  ['transactions', 'Le même registre que votre assistant WhatsApp.'],
  ['store', 'Votre catalogue, vos ventes et vos transactions, au même endroit.'],
  ['shield', 'Chaque commerce ne voit que ses propres données.'],
]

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
  const { login, register, enterDemo, authMessage } = useStore()
  const [tab, setTab] = useState('login')
  const [form, setForm] = useState({
    email: '',
    password: '',
    display_name: '',
    business_name: '',
    phone_number: '',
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

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])

  const cooldownRemaining = pending?.cooldownUntil
    ? Math.max(0, Math.ceil((pending.cooldownUntil - now) / 1000))
    : 0

  function update(key, value) {
    setForm((prev) => ({ ...prev, [key]: value }))
    setError('')
    setInfo('')
  }

  function beginVerification(email, cooldownSeconds = 0) {
    const next = {
      email,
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

    if (!form.email.trim()) {
      setError('Indiquez votre adresse e-mail.')
      return
    }
    if (form.password.length < 8 && tab === 'register') {
      setError('Le mot de passe doit contenir au moins 8 caractères.')
      return
    }
    if (!form.password) {
      setError('Indiquez votre mot de passe.')
      return
    }

    setBusy(true)
    try {
      if (tab === 'login') {
        await login(form.email.trim(), form.password)
      } else {
        await register({
          email: form.email.trim(),
          password: form.password,
          display_name: form.display_name.trim() || null,
          business_name: form.business_name.trim() || null,
          phone_number: form.phone_number.trim() || null,
        })
      }
    } catch (err) {
      if (err?.code === 'verification_required') {
        const email = err.email || form.email.trim()
        beginVerification(email, 60)
        setInfo(
          err.message ||
            'Compte créé. Saisissez le code de vérification reçu, puis connectez-vous.',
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
      setError('Saisissez le code ou jeton de vérification.')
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
        setError('Le code de vérification a expiré. Demandez un nouvel envoi.')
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
        setInfo(
          'Un nouveau jeton de vérification a été généré (mode développement). Il est disponible dans la réponse API.',
        )
        // En dev, on facilite le flux sans compromettre la prod.
        setVerifyToken(res.verification_token)
      } else {
        setInfo(
          'Si un compte non vérifié correspond à cette adresse, un nouveau code de vérification a été préparé. Vérifiez votre boîte e-mail.',
        )
      }
    } catch (err) {
      const retryAfter = err?.data?.detail?.retry_after_seconds
      if (err?.status === 429) {
        const seconds = typeof retryAfter === 'number' ? retryAfter : 60
        const next = { ...pending, cooldownUntil: Date.now() + seconds * 1000 }
        setPending(next)
        writePending(next)
        setError(`Veuillez patienter ${seconds}s avant de renvoyer un code.`)
      } else {
        setError(err?.message || 'Impossible de renvoyer le code pour le moment.')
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

  if (pending) {
    return (
      <div className="auth-screen">
        <section className="auth-intro" aria-label="Présentation de BizSense AI">
          <Logo />
          <p className="brand__tag">Votre compagnon business</p>
          <h1 className="auth-intro__title">
            Vérifiez
            <br />
            votre compte.
          </h1>
          <p className="auth-intro__text">
            Saisissez le code de vérification reçu par e-mail pour activer votre espace. Si le
            message n’arrive pas, vérifiez les indésirables puis demandez un nouvel envoi.
          </p>
          <ul className="auth-benefits">
            {BENEFITS.map(([icon, text]) => (
              <li key={text}>
                <span className="auth-benefit__icon">
                  <Icon name={icon} size={15} />
                </span>
                {text}
              </li>
            ))}
          </ul>
        </section>

        <section className="auth-card card" aria-label="Vérification du compte">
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

          {info && <p className="auth-notice">{info}</p>}
          {error && (
            <p className="auth-error" role="alert">
              {error}
            </p>
          )}

          <form className="form-stack" onSubmit={submitVerification} style={{ marginTop: 18 }}>
            <div className="field">
              <label htmlFor="verify-token">Code ou jeton de vérification</label>
              <input
                id="verify-token"
                className="input"
                value={verifyToken}
                onChange={(e) => {
                  setVerifyToken(e.target.value)
                  setError('')
                  setInfo('')
                }}
                placeholder="Collez le jeton de vérification"
                autoComplete="one-time-code"
              />
            </div>

            <button type="submit" className="btn btn--primary btn--lg btn--block" disabled={busy}>
              {busy ? 'Vérification…' : 'Vérifier mon compte'}
              {!busy && <Icon name="arrowRight" size={14} />}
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
                  ? `Renvoyer le code (${cooldownRemaining}s)`
                  : 'Renvoyer le code'}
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
            La livraison dépend du fournisseur e-mail configuré sur le backend. En développement,
            le jeton peut aussi être exposé dans la réponse API pour faciliter les tests.
          </p>
        </section>
      </div>
    )
  }

  if (recovery) {
    const isReset = recovery === 'reset'
    return (
      <div className="auth-screen">
        <section className="auth-intro" aria-label="Présentation de BizSense AI">
          <Logo />
          <p className="brand__tag">Votre compagnon business</p>
          <h1 className="auth-intro__title">
            {isReset ? 'Nouveau' : 'Retrouvez'}
            <br />
            {isReset ? 'mot de passe.' : 'votre accès.'}
          </h1>
          <p className="auth-intro__text">
            {isReset
              ? 'Choisissez un nouveau mot de passe. Votre ancien mot de passe et les sessions ouvertes seront invalidés.'
              : 'Indiquez l’adresse e-mail de votre compte. Pour votre sécurité, la réponse est la même que le compte existe ou non.'}
          </p>
          <ul className="auth-benefits">
            {BENEFITS.map(([icon, text]) => (
              <li key={text}>
                <span className="auth-benefit__icon">
                  <Icon name={icon} size={15} />
                </span>
                {text}
              </li>
            ))}
          </ul>
        </section>

        <section className="auth-card card" aria-label={isReset ? 'Réinitialisation du mot de passe' : 'Mot de passe oublié'}>
          <h2 className="auth-card__title">
            {isReset ? 'Choisissez un nouveau mot de passe.' : 'Recevoir un lien de réinitialisation.'}
          </h2>
          <p className="auth-card__sub">
            {isReset
              ? 'Le lien est valable 30 minutes et ne peut servir qu’une fois.'
              : 'Le lien sera envoyé si un compte actif correspond à cette adresse.'}
          </p>

          {info && <p className="auth-notice">{info}</p>}
          {error && (
            <p className="auth-error" role="alert">
              {error}
            </p>
          )}

          <form
            className="form-stack"
            onSubmit={isReset ? submitResetPassword : submitForgotPassword}
            style={{ marginTop: 18 }}
          >
            {isReset ? (
              <>
                <div className="field">
                  <label htmlFor="reset-token">Jeton de réinitialisation</label>
                  <input
                    id="reset-token"
                    className="input"
                    value={resetToken}
                    onChange={(e) => {
                      setResetToken(e.target.value)
                      setError('')
                    }}
                    placeholder="Collez le jeton reçu par e-mail"
                    autoComplete="one-time-code"
                  />
                </div>
                <div className="field">
                  <label htmlFor="reset-password">Nouveau mot de passe</label>
                  <input
                    id="reset-password"
                    className="input"
                    type="password"
                    autoComplete="new-password"
                    value={newPassword}
                    onChange={(e) => {
                      setNewPassword(e.target.value)
                      setError('')
                    }}
                    placeholder="8 caractères minimum"
                  />
                </div>
                <div className="field">
                  <label htmlFor="reset-confirm">Confirmer le mot de passe</label>
                  <input
                    id="reset-confirm"
                    className="input"
                    type="password"
                    autoComplete="new-password"
                    value={confirmPassword}
                    onChange={(e) => {
                      setConfirmPassword(e.target.value)
                      setError('')
                    }}
                    placeholder="Saisissez-le à nouveau"
                  />
                </div>
              </>
            ) : (
              <div className="field">
                <label htmlFor="forgot-email">Adresse e-mail</label>
                <input
                  id="forgot-email"
                  className="input"
                  type="email"
                  autoComplete="email"
                  value={form.email}
                  onChange={(e) => update('email', e.target.value)}
                  placeholder="vous@exemple.com"
                />
              </div>
            )}

            <button type="submit" className="btn btn--primary btn--lg btn--block" disabled={busy}>
              {busy
                ? 'Envoi…'
                : isReset
                  ? 'Réinitialiser mon mot de passe'
                  : 'Envoyer le lien de réinitialisation'}
              {!busy && <Icon name="arrowRight" size={14} />}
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
      </div>
    )
  }

  return (
    <div className="auth-screen">
      <section className="auth-intro" aria-label="Présentation de BizSense AI">
        <Logo />
        <p className="brand__tag">Votre compagnon business</p>

        <h1 className="auth-intro__title">
          Vos chiffres réels.
          <br />
          Enfin au même endroit.
        </h1>
        <p className="auth-intro__text">
          Connectez votre espace pour retrouver les ventes, le catalogue et les transactions
          enregistrés par votre assistant — sans double saisie.
        </p>

        <ul className="auth-benefits">
          {BENEFITS.map(([icon, text]) => (
            <li key={text}>
              <span className="auth-benefit__icon">
                <Icon name={icon} size={15} />
              </span>
              {text}
            </li>
          ))}
        </ul>

        <p className="auth-intro__foot">
          L’assistant WhatsApp reste le canal d’enregistrement. Le Web lit et complète les mêmes
          données.
        </p>
      </section>

      <section className="auth-card card" aria-label="Connexion à BizSense">
        <Segmented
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

        <h2 className="auth-card__title">
          {tab === 'login' ? 'Bon retour parmi nous.' : 'Ouvrez votre espace.'}
        </h2>
        <p className="auth-card__sub">
          {tab === 'login'
            ? 'Connectez-vous pour retrouver les données de votre commerce.'
            : 'Un compte suffit pour relier le Web et votre assistant.'}
        </p>

        {info && <p className="auth-notice">{info}</p>}
        {!info && authMessage && <p className="auth-notice">{authMessage}</p>}

        <form className="form-stack" onSubmit={submit} style={{ marginTop: 18 }}>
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
                <label htmlFor="auth-phone">Téléphone (facultatif)</label>
                <input
                  id="auth-phone"
                  className="input"
                  autoComplete="tel"
                  value={form.phone_number}
                  onChange={(e) => update('phone_number', e.target.value)}
                  placeholder="+228 90 00 12 34"
                />
              </div>
            </>
          )}

          <div className="field">
            <label htmlFor="auth-email">Adresse e-mail</label>
            <input
              id="auth-email"
              className="input"
              type="email"
              autoComplete="email"
              value={form.email}
              onChange={(e) => update('email', e.target.value)}
              placeholder="vous@exemple.com"
            />
          </div>

          <div className="field">
            <label htmlFor="auth-password">Mot de passe</label>
            <input
              id="auth-password"
              className="input"
              type="password"
              autoComplete={tab === 'login' ? 'current-password' : 'new-password'}
              value={form.password}
              onChange={(e) => update('password', e.target.value)}
              placeholder={tab === 'login' ? 'Votre mot de passe' : '8 caractères minimum'}
            />
          </div>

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

          {error && (
            <p className="auth-error" role="alert">
              {error}
            </p>
          )}

          <button type="submit" className="btn btn--primary btn--lg btn--block" disabled={busy}>
            {busy
              ? 'Vérification…'
              : tab === 'login'
                ? 'Se connecter'
                : 'Créer mon compte'}
            {!busy && <Icon name="arrowRight" size={14} />}
          </button>
        </form>

        {tab === 'register' && (
          <p className="auth-hint">
            Après création, la vérification du compte est requise avant la première connexion en
            production. En développement, le backend peut exposer un jeton de vérification pour
            faciliter le test local.
          </p>
        )}

        <div className="auth-demo">
          <button type="button" className="btn--link" onClick={enterDemo}>
            Explorer la démonstration sans compte
            <Icon name="arrowRight" size={12} />
          </button>
          <p className="auth-hint">
            La démonstration utilise des données fictives, clairement séparées de votre commerce.
          </p>
        </div>

        <p className="auth-hint" style={{ marginTop: 14 }}>
          API : {apiBaseUrl} · Le jeton est conservé dans le navigateur (localStorage). Cette
          solution convient au développement ; en production, préférez des cookies httpOnly.
        </p>
      </section>
    </div>
  )
}
