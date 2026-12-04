import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { defaultEntryPath } from './interfaceMode.js'

const RouterContext = createContext({ path: '/', query: {}, navigate: () => {} })

export const ROUTES = {
  '/': 'Vue d’ensemble',
  '/transactions': 'Opérations',
  '/credits': 'Crédits',
  '/rapprochement': 'Clôture',
  '/analyses': 'Analyses',
  '/rapports': 'Rapports',
  '/whatsapp': 'Assistant WhatsApp',
  '/catalogue': 'Produits',
  '/parametres': 'Paramètres',
  '/assistant': 'Assistant vocal',
  '/assistant-texte': 'Assistant texte',
}

function parseHash() {
  const raw = window.location.hash.replace(/^#/, '')
  // Sans route dans l'URL (ouverture de l'application) ou après une connexion
  // depuis la landing (`#connexion`), on reprend le mode choisi la dernière
  // fois sur cet appareil. Le premier lancement ouvre ainsi le mode vocal.
  if (!raw || raw === 'connexion' || raw === 'accueil' || raw.startsWith('acces=')) {
    return { path: defaultEntryPath(), query: {} }
  }
  const [rawPath, rawQuery = ''] = raw.split('?')
  const path = ROUTES[rawPath] ? rawPath : '/'
  const query = Object.fromEntries(new URLSearchParams(rawQuery))
  return { path, query }
}

export function RouterProvider({ children }) {
  const [state, setState] = useState(parseHash)

  useEffect(() => {
    const onHash = () => setState(parseHash())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  // Après connexion, le hash public (`#connexion`, `#accueil`, `#acces=…`)
  // n'est plus une route : on le remplace par l'écran réellement affiché pour
  // que l'URL et un rafraîchissement restent cohérents.
  useEffect(() => {
    const raw = window.location.hash.replace(/^#/, '')
    if (!raw || raw === 'connexion' || raw === 'accueil' || raw.startsWith('acces=')) {
      window.history.replaceState(null, '', `#${state.path}`)
    }
  }, [state.path])

  const navigate = useCallback((to) => {
    const next = to.startsWith('#') ? to.slice(1) : to
    if (window.location.hash.replace(/^#/, '') === next) return
    window.location.hash = next
    window.scrollTo({ top: 0, behavior: 'instant' })
  }, [])

  const value = useMemo(
    () => ({ path: state.path, query: state.query, navigate }),
    [state, navigate],
  )

  return <RouterContext.Provider value={value}>{children}</RouterContext.Provider>
}

export function useRouter() {
  return useContext(RouterContext)
}
