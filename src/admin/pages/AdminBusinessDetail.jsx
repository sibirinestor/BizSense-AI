import { Icon } from '../../components/Icon.jsx'
import { formatNumber } from '../../lib/format.js'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminLink } from '../components/AdminLink.jsx'
import { AdminPanelState, AdminStatCard } from '../components/index.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { formatAdminDateTime } from '../lib/adminDashboard.js'
import {
  formatMerchantDate,
  merchantDetailHref,
  merchantErrorMessage,
} from '../lib/adminMerchants.js'
import { ADMIN_BUSINESSES_PATH } from '../router/adminRoutes.js'

/**
 * Lot C — fiche commerce Super Admin, en lecture seule.
 * Consomme `GET /api/admin/superadmin/businesses/{id}` (permission
 * `admin:business:read`, téléphone masqué, aucun montant financier editable).
 * Aucune action d'écriture n'est exposée ici : ni vente, ni dépense, ni solde.
 */
export default function AdminBusinessDetail({ businessId }) {
  const { api } = useAdminAuth()
  const detail = useAdminResource(
    (signal) => api.superadminBusinessDetail(businessId, { signal }),
    { deps: [businessId] },
  )

  if (detail.status === 'loading') {
    return (
      <div className="admin-page">
        <div className="admin-table-skeleton" aria-busy="true">
          <span className="sr-only">Chargement de la fiche commerce…</span>
        </div>
      </div>
    )
  }

  if (detail.status === 'error') {
    return (
      <div className="admin-page admin-business-detail">
        <AdminPanelState
          title={detail.error?.status === 404 ? 'Commerce introuvable' : 'Fiche commerce'}
          message={merchantErrorMessage(detail.error)}
          tone="danger"
          actionLabel="Réessayer"
          onAction={detail.reload}
        />
      </div>
    )
  }

  const payload = detail.data || {}
  const general = payload.general || {}
  const users = payload.users || []
  const activity = payload.activity || {}
  const subscriptions = payload.subscription || []
  const history = payload.history || []
  const owner = users[0]

  return (
    <div className="admin-page admin-business-detail">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Activité · Commerce</p>
          <h1 className="admin-page__title">{general.name || 'Commerce'}</h1>
          <p className="admin-page__sub">
            Lecture seule — aucune transaction financière ne peut être modifiée depuis cette console.
          </p>
        </div>
        <div className="admin-merchant-detail__actions">
          <AdminLink to={ADMIN_BUSINESSES_PATH} className="admin-btn admin-btn--ghost">
            <Icon name="chevronLeft" size={15} />
            <span>Retour aux entreprises</span>
          </AdminLink>
          <button
            type="button"
            className="admin-btn admin-btn--primary"
            onClick={detail.reload}
            disabled={detail.status === 'refreshing'}
            aria-busy={detail.status === 'refreshing' || undefined}
          >
            <Icon name="reconcile" size={16} />
            Actualiser
          </button>
        </div>
      </header>

      <section className="admin-grid admin-grid--detail-main">
        <div className="admin-card">
          <header className="admin-card__head">
            <h2>Informations générales</h2>
            <span className="admin-status-pill admin-status-pill--muted">Réf. {general.id || businessId}</span>
          </header>
          <dl className="admin-kv admin-kv--detail">
            <div><dt>Ville</dt><dd>{general.city || '—'}</dd></div>
            <div><dt>Secteur</dt><dd>{general.sector || '—'}</dd></div>
            <div><dt>Devise</dt><dd>{general.currency || '—'}</dd></div>
            <div><dt>Créé le</dt><dd>{formatMerchantDate(general.created_at)}</dd></div>
            <div><dt>Statut</dt><dd>{general.status === 'active' ? 'Actif' : 'Suspendu'}</dd></div>
          </dl>
          {owner ? (
            <p className="admin-card__lead">
              Propriétaire :{' '}
              <AdminLink to={merchantDetailHref(owner.id)}>{owner.display_name || owner.email || '—'}</AdminLink>
              {owner.email ? ` · ${owner.email}` : ''} · téléphone {owner.phone_masked || 'masqué'}
            </p>
          ) : null}
        </div>

        <div className="admin-card">
          <header className="admin-card__head"><h2>Activité</h2></header>
          <div className="admin-kpi-column">
            <AdminStatCard label="Opérations suivies" value={activity.transactions_count ?? 0} icon="transactions" />
            <AdminStatCard label="Conversations" value={activity.conversations_count ?? 0} icon="whatsapp" />
          </div>
          <p className="admin-card__lead">
            Dernière opération : {formatAdminDateTime(activity.last_transaction_at)}.
            {' '}{payload.note || ''}
          </p>
        </div>
      </section>

      <section className="admin-grid admin-grid--detail-main">
        <div className="admin-card">
          <header className="admin-card__head"><h2>Abonnements</h2></header>
          {subscriptions.length ? (
            <ul className="admin-detail-list">
              {subscriptions.map((sub) => (
                <li key={sub.id}>
                  <strong>{sub.plan_code || 'Plan'}</strong>
                  <span>
                    {sub.status || '—'} · source {sub.source || '—'} · fin{' '}
                    {formatAdminDateTime(sub.current_period_end)}
                  </span>
                  <span className="admin-detail-list__id">
                    Montant du plan : {typeof sub.amount_xof === 'number' ? formatNumber(sub.amount_xof) : '—'} XOF
                    {' '}(assignation manuelle, jamais un encaissement confirmé)
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="admin-empty">Aucun abonnement enregistré pour ce commerce.</p>
          )}
        </div>

        <div className="admin-card">
          <header className="admin-card__head"><h2>Historique récent</h2></header>
          {history.length ? (
            <ul className="admin-detail-events">
              {history.map((entry) => (
                <li key={entry.id} className="admin-detail-event">
                  <div className="admin-detail-event__head">
                    <strong>{entry.action}</strong>
                    <span className="admin-status-pill admin-status-pill--muted">{entry.status || '—'}</span>
                  </div>
                  <span className="admin-detail-event__meta">
                    <span>{entry.actor_role || '—'}</span>
                    <span>{formatAdminDateTime(entry.created_at)}</span>
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="admin-empty">Aucun événement récent pour ce commerce.</p>
          )}
        </div>
      </section>
    </div>
  )
}

