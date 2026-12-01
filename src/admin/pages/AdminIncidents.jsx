import { useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { formatNumber } from '../../lib/format.js'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminPanelState, AdminStatCard } from '../components/index.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { operationsErrorMessage } from '../lib/adminOperations.js'

const SEVERITY_LABELS = { elevee: 'Élevée', moyenne: 'Moyenne', faible: 'Faible' }

export default function AdminIncidents() {
  const { api } = useAdminAuth()
  const [hours, setHours] = useState(72)
  const resource = useAdminResource(
    (signal) => api.incidentAnalytics({ hours }, { signal }),
    { deps: [hours] },
  )
  const items = resource.data?.items || []

  return (
    <div className="admin-page admin-incidents">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Technique · Alertes</p>
          <h1 className="admin-page__title">Alertes et incidents</h1>
          <p className="admin-page__sub">
            Signaux calculés à partir des journaux techniques existants. Aucun incident n’est inventé.
          </p>
        </div>
        <div className="admin-page__actions">
          <label className="admin-field admin-period__custom">
            <span className="sr-only">Fenêtre en heures</span>
            <select className="admin-input admin-select" value={hours} onChange={(e) => setHours(Number(e.target.value))}>
              <option value={24}>24 heures</option>
              <option value={72}>72 heures</option>
              <option value={168}>7 jours</option>
            </select>
          </label>
          <button type="button" className="admin-btn admin-btn--ghost" onClick={resource.reload} disabled={resource.status === 'loading' || resource.status === 'refreshing'}>
            <Icon name="reconcile" size={16} />
            Actualiser
          </button>
        </div>
      </header>

      {resource.status === 'loading' ? (
        <div className="admin-skeleton admin-skeleton--panel" aria-busy="true" />
      ) : resource.status === 'error' ? (
        <AdminPanelState title="Alertes et incidents" message={operationsErrorMessage(resource.error, 'Les signaux n’ont pas pu être chargés.')} tone="danger" actionLabel="Réessayer" onAction={resource.reload} />
      ) : (
        <>
          <section className="admin-grid admin-grid--kpi" aria-label="Signaux">
            <AdminStatCard label="Signaux actifs" value={formatNumber(items.length)} icon="bell" />
            <AdminStatCard label="Événements cumulés" value={formatNumber(items.reduce((sum, item) => sum + item.count, 0))} icon="reports" />
          </section>

          <section className="admin-card" aria-label="Liste des signaux">
            <header className="admin-card__head"><h2>Signaux détectés</h2><span className="admin-meta">Fenêtre : {hours} h</span></header>
            {items.length === 0 ? (
              <p className="admin-empty">Aucun signal technique détecté sur cette fenêtre.</p>
            ) : (
              <ul className="admin-incident-list">
                {items.map((item) => (
                  <li key={item.key}>
                    <div>
                      <strong>{item.category}</strong>
                      <span>{item.description} · source : {item.source}</span>
                    </div>
                    <span className={`admin-status-pill admin-status-pill--${item.severity === 'elevee' ? 'danger' : 'warn'}`}>
                      {SEVERITY_LABELS[item.severity] || item.severity}
                    </span>
                    <span className="admin-meta">{formatNumber(item.count)}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <p className="admin-hint">{resource.data.note}</p>
        </>
      )}
    </div>
  )
}
