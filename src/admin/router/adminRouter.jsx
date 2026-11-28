import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import {
  ADMIN_LOGIN_PATH,
  isAdminPathname,
  normalizeAdminPathname,
  readAdminLocation,
} from './adminRoutes.js'

const AdminRouterContext = createContext(null)

function readLocation() {
  if (typeof window === 'undefined') {
    return { pathname: ADMIN_LOGIN_PATH, search: '', query: {} }
  }
  return readAdminLocation(window.location)
}

/**
 * Routeur pathname indépendant, limité au sous-arbre du back-office
 * (base configurable : `ADMIN_ROOT`).
 * Le routeur marchand (hash-only) n'est ni modifié ni consulté.
 */
export function AdminRouterProvider({ children }) {
  const [location, setLocation] = useState(readLocation)

  useEffect(() => {
    const onPopState = () => setLocation(readLocation())
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])

  const navigate = useCallback((to, { replace = false } = {}) => {
    if (typeof window === 'undefined') return

    const raw = typeof to === 'string' ? to.trim() : ''
    if (!raw) return

    let url
    try {
      url = new URL(raw, window.location.origin)
    } catch {
      return
    }
    if (url.origin !== window.location.origin) return

    const pathname = normalizeAdminPathname(url.pathname)
    if (!isAdminPathname(pathname)) return

    const next = `${pathname}${url.search}`
    const current = `${window.location.pathname}${window.location.search}`
    if (next === current) return

    if (replace) window.history.replaceState(null, '', next)
    else window.history.pushState(null, '', next)

    setLocation(readAdminLocation({ pathname, search: url.search }))
    window.scrollTo(0, 0)
  }, [])

  const value = useMemo(
    () => ({
      pathname: location.pathname,
      search: location.search,
      query: location.query,
      navigate,
    }),
    [location, navigate],
  )

  return <AdminRouterContext.Provider value={value}>{children}</AdminRouterContext.Provider>
}

export function useAdminRouter() {
  const value = useContext(AdminRouterContext)
  if (!value) throw new Error('useAdminRouter doit être utilisé dans AdminRouterProvider')
  return value
}
