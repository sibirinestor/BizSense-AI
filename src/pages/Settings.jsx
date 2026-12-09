import { useEffect, useState } from 'react'
import { Icon } from '../components/Icon.jsx'
import { PageHeader, Toggle } from '../components/ui.jsx'
import VerificationPanel from '../components/VerificationPanel.jsx'
import ShopPhoto from '../components/ShopPhoto.jsx'
import { useRouter } from '../lib/router.jsx'
import { useStore } from '../lib/store.jsx'
import { notificationsApi } from '../lib/api.js'

const TABS = [
  { key: 'profil', label: 'Profil du commerce' },
  { key: 'preferences', label: 'Préférences' },
  { key: 'equipe', label: 'Équipe et accès' },
  { key: 'securite', label: 'Sécurité' },
]

const BUSINESS_TYPES = [
  'Commerce indépendant',
  'Boutique de quartier',
  'Alimentation générale',
  'Restauration',
  'Autre',
]

export default function Settings() {
  const store = useStore()
  const {
    business,
    settings,
    user,
    dispatch,
    notify,
    lastSaved,
    isLive,
    auth,
    saveLocalPreferences,
  } = store
  const { query } = useRouter()

  // Le backend exige un mot de passe dès qu'un e-mail est fourni à l'inscription.
  // Sans e-mail, le compte marchand se connecte uniquement par code WhatsApp :
  // on n'annonce donc jamais une protection par mot de passe inexistante.
  const usesPasswordLogin = Boolean(auth.user?.email)

  const [tab, setTab] = useState(TABS.some((t) => t.key === query.tab) ? query.tab : 'profil')
  const [form, setForm] = useState({
    name: business.name,
    type: business.type,
    city: business.city,
    neighborhood: business.neighborhood,
    phone: business.phone,
    currency: business.currency,
    language: business.language,
    timezone: business.timezone,
  })
  const [prefs, setPrefs] = useState(settings)
  const [notificationPrefs, setNotificationPrefs] = useState(null)
  const [notificationPrefsError, setNotificationPrefsError] = useState('')
  const [notificationPrefsSaving, setNotificationPrefsSaving] = useState(false)

  useEffect(() => {
    if (!isLive) return
    let cancelled = false
    setNotificationPrefsError('')
    notificationsApi
      .getPreferences()
      .then((result) => {
        if (!cancelled) setNotificationPrefs(result)
      })
      .catch((error) => {
        if (!cancelled) setNotificationPrefsError(error?.message || 'Impossible de charger les préférences.')
      })
    return () => {
      cancelled = true
    }
  }, [isLive])

  const dirty =
    JSON.stringify(form) !==
      JSON.stringify({
        name: business.name,
        type: business.type,
        city: business.city,
        neighborhood: business.neighborhood,
        phone: business.phone,
        currency: business.currency,
        language: business.language,
        timezone: business.timezone,
      }) || JSON.stringify(prefs) !== JSON.stringify(settings)

  function update(key, value) {
    setForm((prev) => ({ ...prev, [key]: value }))
  }

  function save() {
    dispatch({ type: 'save-settings', payload: { business: form, settings: prefs } })
    notify('Modifications enregistrées', 'Vos réglages s’appliquent immédiatement.')
  }

  function togglePref(key, value) {
    const next = { ...prefs, [key]: value }
    setPrefs(next)
    if (isLive) {
      saveLocalPreferences(next)
      notify('Préférence enregistrée', 'Ce réglage reste sur cet appareil.')
    }
  }

  function cancel() {
    setForm({
      name: business.name,
      type: business.type,
      city: business.city,
      neighborhood: business.neighborhood,
      phone: business.phone,
      currency: business.currency,
      language: business.language,
      timezone: business.timezone,
    })
    setPrefs(settings)
  }

  return (
    <>
      <PageHeader
        eyebrow="Paramètres"
        title="Faites de BizSense le vôtre."
        subtitle="Gérez votre commerce, vos préférences et les accès de votre équipe."
      />

      <div className="settings-tabs" role="tablist" aria-label="Sections des paramètres">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={tab === t.key}
            className={`seg${tab === t.key ? ' is-active' : ''}`}
            onClick={() => setTab(t.key)}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="settings-grid mt-gap">
        <div className="stack-gap">
          {tab === 'profil' && (
            <section className="card" aria-labelledby="profil-title">
              <figure className="settings-cover">
                <ShopPhoto
                  src="/media/commercante-about.jpg"
                  width={1200}
                  height={1800}
                  alt="Profil d’une commerçante aux tresses blondes au marché."
                  className="settings-cover__img"
                />
                <figcaption>Photo d’illustration de couverture</figcaption>
              </figure>
              <h2 className="card-title" id="profil-title">
                Les détails qui vous ressemblent.
              </h2>
              <p className="card-sub">Ces informations apparaissent dans vos rapports et vos résumés.</p>

              {isLive ? (
                <div className="form-grid" style={{ marginTop: 16 }}>
                  <div className="field field--full">
                    <span className="field-label">Nom affiché</span>
                    <p className="cell-strong">{auth.user?.display_name || 'Non renseigné'}</p>
                  </div>
                  <div className="field">
                    <span className="field-label">Adresse e-mail</span>
                    <p className="cell-strong">{auth.user?.email || 'Non renseigné'}</p>
                  </div>
                  <div className="field field--full">
                    <label htmlFor="biz-name">Nom du commerce</label>
                    <input id="biz-name" className="input" value={business.name} disabled />
                  </div>
                  <div className="field">
                    <label htmlFor="biz-type">Type de commerce</label>
                    <input id="biz-type" className="input" value={business.type} disabled />
                  </div>
                  <div className="field">
                    <label htmlFor="biz-city">Ville</label>
                    <input id="biz-city" className="input" value={business.city} disabled />
                  </div>
                  <div className="field">
                    <label htmlFor="biz-phone">Numéro de téléphone</label>
                    <input
                      id="biz-phone"
                      className="input"
                      value={auth.user?.phone_number || business.phone}
                      disabled
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="biz-hood">Quartier</label>
                    <input id="biz-hood" className="input" value={business.neighborhood} disabled />
                  </div>
                  <p className="tiny" style={{ gridColumn: '1 / -1' }}>
                    Ces informations sont en lecture seule pour le moment. Pour les modifier,
                    contactez l’équipe BizSense.
                  </p>
                </div>
              ) : (
              <div className="form-grid">
                <div className="field field--full">
                  <label htmlFor="biz-name">Nom du commerce</label>
                  <input
                    id="biz-name"
                    className="input"
                    value={form.name}
                    onChange={(e) => update('name', e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="biz-type">Type de commerce</label>
                  <select
                    id="biz-type"
                    className="select"
                    value={form.type}
                    onChange={(e) => update('type', e.target.value)}
                  >
                    {BUSINESS_TYPES.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="biz-city">Ville</label>
                  <input
                    id="biz-city"
                    className="input"
                    value={form.city}
                    onChange={(e) => update('city', e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="biz-phone">Numéro de téléphone</label>
                  <input
                    id="biz-phone"
                    className="input"
                    value={form.phone}
                    onChange={(e) => update('phone', e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="biz-hood">Quartier</label>
                  <input
                    id="biz-hood"
                    className="input"
                    value={form.neighborhood}
                    onChange={(e) => update('neighborhood', e.target.value)}
                  />
                </div>
              </div>
              )}
            </section>
          )}

          {tab === 'preferences' && (
            <section className="card" aria-labelledby="prefs-title">
              <h2 className="card-title" id="prefs-title">
                Local par défaut.
              </h2>
              <p className="card-sub">Vos montants, votre langue, votre heure.</p>

              {isLive && (
                <p className="tiny" style={{ marginTop: 10 }}>
                  Ces préférences restent sur cet appareil pour le moment.
                </p>
              )}

              <div className="form-grid">
                <div className="field">
                  <label htmlFor="pref-currency">Devise</label>
                  <select
                    id="pref-currency"
                    className="select"
                    value={form.currency}
                    disabled={isLive}
                    onChange={(e) => update('currency', e.target.value)}
                  >
                    <option value="FCFA (XOF)">FCFA</option>
                    <option value="EUR (€)">Euro (€)</option>
                    <option value="USD ($)">Dollar ($)</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="pref-language">Langue</label>
                  <select
                    id="pref-language"
                    className="select"
                    value={form.language}
                    disabled={isLive}
                    onChange={(e) => update('language', e.target.value)}
                  >
                    <option value="Français">Français</option>
                    <option value="English">English</option>
                  </select>
                </div>
                <div className="field field--full">
                  <label htmlFor="pref-tz">Fuseau horaire</label>
                  <select
                    id="pref-tz"
                    className="select"
                    value={form.timezone}
                    disabled={isLive}
                    onChange={(e) => update('timezone', e.target.value)}
                  >
                    <option value="Africa/Lomé">Lomé (GMT)</option>
                    <option value="Africa/Accra">Accra (GMT)</option>
                    <option value="Africa/Lagos">Lagos (GMT+1)</option>
                    <option value="Europe/Paris">Paris (GMT+1)</option>
                  </select>
                </div>
              </div>

              <p className="tiny" style={{ marginTop: 18 }}>
                Les montants s’affichent en {form.currency.split(' ')[0]}. Les heures suivent
                votre fuseau horaire.
              </p>

              {isLive && (
                <div className="card" style={{ marginTop: 16 }}>
                  <h3 className="card-title">Notifications</h3>
                  <p className="card-sub">Préférences réelles chargées depuis le backend.</p>
                  {notificationPrefsError && (
                    <p className="tiny" style={{ color: 'var(--danger, #b00020)', marginTop: 8 }}>
                      {notificationPrefsError}
                    </p>
                  )}
                  {!notificationPrefs && !notificationPrefsError && (
                    <p className="tiny" style={{ marginTop: 8 }}>Chargement…</p>
                  )}
                  {notificationPrefs && (
                    <div style={{ marginTop: 12, display: 'grid', gap: 10 }}>
                      <label className="toggle-row" style={{ alignItems: 'center' }}>
                        <span>Bilan journalier</span>
                        <input
                          type="checkbox"
                          checked={notificationPrefs.daily_report_enabled}
                          disabled={notificationPrefsSaving}
                          onChange={async (e) => {
                            const next = { ...notificationPrefs, daily_report_enabled: e.target.checked }
                            setNotificationPrefs(next)
                            setNotificationPrefsSaving(true)
                            try {
                              const saved = await notificationsApi.updatePreferences({
                                daily_report_enabled: e.target.checked,
                              })
                              setNotificationPrefs(saved)
                            } catch (error) {
                              setNotificationPrefs(notificationPrefs)
                              setNotificationPrefsError(error?.message || 'Échec de la mise à jour.')
                            } finally {
                              setNotificationPrefsSaving(false)
                            }
                          }}
                        />
                      </label>
                      <label className="toggle-row" style={{ alignItems: 'center' }}>
                        <span>Rapport hebdomadaire</span>
                        <input
                          type="checkbox"
                          checked={notificationPrefs.weekly_report_enabled}
                          disabled={notificationPrefsSaving}
                          onChange={async (e) => {
                            const previous = notificationPrefs
                            setNotificationPrefs({ ...previous, weekly_report_enabled: e.target.checked })
                            setNotificationPrefsSaving(true)
                            try {
                              const saved = await notificationsApi.updatePreferences({
                                weekly_report_enabled: e.target.checked,
                              })
                              setNotificationPrefs(saved)
                            } catch (error) {
                              setNotificationPrefs(previous)
                              setNotificationPrefsError(error?.message || 'Échec de la mise à jour.')
                            } finally {
                              setNotificationPrefsSaving(false)
                            }
                          }}
                        />
                      </label>
                      <label className="toggle-row" style={{ alignItems: 'center' }}>
                        <span>Rapport mensuel</span>
                        <input
                          type="checkbox"
                          checked={notificationPrefs.monthly_report_enabled}
                          disabled={notificationPrefsSaving}
                          onChange={async (e) => {
                            const previous = notificationPrefs
                            setNotificationPrefs({ ...previous, monthly_report_enabled: e.target.checked })
                            setNotificationPrefsSaving(true)
                            try {
                              const saved = await notificationsApi.updatePreferences({
                                monthly_report_enabled: e.target.checked,
                              })
                              setNotificationPrefs(saved)
                            } catch (error) {
                              setNotificationPrefs(previous)
                              setNotificationPrefsError(error?.message || 'Échec de la mise à jour.')
                            } finally {
                              setNotificationPrefsSaving(false)
                            }
                          }}
                        />
                      </label>
                      <p className="tiny">
                        Canaux disponibles : {(notificationPrefs.channels || []).join(', ') || 'aucun'}.
                      </p>
                    </div>
                  )}
                </div>
              )}
            </section>
          )}

          {tab === 'equipe' && (
            <section className="card" aria-labelledby="team-title">
              <h2 className="card-title" id="team-title">
                Qui accède à votre boutique.
              </h2>
              <p className="card-sub">Un accès clair, limité aux personnes de confiance.</p>

              <div className="toggle-row" style={{ alignItems: 'center', marginTop: 10 }}>
                <div className="row" style={{ gap: 12 }}>
                  <span
                    className="workspace__icon"
                    style={{ background: 'var(--green-050)', fontWeight: 800, fontSize: 12 }}
                  >
                    {user.initials}
                  </span>
                  <div>
                    <p className="toggle-row__title">{user.name}</p>
                    <p className="toggle-row__text">Propriétaire · accès complet</p>
                  </div>
                </div>
                <span className="badge badge--ok">Vous</span>
              </div>

              <div style={{ marginTop: 18, display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                <button type="button" className="btn btn--soft" disabled>
                  <Icon name="plus" size={13} />
                  Inviter un membre
                </button>
                <span className="tiny">L’invitation de membres sera disponible prochainement.</span>
              </div>

              <p className="tiny" style={{ marginTop: 18 }}>
                Seules les personnes invitées voient les informations financières de {business.name}.
              </p>
            </section>
          )}

          {tab === 'securite' && (
            <section className="card" aria-labelledby="security-title">
              <h2 className="card-title" id="security-title">
                Vos données, protégées.
              </h2>
              <p className="card-sub">Ce que BizSense met en place pour votre tranquillité.</p>

              <div style={{ marginTop: 16 }}>
                <VerificationPanel
                  title="Vérifier votre identité"
                  channels={['email', 'whatsapp']}
                  email={auth.user?.email}
                  phone={auth.user?.phone_e164 || auth.user?.phone_number}
                  defaultChannel={auth.user?.email ? 'email' : 'whatsapp'}
                />
              </div>

              <div style={{ marginTop: 12 }}>
                {(isLive
                  ? [
                      ['shield', 'Connexion sécurisée', 'Votre session est protégée et expire automatiquement.'],
                      ['users', 'Données privées', 'Chaque commerce ne voit que ses propres informations.'],
                      ...(usesPasswordLogin
                        ? [
                            [
                              'checkDouble',
                              'Mot de passe protégé',
                              'Votre mot de passe est chiffré et n’est jamais visible.',
                            ],
                          ]
                        : [
                            [
                              'checkDouble',
                              'Connexion par code WhatsApp',
                              'Vous vous connectez avec un code à usage unique envoyé sur WhatsApp. Aucun mot de passe n’est stocké pour votre compte.',
                            ],
                          ]),
                    ]
                  : [
                      ['shield', 'Protection des données', 'Vos informations sont protégées et accessibles uniquement aux personnes autorisées.'],
                      ['users', 'Accès limité', 'Seules les personnes invitées accèdent aux informations financières de la boutique.'],
                      ['checkDouble', 'Sauvegardes régulières', 'Une copie de votre registre est conservée chaque jour.'],
                    ]
                ).map(([icon, title, text]) => (
                  <div className="toggle-row" key={title} style={{ alignItems: 'flex-start' }}>
                    <div className="row" style={{ gap: 12, alignItems: 'flex-start' }}>
                      <span className="op__icon" style={{ marginTop: 2 }}>
                        <Icon name={icon} size={16} />
                      </span>
                      <div>
                        <p className="toggle-row__title">{title}</p>
                        <p className="toggle-row__text" style={{ maxWidth: 420 }}>{text}</p>
                      </div>
                    </div>
                  </div>
                ))}
              </div>

              <p className="tiny" style={{ marginTop: 18 }}>
                {isLive
                  ? 'Vos informations sont protégées à chaque connexion.'
                  : 'Dernière vérification de sécurité : 15 nov. 2026 à 07:40.'}
              </p>
            </section>
          )}

          {!isLive && (
          <section className="settings-save">
            <span className="settings-save__note">Dernière mise à jour : {lastSaved}</span>
            <div className="settings-save__actions">
              <button type="button" className="btn btn--soft" onClick={cancel} disabled={!dirty}>
                Annuler
              </button>
              <button type="button" className="btn btn--primary" onClick={save} disabled={!dirty}>
                Enregistrer
              </button>
            </div>
          </section>
          )}
        </div>

        <div className="stack-gap">
          <section className="card" aria-labelledby="nudges-title">
            <h2 className="card-title" id="nudges-title" style={{ fontSize: 19 }}>
              Le bon rappel.
            </h2>
            <p className="card-sub">Restez informé, sans le bruit.</p>

            <div style={{ marginTop: 8 }}>
              <div className="toggle-row">
                <div>
                  <p className="toggle-row__title">Résumés hebdomadaires</p>
                  <p className="toggle-row__text">Chaque lundi à 08:00</p>
                </div>
                <Toggle
                  checked={prefs.weeklySummaries}
                  onChange={(v) => togglePref('weeklySummaries', v)}
                  label="Résumés hebdomadaires"
                />
              </div>
              <div className="toggle-row">
                <div>
                  <p className="toggle-row__title">Alertes de crédits en retard</p>
                  <p className="toggle-row__text">Un rappel pour vous, pas pour votre client</p>
                </div>
                <Toggle
                  checked={prefs.overdueAlerts}
                  onChange={(v) => togglePref('overdueAlerts', v)}
                  label="Alertes de crédits en retard"
                />
              </div>
              {isLive && (
                <p className="tiny" style={{ marginTop: 12 }}>
                  Ces préférences restent sur cet appareil. L’envoi automatique arrive bientôt.
                </p>
              )}
              <div className="toggle-row">
                <div>
                  <p className="toggle-row__title">Rappels de clôture</p>
                  <p className="toggle-row__text">Chaque jour à 19:00</p>
                </div>
                <Toggle
                  checked={prefs.reconciliationReminders}
                  onChange={(v) => togglePref('reconciliationReminders', v)}
                  label="Rappels de clôture"
                />
              </div>
            </div>
          </section>

          <section className="card card--dark" aria-labelledby="data-title">
            <span className="insight__badge" style={{ display: 'inline-flex' }}>
              Vos données, protégées
            </span>
            <h2 className="card-title" id="data-title" style={{ color: '#fff', marginTop: 16, fontSize: 22 }}>
              La tranquillité d’esprit,
              <br />
              incluse.
            </h2>
            <p style={{ fontSize: 12, color: 'var(--on-dark-muted)', marginTop: 10, lineHeight: 1.55 }}>
              {isLive
                ? 'Votre espace est privé. L’invitation de membres arrive bientôt.'
                : 'Seules les personnes que vous invitez peuvent accéder aux informations financières de votre boutique.'}
            </p>
            <button
              type="button"
              className="btn btn--light btn--block"
              style={{ marginTop: 18 }}
              onClick={() => setTab('equipe')}
            >
              Gérer les accès
              <Icon name="arrowRight" size={13} />
            </button>
          </section>
        </div>
      </div>
    </>
  )
}
