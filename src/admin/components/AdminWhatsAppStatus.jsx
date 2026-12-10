import { Icon } from '../../components/Icon.jsx'
import { formatAdminDateTime } from '../lib/adminDashboard.js'
import { AdminPanelState } from './AdminPanelState.jsx'

export function AdminWhatsAppStatus({ data, refreshAction }) {
  if (!data) return null

  const counts = data.counts || {}

  return (
    <section className="admin-panel admin-panel--wa admin-whatsapp-status" aria-label="Supervision WhatsApp">
      <header className="admin-panel__head">
        <h2>WhatsApp</h2>
        <span className={`admin-badge admin-badge--${data.cloud_configured ? 'ok' : 'muted'}`}>
          {data.provider || 'simulated'}
        </span>
        {refreshAction ? (
          <button type="button" className="admin-btn admin-btn--ghost" onClick={refreshAction}>
            <Icon name="whatsapp" size={15} />
            Actualiser
          </button>
        ) : null}
      </header>

      <dl className="admin-kv admin-kv--compact">
        <div>
          <dt>Connexion Cloud</dt>
          <dd>{data.cloud_configured ? 'Configurée (non vérifiée)' : 'Non configurée'}</dd>
        </div>
        <div>
          <dt>Conversations</dt>
          <dd>{counts.conversations ?? 0}</dd>
        </div>
        <div>
          <dt>Messages suivis</dt>
          <dd>{counts.messages ?? 0}</dd>
        </div>
        <div>
          <dt>Traitement</dt>
          <dd>{counts.processed_messages ?? 0}</dd>
        </div>
        <div>
          <dt>Échecs (total)</dt>
          <dd>{counts.failed_messages ?? 0}</dd>
        </div>
        <div>
          <dt>Erreurs webhook (24 h)</dt>
          <dd>{data.webhook?.recent_errors ?? 0}</dd>
        </div>
        <div>
          <dt>Dernier webhook reçu</dt>
          <dd>{formatAdminDateTime(data.webhook?.last_received_at)}</dd>
        </div>
        <div>
          <dt>Dernier message entrant</dt>
          <dd>{formatAdminDateTime(data.last_inbound_at)}</dd>
        </div>
        <div>
          <dt>Dernier sortant</dt>
          <dd>{formatAdminDateTime(data.last_outbound_success_at)}</dd>
        </div>
      </dl>
    </section>
  )
}
