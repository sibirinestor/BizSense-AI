import { useEffect } from 'react'
import { AdminAuthProvider } from './auth/AdminAuthContext.jsx'
import { AdminProtectedRoute } from './components/AdminProtectedRoute.jsx'
import { AdminShell } from './components/AdminShell.jsx'
import AdminAI from './pages/AdminAI.jsx'
import AdminAuditLogs from './pages/AdminAuditLogs.jsx'
import AdminBusinessDetail from './pages/AdminBusinessDetail.jsx'
import AdminBusinesses from './pages/AdminBusinesses.jsx'
import AdminDashboard from './pages/AdminDashboard.jsx'
import AdminFinancial from './pages/AdminFinancial.jsx'
import AdminForbidden from './pages/AdminForbidden.jsx'
import AdminIncidents from './pages/AdminIncidents.jsx'
import AdminIntegrations from './pages/AdminIntegrations.jsx'
import AdminLanguages from './pages/AdminLanguages.jsx'
import AdminLogin from './pages/AdminLogin.jsx'
import AdminMerchantDetail from './pages/AdminMerchantDetail.jsx'
import AdminMerchants from './pages/AdminMerchants.jsx'
import AdminMonitoring from './pages/AdminMonitoring.jsx'
import AdminNotFound from './pages/AdminNotFound.jsx'
import AdminReports from './pages/AdminReports.jsx'
import AdminRoles from './pages/AdminRoles.jsx'
import AdminSettings from './pages/AdminSettings.jsx'
import AdminSubscriptions from './pages/AdminSubscriptions.jsx'
import AdminBilling from './pages/AdminBilling.jsx'
import AdminContent from './pages/AdminContent.jsx'
import AdminSecurity from './pages/AdminSecurity.jsx'
import AdminSupport from './pages/AdminSupport.jsx'
import AdminTransactionDetail from './pages/AdminTransactionDetail.jsx'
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

  if (route.page === 'business-detail') {
    return (
      <AdminProtectedRoute permission={route.permission}>
        <AdminShell>
          <AdminBusinessDetail businessId={route.param.value} />
        </AdminShell>
      </AdminProtectedRoute>
    )
  }

  if (route.page === 'transaction-detail') {
    return (
      <AdminProtectedRoute permission={route.permission}>
        <AdminShell>
          <AdminTransactionDetail transactionId={route.param.value} />
        </AdminShell>
      </AdminProtectedRoute>
    )
  }

  const dataPages = {
    businesses: AdminBusinesses,
    transactions: AdminTransactions,
    whatsapp: AdminWhatsApp,
    integrations: AdminIntegrations,
    audit: AdminAuditLogs,
    roles: AdminRoles,
    settings: AdminSettings,
    financial: AdminFinancial,
    ai: AdminAI,
    languages: AdminLanguages,
    incidents: AdminIncidents,
    monitoring: AdminMonitoring,
    support: AdminSupport,
    reports: AdminReports,
    subscriptions: AdminSubscriptions,
    billing: AdminBilling,
    content: AdminContent,
    security: AdminSecurity,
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
