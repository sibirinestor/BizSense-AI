import { useAdminRouter } from '../router/adminRouter.jsx'

/**
 * Lien interne à l'administration : conserve le comportement natif du navigateur
 * (nouvel onglet, clic modifié) tout en évitant un rechargement complet au clic simple.
 */
export function AdminLink({ to, children, onClick, ...rest }) {
  const { navigate } = useAdminRouter()

  function handleClick(event) {
    if (onClick) onClick(event)
    if (event.defaultPrevented) return
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    event.preventDefault()
    navigate(to)
  }

  return (
    <a href={to} onClick={handleClick} {...rest}>
      {children}
    </a>
  )
}
