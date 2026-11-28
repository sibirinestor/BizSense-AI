import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminPanelState } from '../components/index.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { normalizePlatformSettings, operationsErrorMessage } from '../lib/adminOperations.js'

const KEY_LABELS = Object.freeze({
  'platform.name': 'Nom de la plateforme',
  'support.email': 'E-mail de support',
  'support.phone': 'Téléphone de support',
  'default.currency': 'Devise par défaut',
  'default.timezone': 'Fuseau horaire',
  'default.locale': 'Langue par défaut',
  'privacy.contact_email': 'Contact confidentialité',
  'terms.version': 'Version des conditions',
  'maintenance.enabled': 'Mode maintenance',
})

function formatValue(value) {
  if (value === true) return 'Activé'
  if (value === false) return 'Désactivé'
  if (value === null || value === undefined || value === '') return '—'
  return String(value)
}

export default function AdminSettings() {
  const { api } = useAdminAuth()
  const resource = useAdminResource((signal) => api.platformSettings({ signal }).then(normalizePlatformSettings))

  return (
    <div className="admin-page admin-settings">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Plateforme · Configuration</p>
          <h1 className="admin-page__title">Paramètres</h1>
          <p className="admin-page__sub">
            Valeurs retournées par le backend. Cette vue est en lecture seule ; les secrets restent gérés par l’environnement.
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
        <div className="admin-skeleton admin-skeleton--panel" aria-busy="true" />
      ) : resource.status === 'error' ? (
        <AdminPanelState
          title="Paramètres"
          message={operationsErrorMessage(resource.error, 'Les paramètres n’ont pas pu être chargés.')}
          tone="danger"
          actionLabel="Réessayer"
          onAction={resource.reload}
        />
      ) : (
        <>
          <section className="admin-card" aria-label="Paramètres plateforme">
            <header className="admin-card__head">
              <h2>Configuration courante</h2>
              <span className="admin-meta">{resource.data.allowedKeys.length} clé(s) autorisée(s)</span>
            </header>
            <dl className="admin-kv admin-kv--compact">
              {resource.data.allowedKeys.map((key) => (
                <div key={key}>
                  <dt>{KEY_LABELS[key] || key}</dt>
                  <dd>{formatValue(resource.data.settings[key])}</dd>
                </div>
              ))}
            </dl>
          </section>
          {resource.data.note ? <p className="admin-hint">{resource.data.note}</p> : null}
        </>
      )}
    </div>
  )
}
