import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { AdminPanelState } from '../components/index.js'

export default function AdminBilling() {
  const { api } = useAdminAuth()
  const resource = useAdminResource((s) => api.superadminBilling({ signal: s }))
  const data = resource.data
  return (
    <div className="admin-page">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Gestion · Facturation</p>
          <h1 className="admin-page__title">Facturation</h1>
          <p className="admin-page__sub">Statut honnête : aucun prestataire de paiement n’est intégré au projet. Les montants ci-dessous sont les montants assignés des plans actifs, jamais des encaissements confirmés.</p>
        </div>
        <button type="button" className="admin-btn admin-btn--ghost" onClick={resource.reload}><Icon name="reconcile" size={16} />Actualiser</button>
      </header>

      {resource.status === 'loading' ? <div className="admin-skeleton admin-skeleton--panel" aria-busy="true" /> : resource.status === 'error' ? <AdminPanelState title="Facturation" message={resource.error?.message || 'Chargement impossible.'} tone="danger" actionLabel="Réessayer" onAction={resource.reload} /> : data ? (
        <section className="admin-card" aria-label="Facturation">
          <header className="admin-card__head"><h2>Statut du prestataire</h2><span className="admin-status-pill admin-status-pill--warn">{data.status}</span></header>
          <dl className="admin-kv admin-kv--compact">
            <div><dt>Prestataire configuré</dt><dd>{data.provider_configured ? 'Oui' : 'Non'}</dd></div>
            <div><dt>Abonnements actifs</dt><dd>{data.counts?.active ?? 0}</dd></div>
            <div><dt>Essais</dt><dd>{data.counts?.trial ?? 0}</dd></div>
            <div><dt>Expirés</dt><dd>{data.counts?.expired ?? 0}</dd></div>
            <div><dt>Périodes terminées à clôturer</dt><dd>{data.counts?.expired_pending ?? 0}</dd></div>
            <div><dt>Montant assigné des actifs (XOF)</dt><dd>{data.assigned_amount_xof_active ?? 0}</dd></div>
          </dl>
          <p className="admin-hint">{data.message}</p>
          <p className="admin-hint">{data.note}</p>
          <p className="admin-hint">Aucun paiement n’est simulé comme réussi. Pour encaisser, brancher un prestataire réel (webhooks signés) puis journaliser chaque référence.</p>
        </section>
      ) : null}
    </div>
  )
}
