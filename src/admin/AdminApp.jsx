import { useEffect } from 'react'
import { AdminAuthProvider } from './auth/AdminAuthContext.jsx'
import { AdminProtectedRoute } from './components/AdminProtectedRoute.jsx'
import { AdminPlaceholder } from './components/AdminPlaceholder.jsx'
import { AdminShell } from './components/AdminShell.jsx'
import AdminAuditLogs from './pages/AdminAuditLogs.jsx'
import AdminDashboard from './pages/AdminDashboard.jsx'
import AdminForbidden from './pages/AdminForbidden.jsx'
import AdminIntegrations from './pages/AdminIntegrations.jsx'
import AdminLogin from './pages/AdminLogin.jsx'
import AdminMerchantDetail from './pages/AdminMerchantDetail.jsx'
import AdminMerchants from './pages/AdminMerchants.jsx'
import AdminNotFound from './pages/AdminNotFound.jsx'
import AdminRoles from './pages/AdminRoles.jsx'
import AdminSettings from './pages/AdminSettings.jsx'
import AdminTransactions from './pages/AdminTransactions.jsx'
import AdminWhatsApp from './pages/AdminWhatsApp.jsx'
import { matchAdminRoute } from './router/adminRoutes.js'
import { AdminRouterProvider, useAdminRouter } from './router/adminRouter.jsx'

function AdminRedirect({ to }) {
  const { navigate } = useAdminRouter()

  useEffect(() => {
    navigate(to, { replace: true })
  }, [navigate, to])

  return null
}

function AdminRoutes() {
  const { pathname } = useAdminRouter()
  const route = matchAdminRoute(pathname)

  useEffect(() => {
    document.title = `${route.title} · Administration BizSense AI`
  }, [route.title])

  if (route.kind === 'redirect') {
    return <AdminRedirect to={route.to} />
  }

  if (route.page === 'login') {
    return <AdminLogin />
  }

  if (route.page === 'dashboard') {
    return (
      <AdminProtectedRoute permission={route.permission}>
        <AdminShell>
          <AdminDashboard />
        </AdminShell>
      </AdminProtectedRoute>
    )
  }

  if (route.page === 'merchants') {
    return (
      <AdminProtectedRoute permission={route.permission}>
        <AdminShell>
          <AdminMerchants />
        </AdminShell>
      </AdminProtectedRoute>
    )
  }

  if (route.page === 'merchants-detail') {
    return (
      <AdminProtectedRoute permission={route.permission}>
        <AdminShell>
          <AdminMerchantDetail userId={route.param.value} />
        </AdminShell>
      </AdminProtectedRoute>
    )
  }

  const dataPages = {
    transactions: AdminTransactions,
    whatsapp: AdminWhatsApp,
    integrations: AdminIntegrations,
    audit: AdminAuditLogs,
    roles: AdminRoles,
    settings: AdminSettings,
  }
  if (route.kind === 'page' && dataPages[route.page]) {
    const Page = dataPages[route.page]
    return (
      <AdminProtectedRoute permission={route.permission}>
        <AdminShell>
          <Page />
        </AdminShell>
      </AdminProtectedRoute>
    )
  }

  if (route.kind === 'page') {
    // Modules prévus mais non développés : ouverts sur l’espace d’administration.
    return (
      <AdminProtectedRoute permission={route.permission}>
        <AdminShell>
          <AdminPlaceholder route={route} />
        </AdminShell>
      </AdminProtectedRoute>
    )
  }

  if (route.page === 'forbidden') {
    return (
      <AdminProtectedRoute>
        <AdminForbidden />
      </AdminProtectedRoute>
    )
  }

  return (
    <AdminProtectedRoute>
      <AdminNotFound />
    </AdminProtectedRoute>
  )
}

export default function AdminApp() {
  return (
    <AdminRouterProvider>
      <AdminAuthProvider>
        <AdminRoutes />
      </AdminAuthProvider>
    </AdminRouterProvider>
  )
}
