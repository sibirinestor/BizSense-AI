import { useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { formatNumber } from '../../lib/format.js'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminPanelState, AdminStatCard } from '../components/index.js'
import { AdminPeriodFilter } from '../components/AdminPeriodFilter.jsx'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { operationsErrorMessage } from '../lib/adminOperations.js'

const LABELS = {
  fr: 'Français',
  en: 'Anglais',
  ewe: 'Éwé',
  mina: 'Mina',
}

export default function AdminLanguages() {
  const { api } = useAdminAuth()
  const [days, setDays] = useState(30)
  const resource = useAdminResource(
    (signal) => api.languageAnalytics({ days }, { signal }),
    { deps: [days] },
  )
  const data = resource.data
  const total = Object.values(data?.counts || {}).reduce((sum, value) => sum + value, 0)

  return (
    <div className="admin-page admin-languages">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Pilotage · Langues</p>
          <h1 className="admin-page__title">Langues déclarées</h1>
          <p className="admin-page__sub">
            Répartition des langues déclarées par les commerçants sur la période sélectionnée.
          </p>
        </div>
        <button type="button" className="admin-btn admin-btn--ghost" onClick={resource.reload} disabled={resource.status === 'loading' || resource.status === 'refreshing'}>
          <Icon name="reconcile" size={16} />
          Actualiser
        </button>
      </header>

      <AdminPeriodFilter days={days} onChange={setDays} />

      {resource.status === 'loading' ? (
        <div className="admin-skeleton admin-skeleton--panel" aria-busy="true" />
      ) : resource.status === 'error' ? (
        <AdminPanelState title="Langues" message={operationsErrorMessage(resource.error, 'Les statistiques linguistiques n’ont pas pu être chargées.')} tone="danger" actionLabel="Réessayer" onAction={resource.reload} />
      ) : (
        <>
          <section className="admin-grid admin-grid--kpi" aria-label="Langues">
            <AdminStatCard label="Commerçants sur la période" value={formatNumber(total)} icon="users" />
            <AdminStatCard label="Français" value={formatNumber(data.counts.fr)} icon="help" />
            <AdminStatCard label="Anglais" value={formatNumber(data.counts.en)} icon="help" />
            <AdminStatCard label="Éwé" value={formatNumber(data.counts.ewe)} icon="help" />
            <AdminStatCard label="Mina" value={formatNumber(data.counts.mina)} icon="help" />
          </section>

          <section className="admin-card" aria-label="Détail par langue">
            <header className="admin-card__head"><h2>Répartition</h2><span className="admin-meta">{data.source}</span></header>
            <ul className="admin-breakdown">
              {Object.entries(data.counts || {}).map(([code, count]) => (
                <li key={code} className="admin-breakdown__row">
                  <div className="admin-breakdown__head">
                    <span className="admin-breakdown__label">{LABELS[code] || code}</span>
                    <span className="admin-breakdown__value">{formatNumber(count)}</span>
                  </div>
                </li>
              ))}
              {total === 0 ? <li className="admin-empty">Aucune donnée linguistique sur la période.</li> : null}
            </ul>
          </section>

          <p className="admin-hint">{data.note}</p>
        </>
      )}
    </div>
  )
}
