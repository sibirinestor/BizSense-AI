import { useCallback, useEffect, useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { formatNumber } from '../../lib/format.js'
import { useAdminAuth } from '../auth/useAdminAuth.js'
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
                <span key={field.key}>{field.label} : {item[field.key] || '—'}</span>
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
  const [statusAction, setStatusAction] = useState(null)
  const [confirmedStatus, setConfirmedStatus] = useState(null)

  useEffect(() => {
    setStatusAction(null)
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
        <DetailContent merchant={detail.data} security={security} actions={actions} />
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
    </div>
  )
}

function DetailContent({ merchant, security, actions }) {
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
          </header>
          <dl className="admin-kv admin-kv--detail">
            <div><dt>Nom affiché</dt><dd>{merchant.display_name || '—'}</dd></div>
            <div><dt>E-mail</dt><dd>{merchant.email || '—'}</dd></div>
            <div><dt>Rôle</dt><dd>{merchantRoleLabel(merchant.role)}</dd></div>
            <div><dt>Inscription</dt><dd>{formatMerchantDate(merchant.created_at)}</dd></div>
            <div><dt>Dernière activité</dt><dd>{formatMerchantDate(merchant.last_activity_at)}</dd></div>
            <div><dt>Compte vérifié</dt><dd>{merchant.is_verified ? 'Oui' : 'Non'}</dd></div>
            <div>
              <dt>Téléphone</dt>
              <dd className="admin-kv__mono">
                {merchant.phone_number || '—'}
                {merchant.phone_number ? <small> (masqué)</small> : null}
              </dd>
            </div>
          </dl>
          <p className="admin-card__lead">
            Le numéro complet n’est pas exposé par cette fiche. Aucune action PII n’est disponible ici.
          </p>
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
    </>
  )
}
