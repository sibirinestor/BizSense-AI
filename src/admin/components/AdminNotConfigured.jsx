import { Icon } from '../../components/Icon.jsx'

/**
 * État explicite pour un module dont les données ou l’intégration ne sont pas
 * encore disponibles. Aucune valeur n’est simulée.
 */
export function AdminNotConfigured({ title, description, action }) {
  return (
    <div className="admin-page">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Module non configuré</p>
          <h1 className="admin-page__title">{title}</h1>
          <p className="admin-page__sub">{description}</p>
        </div>
      </header>
      <section className="admin-card" aria-label={`État de ${title}`}>
        <div className="admin-empty-state">
          <span className="admin-empty-state__icon" aria-hidden="true">
            <Icon name="help" size={22} />
          </span>
          <h2>Aucune donnée disponible pour le moment</h2>
          <p>
            Ce module n’affiche que des données réelles. Il restera vide tant que la source
            correspondante n’aura pas été configurée ou validée.
          </p>
          {action}
        </div>
      </section>
    </div>
  )
}
