import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminPanelState, AdminStatCard } from '../components/index.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { operationsErrorMessage } from '../lib/adminOperations.js'

const CHECK_LABELS = {
  cpu_usage: 'Utilisation CPU',
  memory_usage: 'Mémoire RAM',
  http_average_latency: 'Latence HTTP moyenne',
  sql_average_latency: 'Latence SQL moyenne',
  background_jobs: 'Tâches en arrière-plan',
  last_backup: 'Dernière sauvegarde',
}

export default function AdminMonitoring() {
  const { api } = useAdminAuth()
  const resource = useAdminResource((signal) => api.monitoring({ signal }))
  const unavailable = resource.data?.unavailable_metrics || []

  return (
    <div className="admin-page admin-monitoring">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Technique · Infrastructure</p>
          <h1 className="admin-page__title">Infrastructure</h1>
          <p className="admin-page__sub">
            État réel exposé par le backend. Les métriques non mesurées sont indiquées comme telles.
          </p>
        </div>
        <button type="button" className="admin-btn admin-btn--ghost" onClick={resource.reload} disabled={resource.status === 'loading' || resource.status === 'refreshing'}>
          <Icon name="reconcile" size={16} />
          Actualiser
        </button>
      </header>

      {resource.status === 'loading' ? (
        <div className="admin-skeleton admin-skeleton--panel" aria-busy="true" />
      ) : resource.status === 'error' ? (
        <AdminPanelState title="Infrastructure" message={operationsErrorMessage(resource.error, 'L’état du backend n’a pas pu être chargé.')} tone="danger" actionLabel="Réessayer" onAction={resource.reload} />
      ) : (
        <>
          <section className="admin-grid admin-grid--kpi" aria-label="Disponibilité">
            <AdminStatCard label="Base de données" value={resource.data.database.ok ? 'OK' : 'Indisponible'} icon="store" />
            <AdminStatCard label="Latence DB" value={`${resource.data.database.latency_ms} ms`} icon="reconcile" />
            <AdminStatCard label="Schéma" value={resource.data.schema.ok ? 'OK' : resource.data.schema.status} icon="shield" />
            <AdminStatCard label="Métriques indisponibles" value={unavailable.length} icon="reports" />
          </section>

          <section className="admin-card" aria-label="Métriques non disponibles">
            <header className="admin-card__head"><h2>Métriques non exposées</h2></header>
            <ul className="admin-check-list">
              {unavailable.map((key) => (
                <li key={key}>
                  <span>{CHECK_LABELS[key] || key}</span>
                  <span className="admin-status-pill admin-status-pill--muted">Non disponible</span>
                </li>
              ))}
            </ul>
            <p className="admin-hint">Aucune valeur n’est simulée.</p>
          </section>
        </>
      )}
    </div>
  )
}
