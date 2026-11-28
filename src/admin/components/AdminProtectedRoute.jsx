import { useEffect } from 'react'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import {
  ADMIN_FORBIDDEN_PATH,
  adminLoginHref,
} from '../router/adminRoutes.js'
import { useAdminRouter } from '../router/adminRouter.jsx'
import { AdminGate } from './AdminGate.jsx'

/**
 * Protège une route administrateur :
 * - session inconnue → attente ;
 * - session absente → redirection vers ADMIN_LOGIN_PATH avec retour sûr ;
 * - permission manquante → ADMIN_FORBIDDEN_PATH ;
 * - erreur de vérification → possibilité de réessayer sans perdre le jeton.
 */
export function AdminProtectedRoute({ permission = null, children }) {
  const auth = useAdminAuth()
  const { pathname, search, navigate } = useAdminRouter()

  const mustLogin = auth.status === 'anonymous'
  const missingPermission = auth.status === 'authenticated' && !auth.hasPermission(permission)

  useEffect(() => {
    if (!mustLogin) return
    navigate(adminLoginHref(`${pathname}${search}`), { replace: true })
  }, [mustLogin, pathname, search, navigate])

  useEffect(() => {
    if (!missingPermission) return
    navigate(ADMIN_FORBIDDEN_PATH, { replace: true })
  }, [missingPermission, navigate])

  if (auth.status === 'loading') {
    return (
      <AdminGate
        busy
        title="Vérification de la session"
        text="Nous vérifions vos autorisations auprès du serveur."
      />
    )
  }

  if (auth.status === 'error') {
    return (
      <AdminGate
        tone="error"
        title="Session indisponible"
        text={auth.error?.message || 'La session administrateur n’a pas pu être vérifiée.'}
      >
        <button
          type="button"
          className="admin-btn admin-btn--primary"
          onClick={() => {
            auth.refreshSession().catch(() => {})
          }}
        >
          Réessayer
        </button>
        <button type="button" className="admin-btn admin-btn--ghost" onClick={() => auth.logout()}>
          Se déconnecter
        </button>
      </AdminGate>
    )
  }

  if (mustLogin) {
    return (
      <AdminGate
        busy
        title="Redirection"
        text="Ouverture de la page de connexion administrateur…"
      />
    )
  }

  if (missingPermission) {
    return (
      <AdminGate
        busy
        title="Vérification des permissions"
        text="Contrôle de vos droits d’accès…"
      />
    )
  }

  return children
}
