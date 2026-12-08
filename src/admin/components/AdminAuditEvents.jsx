import { Icon } from '../../components/Icon.jsx'
import { formatNumber } from '../../lib/format.js'
import { adminEventStatusLabel, adminStatusTone, formatAdminDateTime } from '../lib/adminDashboard.js'
import { AdminPanelState } from './AdminPanelState.jsx'

export function AdminAuditEvents({ title, events, total, refreshAction }) {
  if (!events?.length) {
    return <AdminPanelState title={title} message="Aucun événement de sécurité récent." />
  }

  return (
    <section className="admin-panel" aria-labelledby={`admin-events-${title.replace(/\W+/g, '-')}`}>
      <header className="admin-panel__head">
        <h2 id={`admin-events-${title.replace(/\W+/g, '-')}`}>{title}</h2>
        <span className="admin-meta">{formatNumber(total)} événement(s) recensés</span>
        {refreshAction ? (
          <button type="button" className="admin-btn admin-btn--ghost" onClick={refreshAction}>
            <Icon name="reports" size={15} />
            Actualiser
          </button>
        ) : null}
      </header>
      <ul className="admin-event-list">
        {events.map((event) => (
          <li key={event.id || `${event.action}-${event.created_at}-${event.actor_role}`} className="admin-event">
            <span
              className={`admin-status-pill admin-status-pill--${adminStatusTone(event.status)}`}
            >
              {adminEventStatusLabel(event.status)}
            </span>
            <div className="admin-event__body">
              <strong>{event.action}</strong>
              <span className="admin-event__meta">
                <span className="admin-event__badge">{event.actor_role || '·'}</span>
                {formatAdminDateTime(event.created_at)}
              </span>
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}
