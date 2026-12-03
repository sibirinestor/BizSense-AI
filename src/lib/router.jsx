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
}

function parseHash() {
  const raw = window.location.hash.replace(/^#/, '')
  // Sans route dans l'URL (ouverture de l'application), on reprend le mode
  // choisi la dernière fois sur cet appareil.
  if (!raw) return { path: defaultEntryPath(), query: {} }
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
