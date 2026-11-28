import { createContext, useEffect, useMemo, useState } from 'react'
import { createAdminSessionController } from './adminSession.js'
import { hasPermission } from '../lib/adminPermissions.js'

export const AdminAuthContext = createContext(null)

export function AdminAuthProvider({ children }) {
  const [controller] = useState(() => createAdminSessionController())
  const [state, setState] = useState(() => controller.getState())

  useEffect(() => {
    const unsubscribe = controller.subscribe(setState)
    controller.start()
    return unsubscribe
  }, [controller])

  const value = useMemo(
    () => ({
      status: state.status,
      admin: state.admin,
      permissions: state.permissions,
      error: state.error,
      isAuthenticated: state.status === 'authenticated',
      isLoading: state.status === 'loading',
      login: controller.login,
      logout: controller.logout,
      refreshSession: controller.refreshSession,
      hasPermission: (permission) => hasPermission(state.permissions, permission),
      api: controller.api,
    }),
    [state, controller],
  )

  return <AdminAuthContext.Provider value={value}>{children}</AdminAuthContext.Provider>
}
