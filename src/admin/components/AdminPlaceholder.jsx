import { Icon } from '../../components/Icon.jsx'
import { useAdminRouter } from '../router/adminRouter.jsx'
import { ADMIN_DASHBOARD_PATH } from '../router/adminRoutes.js'
import { AdminLink } from './AdminLink.jsx'

const PLACEHOLDER_COPIES = {
  merchants: {
    module: 'Commerçants',
    note: 'Listes, fiches, suspension et profil des commerçants seront disponibles en phase C4.',
  },
  transactions: {
    module: 'Transactions',
    note: 'Consultation des opérations, filtres, détails et chroniques seront disponibles en phase C4.',
  },
  whatsapp: {
    module: 'WhatsApp',
    note: 'Supervision opérationnelle, conversations et clôtures seront disponibles en phase C5.',
  },
  integrations: {
    module: 'Intégrations',
    note: 'Statuts détaillés, configuration et diagnostics des services seront disponibles en phase C5.',
  },
  audit: {
    module: 'Journaux d’audit',
    note: 'Filtres avancés, export et rétention longueur seront disponibles en phase C6.',
  },
  roles: {
    module: 'Rôles et permissions',
    note: 'Gestion des rôles, des comptes plateforme et des overrides seront disponibles en phase C6.',
  },
  settings: {
    module: 'Paramètres',
    note: 'Gestion des préférences et de la configuration plateforme seront disponibles en phase C6.',
  },
}

const FALLBACK_COPY = {
  module: 'Module à venir',
  note: 'Cette section de l’administration est en cours de construction.',
}

export function AdminPlaceholder({ route }) {
  const { pathname } = useAdminRouter()
  const copy = PLACEHOLDER_COPIES[route.page] || FALLBACK_COPY

  return (
    <div className="admin-page admin-placeholder">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Module à venir</p>
          <h1 className="admin-page__title">{copy.module}</h1>
          <p className="admin-page__sub">{copy.note}</p>
        </div>
        <AdminLink
          to={ADMIN_DASHBOARD_PATH}
          className="admin-btn admin-btn--primary"
          aria-label={`Revenir à la vue d’ensemble (affiche ${copy.module.toLowerCase()})`}
        >
          <Icon name="overview" size={16} /> Vue d’ensemble
        </AdminLink>
      </header>

      <section
        className="admin-card admin-placeholder__card"
        aria-labelledby={`admin-placeholder-${route.page}`}
      >
        <header className="admin-card__head">
          <h2 id={`admin-placeholder-${route.page}`}>Disponible dans une prochaine phase</h2>
          <span className="admin-status-pill">Phase à venir</span>
        </header>
        <ul className="admin-placeholder__points">
          <li>
            <span className="admin-placeholder__check" aria-hidden="true">
              <Icon name="check" size={14} />
            </span>
            Permissions gérées en interne et revues par le serveur.
          </li>
          <li>
            <span className="admin-placeholder__check" aria-hidden="true">
              <Icon name="check" size={14} />
            </span>
            Aucune donnée isolée pour le moment ; les endpoints seront appelés selon les droits.
          </li>
          <li>
            <span className="admin-placeholder__check" aria-hidden="true">
              <Icon name="check" size={14} />
            </span>
            La visibilité est conditionnée par le rôle et les permissions de la session.
          </li>
          <li>
            <span className="admin-placeholder__check" aria-hidden="true">
              <Icon name="check" size={14} />
            </span>
            Une présentation réelle apparaîtra quand l’interface sera construite.
          </li>
        </ul>
        <p className="admin-card__lead">
          URL actuelle : <code>{pathname}</code>.
        </p>
      </section>
    </div>
  )
}
