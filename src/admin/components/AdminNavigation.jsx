import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { isNavigationItemActive, navigationFor } from '../lib/adminNavigation.js'
import { useAdminRouter } from '../router/adminRouter.jsx'
import { AdminLink } from './AdminLink.jsx'

export function AdminNavigation({ onNavigate } = {}) {
  const { permissions } = useAdminAuth()
  const { pathname } = useAdminRouter()
  const groups = navigationFor(permissions)

  if (!groups.length) {
    return <p className="admin-nav__empty">Aucune section disponible pour ce rôle.</p>
  }

  return (
    <nav className="admin-nav" aria-label="Sections de l’administration">
      {groups.map((group) => (
        <div className="admin-nav__group" key={group.id}>
          <p className="admin-nav__label">{group.label}</p>
          <ul className="admin-nav__list">
            {group.items.map((item) => {
              const active = isNavigationItemActive(pathname, item.path)
              return (
                <li key={item.id}>
                  <AdminLink
                    to={item.path}
                    className={`admin-nav__item${active ? ' is-active' : ''}`}
                    aria-current={active ? 'page' : undefined}
                    onClick={onNavigate}
                  >
                    <span className="admin-nav__icon">
                      <Icon name={item.icon} size={17} />
                    </span>
                    <span>{item.title}</span>
                  </AdminLink>
                </li>
              )
            })}
          </ul>
        </div>
      ))}
      <div className="admin-nav__note">
        <span className="admin-nav__note-title">Accès</span>
        <p>
          Les actions sensibles sont revues par le serveur. Le frontend masque seulement l’interface.
        </p>
      </div>
    </nav>
  )
}
