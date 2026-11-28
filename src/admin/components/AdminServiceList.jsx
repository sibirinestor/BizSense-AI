import { Icon } from '../../components/Icon.jsx'
import { AdminPanelState } from './AdminPanelState.jsx'

const STATUS_LABELS = {
  available: 'Disponible',
  configured_unverified: 'Configuré, non vérifié',
  unavailable: 'Indisponible',
  not_configured: 'Non configuré',
}

function statusLabel(status) {
  return STATUS_LABELS[status] || 'Statut inconnu'
}

export function AdminServiceList({ title, services, refreshAction }) {
  if (!services?.length) {
    return <AdminPanelState title={title} message="Aucun service configuré pour le moment." />
  }

  return (
    <section className="admin-panel" aria-labelledby={`admin-services-${title.replace(/\W+/g, '-')}`}>
      <header className="admin-panel__head">
        <h2 id={`admin-services-${title.replace(/\W+/g, '-')}`}>{title}</h2>
        {refreshAction ? (
          <button type="button" className="admin-btn admin-btn--ghost" onClick={refreshAction}>
            <Icon name="reconcile" size={15} />
            Actualiser
          </button>
        ) : null}
      </header>
      <ul className="admin-service-list">
        {services.map((service) => (
          <li key={service.service} className="admin-service">
            <span className="admin-service__icon">
              <Icon name="reconcile" size={16} />
            </span>
            <div className="admin-service__body">
              <strong>{service.service}</strong>
              <span>
                {service.status === 'available'
                  ? 'Disponible'
                  : service.status === 'configured_unverified'
                    ? 'Configuré, non vérifié'
                    : service.status === 'unavailable'
                      ? 'Indisponible'
                      : 'Non configuré'}
                {service.configured ? ' — configuré' : ''}
              </span>
            </div>
            <span className={`admin-status-pill admin-status-pill--${service.status === 'available' ? 'ok' : service.status === 'unavailable' ? 'danger' : service.status === 'configured_unverified' ? 'warn' : 'muted'}`}>
              {statusLabel(service.status)}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}
