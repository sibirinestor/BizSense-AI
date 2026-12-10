import { useCallback, useEffect, useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { formatNumber } from '../../lib/format.js'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminActionDialog } from '../components/AdminActionDialog.jsx'
import { AdminPanelState, AdminReasonDialog, AdminStatCard } from '../components/index.js'
import { AdminLink } from '../components/AdminLink.jsx'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { useMerchantQueryParams } from '../hooks/useMerchantQueryParams.js'
import {
  adminEventStatusLabel,
  adminStatusTone,
  formatAdminDateTime,
} from '../lib/adminDashboard.js'
import {
  cleanMerchantReason,
  formatMerchantDate,
  merchantErrorMessage,
  merchantHref,
  merchantRoleLabel,
  merchantStatusLabel,
  merchantStatusTone,
  normalizeAuditPage,
  normalizeMerchant,
  normalizeMerchantDetail,
  statusActionErrorMessage,
} from '../lib/adminMerchants.js'

function DetailSkeleton() {
  return (
    <div className="admin-table-skeleton" aria-busy="true">
      <span className="sr-only">Chargement de la fiche commerçant…</span>
      {[1, 2, 3].map((row) => (
        <div key={row} className="admin-skeleton admin-skeleton--row" />
      ))}
    </div>
  )
}

function statusTone(status) {
  const normalized = String(status || '')
  if (normalized === 'success') return 'ok'
  if (['denied', 'failure', 'failed', 'error', 'blocked'].includes(normalized)) return 'danger'
  if (['processing', 'pending'].includes(normalized)) return 'warn'
  return adminStatusTone(normalized)
}

