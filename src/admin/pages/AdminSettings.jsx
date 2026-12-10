import { useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminActionDialog } from '../components/AdminActionDialog.jsx'
import { AdminPanelState } from '../components/index.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { normalizePlatformSettings, operationsErrorMessage } from '../lib/adminOperations.js'

const KEY_LABELS = Object.freeze({
  'platform.name': 'Nom de la plateforme',
  'support.email': 'E-mail de support',
  'support.phone': 'Téléphone de support',
  'default.currency': 'Devise par défaut',
  'default.timezone': 'Fuseau horaire',
  'default.locale': 'Langue par défaut',
  'privacy.contact_email': 'Contact confidentialité',
  'terms.version': 'Version des conditions',
  'maintenance.enabled': 'Mode maintenance',
})

const BOOLEAN_KEYS = new Set(['maintenance.enabled'])

function formatValue(value) {
  if (value === true) return 'Activé'
  if (value === false) return 'Désactivé'
  if (value === null || value === undefined || value === '') return '·'
  return String(value)
}

export default function AdminSettings() {
  const { api, admin, hasPermission } = useAdminAuth()
  const canWrite = hasPermission('admin:settings:write')
  const resource = useAdminResource((signal) => api.platformSettings({ signal }).then(normalizePlatformSettings))
  const [editing, setEditing] = useState(null)
  const [value, setValue] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [mfa, setMfa] = useState({
    secret: null,
    uri: null,
    activationToken: null,
    password: '',
    code: '',
    codes: null,
    error: null,
    busy: false,
  })

  function startEdit(key) {
    setEditing(key)
    setValue(BOOLEAN_KEYS.has(key) ? Boolean(resource.data.settings[key]) : String(resource.data.settings[key] ?? ''))
    setError(null)
  }

  async function save() {
    setBusy(true)
    setError(null)
    try {
      const payload = BOOLEAN_KEYS.has(editing) ? value === true || value === 'true' : String(value)
      await api.updatePlatformSetting({ key: editing, value: payload })
      setEditing(null)
      resource.reload()
    } catch (err) {
      setError(err?.message || 'Impossible d’enregistrer ce paramètre.')
    } finally {
      setBusy(false)
    }
  }

  async function setupMfa() {
    setMfa((current) => ({ ...current, busy: true, error: null }))
    try {
      const result = await api.mfaSetup(mfa.password)
      setMfa((current) => ({
        ...current,
        secret: result.secret,
        uri: result.provisioning_uri,
        activationToken: result.activation_token,
        password: '',
        codes: null,
      }))
    } catch (err) {
      setMfa((current) => ({ ...current, error: err?.message || 'Configuration MFA impossible.' }))
    } finally {
      setMfa((current) => ({ ...current, busy: false }))
    }
  }

  async function enableMfa() {
    setMfa((current) => ({ ...current, busy: true, error: null }))
    try {
      const result = await api.mfaActivate(mfa.activationToken, mfa.code.trim())
      setMfa((current) => ({
        ...current,
        secret: null,
        uri: null,
        activationToken: null,
        code: '',
        codes: result.recovery_codes,
      }))
      window.location.reload()
    } catch (err) {
      setMfa((current) => ({ ...current, error: err?.message || 'Activation MFA impossible.' }))
    } finally {
      setMfa((current) => ({ ...current, busy: false }))
    }
  }

  async function disableMfa() {
    setMfa((current) => ({ ...current, busy: true, error: null }))
    try {
      await api.mfaDisable(mfa.code.trim())
      setMfa({ secret: null, uri: null, code: '', codes: null, error: null, busy: false })
      window.location.reload()
    } catch (err) {
      setMfa((current) => ({ ...current, error: err?.message || 'Désactivation MFA impossible.' }))
    } finally {
      setMfa((current) => ({ ...current, busy: false }))
    }
  }

  return (
    <div className="admin-page admin-settings">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Plateforme · Configuration</p>
          <h1 className="admin-page__title">Paramètres</h1>
          <p className="admin-page__sub">
            Clés autorisées, typées et versionnées par le backend. Les secrets restent gérés par l’environnement.
          </p>
        </div>
        <button
          type="button"
          className="admin-btn admin-btn--ghost"
          onClick={resource.reload}
          disabled={resource.status === 'loading' || resource.status === 'refreshing'}
        >
          <Icon name="reconcile" size={16} />
          Actualiser
        </button>
      </header>

      {resource.status === 'loading' ? (
        <div className="admin-skeleton admin-skeleton--panel" aria-busy="true" />
      ) : resource.status === 'error' ? (
        <AdminPanelState
          title="Paramètres"
          message={operationsErrorMessage(resource.error, 'Les paramètres n’ont pas pu être chargés.')}
          tone="danger"
          actionLabel="Réessayer"
          onAction={resource.reload}
        />
      ) : (
        <>
          <section className="admin-card" aria-label="Paramètres plateforme">
            <header className="admin-card__head">
              <h2>Configuration courante</h2>
              <span className="admin-meta">{resource.data.allowedKeys.length} clé(s) autorisée(s)</span>
            </header>
            <ul className="admin-setting-list">
              {resource.data.allowedKeys.map((key) => (
                <li key={key} className="admin-setting-row">
                  <div>
                    <strong>{KEY_LABELS[key] || key}</strong>
                    <span>{formatValue(resource.data.settings[key])}</span>
                  </div>
                  {canWrite && !(resource.data.readOnlyKeys || []).includes(key) ? (
                    <button type="button" className="admin-btn admin-btn--ghost admin-btn--sm" onClick={() => startEdit(key)}>
                      Modifier
                    </button>
                  ) : (resource.data.readOnlyKeys || []).includes(key) ? (
                    <span className="admin-meta">Lecture seule</span>
                  ) : null}
                </li>
              ))}
            </ul>
          </section>
          {resource.data.note ? <p className="admin-hint">{resource.data.note}</p> : null}
        </>
      )}

          <section className="admin-card" aria-label="Sécurité du compte">
            <header className="admin-card__head">
              <h2>Authentification multifacteur</h2>
              <span className={`admin-status-pill admin-status-pill--${admin?.mfa_enabled ? 'ok' : 'muted'}`}>
                {admin?.mfa_enabled ? 'Activée' : 'Désactivée'}
              </span>
            </header>
            <p className="admin-hint">
              TOTP compatible Google Authenticator / Authy. Les codes de récupération sont affichés une seule fois.
            </p>
            {!admin?.mfa_enabled ? (
              <div className="admin-mfa-setup">
                {!mfa.secret ? (
                  <>
                    <label className="admin-field">
                      <span className="admin-field__label">Mot de passe actuel</span>
                      <input
                        className="admin-input"
                        type="password"
                        autoComplete="current-password"
                        value={mfa.password}
                        onChange={(e) => setMfa((current) => ({ ...current, password: e.target.value, error: null }))}
                        disabled={mfa.busy}
                      />
                      <span className="admin-field__hint">
                        Réauthentification obligatoire avant de configurer un nouveau facteur.
                      </span>
                    </label>
                    <button type="button" className="admin-btn admin-btn--ghost" onClick={setupMfa} disabled={mfa.busy || !mfa.password}>
                      Configurer la MFA
                    </button>
                  </>
                ) : (
                  <>
                    <p className="admin-modal__description">Secret à saisir dans votre application :</p>
                    <p className="admin-kv__mono">{mfa.secret}</p>
                    <label className="admin-field">
                      <span className="admin-field__label">Code à 6 chiffres</span>
                      <input className="admin-input" inputMode="numeric" maxLength={6} value={mfa.code} onChange={(e) => setMfa((current) => ({ ...current, code: e.target.value }))} />
                    </label>
                    <button type="button" className="admin-btn admin-btn--primary" onClick={enableMfa} disabled={mfa.busy || mfa.code.trim().length !== 6}>
                      Activer la MFA
                    </button>
                  </>
                )}
              </div>
            ) : (
              <div className="admin-mfa-setup">
                {mfa.codes ? (
                  <div>
                    <p className="admin-modal__description">Conservez ces codes de récupération :</p>
                    <ul className="admin-permission-list">
                      {mfa.codes.map((code) => (
                        <li key={code}><span className="admin-kv__mono">{code}</span></li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                <label className="admin-field">
                  <span className="admin-field__label">Code TOTP ou code de récupération</span>
                  <input className="admin-input" value={mfa.code} onChange={(e) => setMfa((current) => ({ ...current, code: e.target.value }))} />
                </label>
                <button type="button" className="admin-btn admin-btn--ghost" onClick={disableMfa} disabled={mfa.busy || !mfa.code.trim()}>
                  Désactiver la MFA
                </button>
              </div>
            )}
            {mfa.error ? <p className="admin-field__error" role="alert">{mfa.error}</p> : null}
          </section>

      <AdminActionDialog
        open={Boolean(editing)}
        title="Modifier un paramètre"
        description="La modification est validée par le backend, versionnée et journalisée."
        confirmLabel="Enregistrer"
        canConfirm={BOOLEAN_KEYS.has(editing) || String(value).trim().length > 0}
        pending={busy}
        error={error}
        onCancel={() => setEditing(null)}
        onConfirm={save}
      >
        <p className="admin-modal__description">{KEY_LABELS[editing] || editing}</p>
        {BOOLEAN_KEYS.has(editing) ? (
          <label className="admin-checkbox">
            <input type="checkbox" checked={value === true || value === 'true'} onChange={(e) => setValue(e.target.checked)} />
            Activé
          </label>
        ) : (
          <label className="admin-field">
            <span className="admin-field__label">Valeur</span>
            <input className="admin-input" value={typeof value === 'string' ? value : ''} onChange={(e) => setValue(e.target.value)} required />
          </label>
        )}
      </AdminActionDialog>
    </div>
  )
}
