import { useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminPanelState } from '../components/index.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { operationsErrorMessage } from '../lib/adminOperations.js'

function downloadCsv(rows) {
  const header = ['section', 'indicateur', 'valeur']
  const lines = [header, ...rows].map((line) =>
    line.map((value) => `"${String(value ?? '').replaceAll('"', '""')}"`).join(','),
  )
  const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = 'bizsense-rapport-admin.csv'
  link.click()
  URL.revokeObjectURL(url)
}

export default function AdminReports() {
  const { api, hasPermission } = useAdminAuth()
  const [days, setDays] = useState(30)
  const canFinancial = hasPermission('admin:transaction:read')
  const canAudit = hasPermission('admin:audit:read')

  const financial = useAdminResource(
    (signal) => api.financialAnalytics({ days }, { signal }),
    { deps: [days], enabled: canFinancial },
  )
  const ai = useAdminResource(
    (signal) => api.aiAnalytics({ days }, { signal }),
    { deps: [days] },
  )
  const languages = useAdminResource(
    (signal) => api.languageAnalytics({ days }, { signal }),
    { deps: [days] },
  )
  const incidents = useAdminResource(
    (signal) => api.incidentAnalytics({ hours: days * 24 }, { signal }),
    { deps: [days], enabled: canAudit },
  )

  const rows = []
  if (financial.data) {
    for (const [key, value] of Object.entries(financial.data.counts || {})) rows.push(['finances', key, value])
    for (const [key, value] of Object.entries(financial.data.amounts || {})) rows.push(['finances', key, value])
  }
  if (ai.data) {
    for (const [key, value] of Object.entries(ai.data.by_status || {})) rows.push(['ia', key, value])
  }
  if (languages.data) {
    for (const [key, value] of Object.entries(languages.data.counts || {})) rows.push(['langues', key, value])
  }
  if (incidents.data) {
    for (const item of incidents.data.items || []) rows.push(['incidents', item.key, item.count])
  }

  const hasAnyData = rows.length > 0

  return (
    <div className="admin-page admin-reports">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Pilotage · Rapports</p>
          <h1 className="admin-page__title">Rapports</h1>
          <p className="admin-page__sub">
            Agrégats autorisés, exportables au format CSV. Aucune donnée personnelle n’est incluse.
          </p>
        </div>
        <div className="admin-page__actions">
          <label className="admin-field admin-period__custom">
            <span className="sr-only">Nombre de jours</span>
            <select className="admin-input admin-select" value={days} onChange={(e) => setDays(Number(e.target.value))}>
              <option value={7}>7 jours</option>
              <option value={30}>30 jours</option>
              <option value={90}>90 jours</option>
              <option value={365}>Année</option>
            </select>
          </label>
          {hasPermission('admin:report:read') ? (
            <button type="button" className="admin-btn admin-btn--ghost" onClick={() => api.downloadSuperadminReport(days)}>
              <Icon name="download" size={15} />
              CSV backend (auditée)
            </button>
          ) : null}
          <button type="button" className="admin-btn admin-btn--primary" disabled={!hasAnyData} onClick={() => downloadCsv(rows)}>
            <Icon name="download" size={15} />
            Exporter CSV
          </button>
        </div>
      </header>

      {!hasAnyData ? (
        <AdminPanelState title="Rapports" message="Aucun agrégat disponible avec vos permissions actuelles." />
      ) : (
        <section className="admin-card" aria-label="Aperçu des rapports">
          <header className="admin-card__head"><h2>Indicateurs exportables</h2><span className="admin-meta">{rows.length} ligne(s)</span></header>
          <ul className="admin-permission-list">
            {rows.slice(0, 40).map(([section, key, value], index) => (
              <li key={`${section}-${key}-${index}`}>
                <span className="admin-status-pill admin-status-pill--muted">{section} · {key}</span>
                <span className="admin-meta">{String(value)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {financial.status === 'error' ? <p className="admin-hint">{operationsErrorMessage(financial.error, 'Agrégats financiers indisponibles.')}</p> : null}
      {ai.status === 'error' ? <p className="admin-hint">{operationsErrorMessage(ai.error, 'Agrégats IA indisponibles.')}</p> : null}
      {languages.status === 'error' ? <p className="admin-hint">{operationsErrorMessage(languages.error, 'Statistiques linguistiques indisponibles.')}</p> : null}
      {incidents.status === 'error' ? <p className="admin-hint">{operationsErrorMessage(incidents.error, 'Signaux techniques indisponibles.')}</p> : null}
    </div>
  )
}
