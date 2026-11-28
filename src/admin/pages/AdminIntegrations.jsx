import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminPanelState } from '../components/index.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { adminStatusLabel, adminStatusTone } from '../lib/adminDashboard.js'
import { operationsErrorMessage } from '../lib/adminOperations.js'

const SERVICE_LABELS = Object.freeze({
  whatsapp_cloud: 'WhatsApp Cloud',
  rodium: 'Rodium',
  transcription: 'Transcription',
  database: 'Base de données',
  backend_api: 'API backend',
  email: 'E-mail transactionnel',
})

function normalizeIntegrations(payload) {
  if (!payload || !Array.isArray(payload.services)) {
    throw new Error('Réponse d’intégration invalide.')
  }
  return {
    services: payload.services,
    note: typeof payload.note === 'string' ? payload.note : '',
  }
}

export default function AdminIntegrations() {
  const { api } = useAdminAuth()
  const resource = useAdminResource(
    (signal) => api.integrations({ signal }).then(normalizeIntegrations),
  )

  return (
    <div className="admin-page admin-integrations">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Services · Plateforme</p>
          <h1 className="admin-page__title">Intégrations</h1>
          <p className="admin-page__sub">
            État déclaré par le backend. Aucun appel externe n’est déclenché par cette consultation.
          </p>
        </div>
        <button
          type="button"
          className="admin-btn admin-btn--ghost"
          onClick={resource.reload}
          disabled={resource.status === 'loading' || resource.status === 'refreshing'}
        >
          <Icon name="reconcile" size={16} />
          Actualiser
        </button>
      </header>

      {resource.status === 'loading' ? (
        <div className="admin-table-skeleton" aria-busy="true">
          <span className="sr-only">Chargement des intégrations…</span>
          {[1, 2, 3, 4].map((row) => (
            <div key={row} className="admin-skeleton admin-skeleton--row" />
          ))}
        </div>
      ) : resource.status === 'error' ? (
        <AdminPanelState
          title="État des intégrations"
          message={operationsErrorMessage(resource.error, 'Les intégrations n’ont pas pu être chargées.')}
          tone="danger"
          actionLabel="Réessayer"
          onAction={resource.reload}
        />
      ) : (
        <>
          <section className="admin-panel" aria-label="Services configurés">
            <header className="admin-panel__head">
              <h2>Services</h2>
              <span className="admin-meta">{resource.data.services.length} service(s)</span>
            </header>
            <ul className="admin-service-list admin-service-list--page">
              {resource.data.services.map((service) => (
                <li key={service.service} className="admin-service">
                  <span className="admin-service__icon">
                    <Icon name="reconcile" size={16} />
                  </span>
                  <div className="admin-service__body">
                    <strong>{SERVICE_LABELS[service.service] || service.service}</strong>
                    <span>
                      {service.configured ? 'Configuré' : 'Non configuré'}
                      {service.last_check_at ? ` · vérifié le ${new Date(service.last_check_at).toLocaleString('fr-FR')}` : ''}
                      {service.last_error ? ` · ${service.last_error}` : ''}
                    </span>
                  </div>
                  <span className={`admin-status-pill admin-status-pill--${adminStatusTone(service.status)}`}>
                    {adminStatusLabel(service.status)}
                  </span>
                </li>
              ))}
            </ul>
          </section>
          {resource.data.note ? <p className="admin-hint">{resource.data.note}</p> : null}
        </>
      )}
    </div>
  )
}
