import { Component, lazy, Suspense, useEffect, useState } from 'react'
import { AppShell } from './components/AppShell.jsx'
import { Skeleton, Toasts } from './components/ui.jsx'
import { UIProvider } from './components/modals.jsx'
import { clearAccessFragment } from './lib/accessLink.js'
import { GOOGLE_CALLBACK_PATH } from './lib/googleAuth.js'
import {
  MODE_CLASSIC,
  MODE_VOICE,
  isVoicePath,
  writeLastClassicPath,
  writePreferredMode,
} from './lib/interfaceMode.js'
import { RouterProvider, useRouter, ROUTES } from './lib/router.jsx'
import { StoreProvider, useStore } from './lib/store.jsx'
import { isAdminPathname } from './admin/router/adminRoutes.js'
import Auth from './pages/Auth.jsx'
import Landing from './pages/Landing.jsx'

const AdminApp = lazy(() => import('./admin/AdminApp.jsx'))
const Overview = lazy(() => import('./pages/Overview.jsx'))
const Transactions = lazy(() => import('./pages/Transactions.jsx'))
const Credits = lazy(() => import('./pages/Credits.jsx'))
const Reconciliation = lazy(() => import('./pages/Reconciliation.jsx'))
const Insights = lazy(() => import('./pages/Insights.jsx'))
const Reports = lazy(() => import('./pages/Reports.jsx'))
const Settings = lazy(() => import('./pages/Settings.jsx'))
const WhatsApp = lazy(() => import('./pages/WhatsApp.jsx'))
const Catalogue = lazy(() => import('./pages/Catalogue.jsx'))
const DocumentImport = lazy(() => import('./pages/DocumentImport.jsx'))
const VoiceAssistant = lazy(() => import('./pages/VoiceAssistant.jsx'))

const PAGES = {
  '/': Overview,
  '/transactions': Transactions,
  '/credits': Credits,
  '/rapprochement': Reconciliation,
  '/analyses': Insights,
  '/rapports': Reports,
  '/whatsapp': WhatsApp,
  '/catalogue': Catalogue,
  '/documents': DocumentImport,
  '/parametres': Settings,
}

/**
 * Vue publique affichée aux visiteurs non connectés en mode réel.
 * La landing est l'entrée par défaut ; `#connexion` ouvre l'écran d'authentification
 * existant et `#accueil` y revient. Les liens de vérification / réinitialisation
 * (?verify_token, ?reset_token) ouvrent toujours Auth pour ne pas casser ces flux.
 */
function readPublicView() {
  if (typeof window === 'undefined') return 'landing'
  const hash = window.location.hash.replace(/^#/, '')
  if (hash === 'connexion') return 'auth'
  // Lien d'accès personnel envoyé par WhatsApp après une inscription : il ouvre
  // l'écran de connexion, jamais une session.
  if (hash.startsWith('acces=')) return 'auth'
  if (hash === 'accueil') return 'landing'
  // Retour de Google : le chemin réel (pas un fragment) doit ouvrir Auth pour
  // que le code soit échangé, même si aucun hash n'est présent.
  const pathname = window.location.pathname.replace(/\/+$/, '') || '/'
  if (pathname === GOOGLE_CALLBACK_PATH) return 'auth'
  const params = new URLSearchParams(window.location.search)
  if (params.has('verify_token') || params.has('reset_token')) return 'auth'
  return 'landing'
}

function usePublicView() {
  const [view, setView] = useState(readPublicView)
  useEffect(() => {
    const onChange = () => setView(readPublicView())
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return view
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

function VoiceBoot() {
  return (
    <div className="voice" aria-busy="true" aria-live="polite">
      <div className="voice__bar">
        <span className="sr-only">Chargement du mode vocal…</span>
      </div>
      <div className="voice__main">
        <Skeleton height={360} radius={22} />
        <Skeleton height={360} radius={18} />
      </div>
    </div>
  )
}

// Filet de sécurité : une erreur de rendu d'une page marchande ne doit
// jamais blanchir toute l'application.
class MerchantErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { error: null }
  }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error) {
    console.error('BizSense: erreur d’affichage récupérée', error)
  }

  render() {
    if (this.state.error) {
      return (
        <div className="mode-banner mode-banner--error" role="alert">
          <span className="badge badge--danger">Affichage interrompu</span>
          <p>Cette page n’a pas pu s’afficher. Vos données enregistrées ne sont pas modifiées.</p>
          <button type="button" className="btn btn--soft" onClick={() => window.location.reload()}>
            Recharger
          </button>
        </div>
      )
    }
    return this.props.children
  }
}

function Screen() {
  const { path, query } = useRouter()
  const [drawerOpen, setDrawerOpen] = useState(false)

  useEffect(() => {
    setDrawerOpen(false)
    document.title = `${ROUTES[path]} · BizSense AI`
    // Le mode suit la route : aucune donnée métier n'est touchée, seule
    // l'interface affichée change (et survit à un rechargement).
    if (isVoicePath(path)) {
      writePreferredMode(MODE_VOICE)
    } else {
      writePreferredMode(MODE_CLASSIC)
      writeLastClassicPath(path)
    }
  }, [path])

  if (isVoicePath(path)) {
    return (
      <MerchantErrorBoundary>
        <Suspense fallback={<VoiceBoot />}>
          <VoiceAssistant />
        </Suspense>
      </MerchantErrorBoundary>
    )
  }

  const Page = PAGES[path] || Overview
  const key = `${path}?${new URLSearchParams(query).toString()}`

  return (
    <AppShell drawerOpen={drawerOpen} setDrawerOpen={setDrawerOpen}>
      <MerchantErrorBoundary>
        <Suspense fallback={<PageSkeleton />}>
          <Page key={key} />
        </Suspense>
      </MerchantErrorBoundary>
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
  const publicView = usePublicView()

  // Un utilisateur déjà connecté qui ouvre un lien `#acces=` ne doit pas laisser
  // le jeton dans la barre d'adresse. Aucun appel serveur : le lien n'est pas
  // consommé et reste utilisable depuis un autre appareil.
  useEffect(() => {
    if (isLive && auth.status === 'authenticated') clearAccessFragment()
  }, [isLive, auth.status])

  if (isLive && auth.status === 'loading') return <BootSplash />
  if (isLive && auth.status !== 'authenticated') {
    return (
      <>
        {publicView === 'auth' ? <Auth /> : <Landing />}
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

function AdminBoot() {
  return (
    <div className="admin-boot" role="status" aria-live="polite" aria-busy="true">
      <div className="admin-boot__card">
        <img className="admin-boot__mark" src="/brand/bizsense-symbole.svg" alt="BizSense AI" />
        <span className="admin-spinner" aria-hidden="true" />
        <p>Chargement de l’administration…</p>
      </div>
    </div>
  )
}

export default function App() {
  // Sous-arbre totalement séparé : le StoreProvider marchand n'est pas monté,
  // donc la session marchande n'est ni lue, ni modifiée par l'administration.
  if (typeof window !== 'undefined' && isAdminPathname(window.location.pathname)) {
    return (
      <Suspense fallback={<AdminBoot />}>
        <AdminApp />
      </Suspense>
    )
  }

  return (
    <StoreProvider>
      <AppGate />
    </StoreProvider>
  )
}
