import { useContext } from 'react'
import { AdminAuthContext } from './AdminAuthContext.jsx'

export function useAdminAuth() {
  const value = useContext(AdminAuthContext)
  if (!value) throw new Error('useAdminAuth doit être utilisé dans AdminAuthProvider')
  return value
}