function HistoryPanel({ title, resource, emptyMessage, fields }) {
  if (resource.status === 'loading') {
    return (
      <section className="admin-panel" aria-label={title}>
        <header className="admin-panel__head"><h2>{title}</h2></header>
        <div className="admin-skeleton admin-skeleton--row" aria-busy="true" />
      </section>
    )
  }
  if (resource.status === 'error') {
    return (
      <AdminPanelState
        title={title}
        message={merchantErrorMessage(resource.error)}
        tone="danger"
        actionLabel="Réessayer"
        onAction={resource.reload}
      />
    )
  }
  const items = resource.data?.items || []
  if (!items.length) {
    return <AdminPanelState title={title} message={emptyMessage} />
  }

  return (
    <section className="admin-panel" aria-label={title}>
      <header className="admin-panel__head">
        <h2>{title}</h2>
        <span className="admin-meta">{formatNumber(resource.data.pagination.total)} entrée(s)</span>
      </header>
      <ul className="admin-detail-events">
        {items.map((item) => (
          <li key={item.id} className="admin-detail-event">
            <div className="admin-detail-event__head">
              <strong>{item.action}</strong>
              <span className={`admin-status-pill admin-status-pill--${statusTone(item.status)}`}>
                {adminEventStatusLabel(item.status)}
              </span>
            </div>
            <span className="admin-detail-event__meta">
              {fields.map((field) => (
                <span key={field.key}>{field.label} : {item[field.key] || '·'}</span>
              ))}
              <span>{formatAdminDateTime(item.created_at)}</span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

const STATUS_CONSEQUENCES = {
  suspended: [
    'Le commerçant ne peut plus se connecter à l’espace Web : la connexion est refusée et chaque requête authentifiée répond 403 tant que le compte est inactif.',
    'Les messages WhatsApp entrants ne sont plus traités : le commerçant reçoit un avis de suspension et aucune opération n’est enregistrée.',
    'Aucun mot de passe, aucune donnée de commerce et aucune transaction existante ne sont modifiés par cette action ; la réactivation rétablit l’accès.',
  ],
  active: [
    'Le compte redevient actif côté serveur : la connexion Web et le traitement des messages WhatsApp entrants redeviennent possibles.',
    'L’accès est réévalué à chaque requête ; aucun mot de passe n’est réinitialisé et aucune session administrative n’est créée pour le commerçant.',
  ],
}

export default function AdminMerchantDetail({ userId }) {
  const { api, hasPermission } = useAdminAuth()
  const { params } = useMerchantQueryParams()
  const backTo = merchantHref(params)
  const canWrite = hasPermission('admin:user:write')
  const canReadPhone = hasPermission('admin:pii:phone:read')
  const [statusAction, setStatusAction] = useState(null)
  const [revokeOpen, setRevokeOpen] = useState(false)
  const [revokedSessions, setRevokedSessions] = useState(false)
  const [confirmedStatus, setConfirmedStatus] = useState(null)
  const [phoneAction, setPhoneAction] = useState(false)
  const [phoneReason, setPhoneReason] = useState('')
  const [phoneResult, setPhoneResult] = useState(null)
  const [phoneError, setPhoneError] = useState(null)
  const [phoneBusy, setPhoneBusy] = useState(false)
  const [profileAction, setProfileAction] = useState(false)
  const [profileForm, setProfileForm] = useState({ display_name: '', preferred_locale: '' })
  const [profileError, setProfileError] = useState(null)
  const [profileBusy, setProfileBusy] = useState(false)

  useEffect(() => {
    setStatusAction(null)
    setRevokeOpen(false)
    setRevokedSessions(false)
    setConfirmedStatus(null)
  }, [userId])

  const detail = useAdminResource(
    (signal) => api.merchant(userId, { signal }).then(normalizeMerchantDetail),
    { deps: [userId] },
  )
  const security = useAdminResource(
    (signal) =>
      api
        .merchantSecurityEvents(userId, { page: 1, page_size: 8 }, { signal })
        .then((payload) => normalizeAuditPage(payload, ['resource_type', 'resource_id'])),
    { deps: [userId] },
  )
  const actions = useAdminResource(
    (signal) =>
      api
        .merchantAdminActions(userId, { page: 1, page_size: 8 }, { signal })
        .then((payload) => normalizeAuditPage(payload, ['actor_role'])),
    { deps: [userId] },
  )

  const reloadAll = useCallback(() => {
    detail.reload()
    security.reload()
    actions.reload()
  }, [detail.reload, security.reload, actions.reload])

  const refreshing = [detail, security, actions].some((resource) => resource.status === 'refreshing')

  async function confirmStatusAction(reason) {
    try {
      const result = await api.setMerchantStatus(userId, { status: statusAction, reason })
      const updated = normalizeMerchant(result)
      setConfirmedStatus(updated.is_active)
      setStatusAction(null)
      reloadAll()
    } catch (error) {
      throw new Error(statusActionErrorMessage(error))
    }
  }

  // Lot C : révocation des sessions marchandes existantes uniquement ;
  // n'altère ni le statut ni aucune donnée financière du compte.
  async function confirmRevokeSessions(reason) {
    try {
      await api.revokeMerchantSessions(userId, reason)
      setRevokedSessions(true)
      setRevokeOpen(false)
      reloadAll()
    } catch (error) {
      throw new Error(statusActionErrorMessage(error))
    }
  }

  function phoneReasonError() {
    try {
      cleanMerchantReason(phoneReason)
      return null
    } catch (error) {
      return error.message
    }
  }

  async function revealPhone() {
    setPhoneBusy(true)
    setPhoneError(null)
    try {
      const result = await api.merchantPhone(userId, phoneReason.trim())
      setPhoneResult(result)
      setPhoneAction(false)
      setPhoneReason('')
    } catch (error) {
      setPhoneError(error?.message || 'Impossible de consulter ce numéro.')
    } finally {
      setPhoneBusy(false)
    }
  }

  function openProfile() {
    setProfileForm({
      display_name: detail.data?.display_name || '',
      preferred_locale: detail.data?.preferred_locale || '',
    })
    setProfileError(null)
    setProfileAction(true)
  }

  async function saveProfile() {
    setProfileBusy(true)
    setProfileError(null)
    try {
      const payload = {}
      if (profileForm.display_name.trim()) payload.display_name = profileForm.display_name.trim()
      if (profileForm.preferred_locale.trim()) payload.preferred_locale = profileForm.preferred_locale.trim()
      await api.updateMerchantProfile(userId, payload)
      setProfileAction(false)
      reloadAll()
    } catch (error) {
      setProfileError(error?.message || 'Impossible de modifier ce profil.')
    } finally {
      setProfileBusy(false)
    }
  }

  return (
    <div className="admin-page admin-merchant-detail">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Activité · Commerçant</p>
          <h1 className="admin-page__title">Fiche commerçant</h1>
          <p className="admin-page__sub">
            Données fournies par l’administration. Le numéro de téléphone reste masqué.
          </p>
        </div>
        <div className="admin-merchant-detail__actions">
          <AdminLink to={backTo} className="admin-btn admin-btn--ghost">
            <Icon name="chevronLeft" size={15} />
            <span>Retour à la liste</span>
          </AdminLink>
          {canWrite && detail.data ? (
            <>
              <button
                type="button"
                className={`admin-btn ${detail.data.is_active ? 'admin-btn--warn' : 'admin-btn--ok'}`}
                onClick={() => {
                  setConfirmedStatus(null)
                  setStatusAction(detail.data.is_active ? 'suspended' : 'active')
                }}
                disabled={refreshing}
              >
                <Icon name="shield" size={15} />
                {detail.data.is_active ? 'Suspendre' : 'Réactiver'}
              </button>
              <button
                type="button"
                className="admin-btn admin-btn--ghost"
                onClick={() => { setRevokedSessions(false); setRevokeOpen(true) }}
                disabled={refreshing}
              >
                <Icon name="shield" size={15} />
                Révoquer les sessions
              </button>
            </>
          ) : null}
          <button
            type="button"
            className="admin-btn admin-btn--primary"
            onClick={reloadAll}
            disabled={detail.status === 'loading' || refreshing}
            aria-busy={refreshing || undefined}
          >
            <Icon name="reconcile" size={16} />
            Actualiser
          </button>
        </div>
      </header>

      {confirmedStatus !== null ? (
        <div className="admin-notice admin-notice--info" role="status">
          <Icon name="check" size={17} />
          <div>
            <strong>Statut confirmé par le serveur.</strong>
            <p>Le compte est désormais {confirmedStatus ? 'actif' : 'suspendu'}.</p>
          </div>
        </div>
      ) : null}

      {revokedSessions ? (
        <div className="admin-notice admin-notice--info" role="status">
          <Icon name="check" size={17} />
          <div>
            <strong>Sessions révoquées par le serveur.</strong>
            <p>Toutes les sessions marchandes existantes de ce compte sont invalides ; le statut du compte est inchangé.</p>
          </div>
        </div>
      ) : null}

      {detail.status === 'loading' ? (
        <DetailSkeleton />
      ) : detail.status === 'error' ? (
        <AdminPanelState
          title={detail.error?.status === 404 ? 'Commerçant introuvable' : 'Fiche commerçant'}
          message={merchantErrorMessage(detail.error)}
          tone="danger"
          actionLabel="Réessayer"
          onAction={detail.reload}
        />
      ) : (
        <DetailContent
          merchant={detail.data}
          security={security}
          actions={actions}
          actionsContext={{
            canWrite,
            canReadPhone,
            openProfile,
            phoneAction,
            setPhoneAction,
            phoneReason,
            setPhoneReason,
            phoneError,
            phoneResult,
            setPhoneError,
            setPhoneResult,
            phoneBusy,
            revealPhone,
            phoneReasonError,
            profileAction,
            setProfileAction,
            profileForm,
            setProfileForm,
            profileError,
            profileBusy,
            saveProfile,
          }}
        />
      )}

      <AdminReasonDialog
        open={Boolean(statusAction)}
        title={statusAction === 'suspended' ? 'Suspendre ce commerçant' : 'Réactiver ce commerçant'}
        description={
          statusAction === 'suspended'
            ? 'Cette action modifie le statut du compte après validation du serveur.'
            : 'Cette action rétablit le statut actif du compte après validation du serveur.'
        }
        consequences={statusAction ? STATUS_CONSEQUENCES[statusAction] : []}
        confirmLabel={statusAction === 'suspended' ? 'Confirmer la suspension' : 'Confirmer la réactivation'}
        onCancel={() => setStatusAction(null)}
        onConfirm={confirmStatusAction}
      />

      <AdminReasonDialog
        open={revokeOpen}
        title="Révoquer les sessions de ce commerçant"
        description="Toutes les sessions marchandes existantes du compte seront invalidées après validation du serveur."
        consequences={[
          'Le commerçant devra se reconnecter ; son mot de passe et son statut (actif ou suspendu) ne sont pas modifiés.',
          'Aucune donnée de commerce, vente, dépense ou solde n’est modifiée par cette action.',
          'L’action est journalisée avec son motif administratif.',
        ]}
        confirmLabel="Confirmer la révocation"
        onCancel={() => setRevokeOpen(false)}
        onConfirm={confirmRevokeSessions}
      />
    </div>
  )
}

function DetailContent({ merchant, security, actions, actionsContext }) {
  const {
    canWrite,
    canReadPhone,
    openProfile,
    phoneAction,
    setPhoneAction,
    phoneReason,
    setPhoneReason,
    phoneError,
    phoneResult,
    setPhoneError,
    setPhoneResult,
    phoneBusy,
    revealPhone,
    phoneReasonError,
    profileAction,
    setProfileAction,
    profileForm,
    setProfileForm,
    profileError,
    profileBusy,
    saveProfile,
  } = actionsContext
  const active = merchant.is_active ? 'active' : 'suspended'
  const businesses = merchant.businesses || []
  const identities = merchant.whatsapp_identities || []

  return (
    <>
      <section className="admin-grid admin-grid--detail-main">
        <div className="admin-card">
          <header className="admin-card__head">
            <h2>Informations générales</h2>
            <span className={`admin-status-pill admin-status-pill--${merchantStatusTone(active)}`}>
              {merchantStatusLabel(active)}
            </span>
            <div className="admin-row-actions">
              {canWrite ? (
                <button type="button" className="admin-btn admin-btn--ghost admin-btn--sm" onClick={openProfile}>
                  Modifier le profil
                </button>
              ) : null}
              {canReadPhone ? (
                <button type="button" className="admin-btn admin-btn--ghost admin-btn--sm" onClick={() => { setPhoneResult(null); setPhoneError(null); setPhoneReason(''); setPhoneAction(true) }}>
                  Voir le numéro
                </button>
              ) : null}
            </div>
          </header>
          <dl className="admin-kv admin-kv--detail">
            <div><dt>Nom affiché</dt><dd>{merchant.display_name || '·'}</dd></div>
            <div><dt>E-mail</dt><dd>{merchant.email || '·'}</dd></div>
            <div><dt>Rôle</dt><dd>{merchantRoleLabel(merchant.role)}</dd></div>
            <div><dt>Inscription</dt><dd>{formatMerchantDate(merchant.created_at)}</dd></div>
            <div><dt>Dernière activité</dt><dd>{formatMerchantDate(merchant.last_activity_at)}</dd></div>
            <div><dt>Compte vérifié</dt><dd>{merchant.is_verified ? 'Oui' : 'Non'}</dd></div>
            <div>
              <dt>Téléphone</dt>
              <dd className="admin-kv__mono">
                {merchant.phone_number || '·'}
                {merchant.phone_number ? <small> (masqué)</small> : null}
              </dd>
            </div>
          </dl>
          {phoneResult ? (
            <dl className="admin-kv admin-kv--detail">
              <div><dt>Téléphone complet</dt><dd>{phoneResult.phone_number || '·'}</dd></div>
              <div><dt>Téléphone canonicalisé</dt><dd>{phoneResult.phone_e164 || '·'}</dd></div>
              <div><dt>Identités WhatsApp</dt><dd>{formatNumber((phoneResult.whatsapp_identities || []).length)}</dd></div>
            </dl>
          ) : (
            <p className="admin-card__lead">
              Le numéro complet n’est affiché qu’après une consultation autorisée, avec motif et journalisation.
            </p>
          )}
        </div>

        <div className="admin-card">
          <header className="admin-card__head"><h2>Activité</h2></header>
          <div className="admin-kpi-column">
            <AdminStatCard label="Commerces" value={merchant.business_count} icon="store" />
            <AdminStatCard label="Opérations suivies" value={merchant.operations_count} icon="transactions" />
            <AdminStatCard label="Identités WhatsApp" value={identities.length} icon="whatsapp" />
          </div>
          <p className="admin-card__lead">
            Volumes réels fournis par l’API d’administration, sans calcul ni montant financier.
          </p>
        </div>
      </section>

      <section className="admin-grid admin-grid--detail-main">
        <div className="admin-card">
          <header className="admin-card__head">
            <h2>Commerces</h2>
            <span className="admin-meta">{formatNumber(businesses.length)}</span>
          </header>
          {businesses.length ? (
            <ul className="admin-detail-list">
              {businesses.map((business) => (
                <li key={business.id}>
                  <strong>{business.name}</strong>
                  <span>
                    {business.city || 'Ville non renseignée'} · {business.currency} · {formatMerchantDate(business.created_at)}
                  </span>
                  <span className="admin-detail-list__id">Réf. {business.id}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="admin-empty">Aucun commerce enregistré pour ce commerçant.</p>
          )}
        </div>

        <div className="admin-card">
          <header className="admin-card__head">
            <h2>Identités WhatsApp</h2>
            <span className="admin-meta">{formatNumber(identities.length)}</span>
          </header>
          {identities.length ? (
            <ul className="admin-detail-list">
              {identities.map((identity) => (
                <li key={identity.id}>
                  <strong>{identity.wa_id_e164 || identity.display_phone_number || 'Identifiant masqué'}</strong>
                  <span>
                    Masqué · {identity.verification_method || 'méthode inconnue'} · vérifié le{' '}
                    {formatMerchantDate(identity.verified_at)}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="admin-empty">Aucune identité WhatsApp liée à ce commerçant.</p>
          )}
        </div>
      </section>

      <section className="admin-grid admin-grid--detail-history">
        <HistoryPanel
          title="Événements de sécurité"
          resource={security}
          emptyMessage="Aucun événement de sécurité où ce commerçant est acteur."
          fields={[{ key: 'resource_type', label: 'Ressource' }, { key: 'resource_id', label: 'Identifiant' }]}
        />
        <HistoryPanel
          title="Actions administratives"
          resource={actions}
          emptyMessage="Aucune action d’administration visant ce compte."
          fields={[{ key: 'actor_role', label: 'Acteur' }]}
        />
      </section>

      <AdminActionDialog
        open={Boolean(phoneAction)}
        title="Consulter le numéro complet"
        description="Cette consultation sensible est réservée aux administrateurs autorisés et sera journalisée."
        confirmLabel="Consulter le numéro"
        canConfirm={!phoneReasonError()}
        pending={phoneBusy}
        error={phoneError || phoneReasonError()}
        onCancel={() => setPhoneAction(false)}
        onConfirm={revealPhone}
      >
        <label className="admin-field">
          <span className="admin-field__label">Motif administratif</span>
          <textarea className="admin-input admin-textarea" rows={3} value={phoneReason} onChange={(e) => setPhoneReason(e.target.value)} required />
          <span className="admin-field__hint">Au moins 15 caractères significatifs.</span>
        </label>
      </AdminActionDialog>

      <AdminActionDialog
        open={Boolean(profileAction)}
        title="Modifier le profil administratif"
        description="Seules les informations autorisées par l’API peuvent être modifiées. L’action est journalisée."
        confirmLabel="Enregistrer"
        canConfirm={Boolean(profileForm.display_name.trim() || profileForm.preferred_locale.trim())}
        pending={profileBusy}
        error={profileError}
        onCancel={() => setProfileAction(false)}
        onConfirm={saveProfile}
      >
        <label className="admin-field">
          <span className="admin-field__label">Nom affiché</span>
          <input className="admin-input" value={profileForm.display_name} onChange={(e) => setProfileForm((current) => ({ ...current, display_name: e.target.value }))} />
        </label>
        <label className="admin-field">
          <span className="admin-field__label">Langue préférée (code)</span>
          <input className="admin-input" placeholder="fr, en, mina…" value={profileForm.preferred_locale} onChange={(e) => setProfileForm((current) => ({ ...current, preferred_locale: e.target.value }))} />
        </label>
      </AdminActionDialog>
    </>
  )
}
