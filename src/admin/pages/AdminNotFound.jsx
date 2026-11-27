import { AdminLink } from '../components/AdminLink.jsx'
import { AdminResultPage } from '../components/AdminResultPage.jsx'
import { ADMIN_DASHBOARD_PATH } from '../router/adminRoutes.js'

export default function AdminNotFound() {
  return (
    <AdminResultPage
      code="404"
      title="Page introuvable"
      description="Cette adresse ne correspond à aucune page de l’administration BizSense AI."
    >
      <AdminLink to={ADMIN_DASHBOARD_PATH} className="admin-btn admin-btn--primary">
        Retour à la vue d’ensemble
      </AdminLink>
    </AdminResultPage>
  )
}
