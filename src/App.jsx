import { lazy, Suspense, useEffect, useState } from 'react'
import { AppShell } from './components/AppShell.jsx'
import { Skeleton, Toasts } from './components/ui.jsx'
import { UIProvider } from './components/modals.jsx'
import { RouterProvider, useRouter, ROUTES } from './lib/router.jsx'
import { StoreProvider, useStore } from './lib/store.jsx'
import Auth from './pages/Auth.jsx'

const Overview = lazy(() => import('./pages/Overview.jsx'))
const Transactions = lazy(() => import('./pages/Transactions.jsx'))
const Credits = lazy(() => import('./pages/Credits.jsx'))
const Reconciliation = lazy(() => import('./pages/Reconciliation.jsx'))
const Insights = lazy(() => import('./pages/Insights.jsx'))
const Reports = lazy(() => import('./pages/Reports.jsx'))
const Settings = lazy(() => import('./pages/Settings.jsx'))
const WhatsApp = lazy(() => import('./pages/WhatsApp.jsx'))
const Catalogue = lazy(() => import('./pages/Catalogue.jsx'))

const PAGES = {
  '/': Overview,
  '/transactions': Transactions,
  '/credits': Credits,
  '/rapprochement': Reconciliation,
  '/analyses': Insights,
  '/rapports': Reports,
  '/whatsapp': WhatsApp,
  '/catalogue': Catalogue,
  '/parametres': Settings,
}

function PageSkeleton() {
  return (
    <div aria-busy="true" aria-live="polite">
      <span className="sr-only">Chargement de la page…</span>
      <Skeleton width={132} height={10} />
      <Skeleton width="44%" height={32} style={{ marginTop: 16 }} />
      <Skeleton width="34%" height={14} style={{ marginTop: 12 }} />

      <div className="grid grid--balance" style={{ marginTop: 28 }}>
        <Skeleton height={164} radius={18} />
        <Skeleton height={164} radius={18} />
        <Skeleton height={164} radius={18} />
      </div>

      <div className="grid grid--4 mt-gap">
        <Skeleton height={118} radius={18} />
        <Skeleton height={118} radius={18} />
        <Skeleton height={118} radius={18} />
        <Skeleton height={118} radius={18} />
      </div>

      <div className="grid grid--main mt-gap">
        <Skeleton height={330} radius={18} />
        <Skeleton height={330} radius={18} />
      </div>
    </div>
  )
}

function Screen() {
  const { path, query } = useRouter()
  const [drawerOpen, setDrawerOpen] = useState(false)

  useEffect(() => {
    setDrawerOpen(false)
    document.title = `${ROUTES[path]} · BizSense AI`
  }, [path])

  const Page = PAGES[path] || Overview
  const key = `${path}?${new URLSearchParams(query).toString()}`

  return (
    <AppShell drawerOpen={drawerOpen} setDrawerOpen={setDrawerOpen}>
      <Suspense fallback={<PageSkeleton />}>
        <Page key={key} />
      </Suspense>
    </AppShell>
  )
}

function BootSplash() {
  return (
    <div className="auth-screen" aria-busy="true" aria-live="polite">
      <section className="auth-intro">
        <span className="sr-only">Restauration de la session…</span>
        <Skeleton width={180} height={34} radius={10} />
        <Skeleton width="52%" height={28} style={{ marginTop: 28 }} />
        <Skeleton width="38%" height={14} style={{ marginTop: 14 }} />
      </section>
      <section className="auth-card card">
        <Skeleton width={160} height={30} radius={10} />
        <Skeleton width="80%" height={18} style={{ marginTop: 22 }} />
        <Skeleton width="100%" height={44} radius={12} style={{ marginTop: 22 }} />
        <Skeleton width="100%" height={44} radius={12} style={{ marginTop: 12 }} />
        <Skeleton width="100%" height={46} radius={24} style={{ marginTop: 22 }} />
      </section>
    </div>
  )
}

function AppGate() {
  const { isLive, auth } = useStore()

  if (isLive && auth.status === 'loading') return <BootSplash />
  if (isLive && auth.status !== 'authenticated') {
    return (
      <>
        <Auth />
        <Toasts />
      </>
    )
  }

  return (
    <RouterProvider>
      <UIProvider>
        <Screen />
        <Toasts />
      </UIProvider>
    </RouterProvider>
  )
}

export default function App() {
  return (
    <StoreProvider>
      <AppGate />
    </StoreProvider>
  )
}
