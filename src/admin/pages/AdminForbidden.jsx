import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminLink } from '../components/AdminLink.jsx'
import { ADMIN_DASHBOARD_PATH } from '../router/adminRoutes.js'
import { AdminResultPage } from '../components/AdminResultPage.jsx'

export default function AdminForbidden() {
  const { logout } = useAdminAuth()

  return (
    <AdminResultPage
      code="403"
      title="Accès refusé"
      description="Votre compte ne dispose pas des permissions nécessaires pour consulter cette page. Si vous pensez qu’il s’agit d’une erreur, contactez un super administrateur."
    >
      <AdminLink to={ADMIN_DASHBOARD_PATH} className="admin-btn admin-btn--primary">
        Retour à la vue d’ensemble
      </AdminLink>
      <button type="button" className="admin-btn admin-btn--ghost" onClick={() => logout()}>
        Changer de compte
      </button>
    </AdminResultPage>
  )
}
