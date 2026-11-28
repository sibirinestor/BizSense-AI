import { useEffect, useRef, useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { AdminBrand } from './AdminBrand.jsx'
import { AdminNavigation } from './AdminNavigation.jsx'
import { adminInitials } from '../lib/adminIdentity.js'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { roleLabel } from '../lib/adminPermissions.js'

export function AdminMobileNavigation({ open, onClose }) {
  const { admin } = useAdminAuth()
  const [panelOpen, setPanelOpen] = useState(open)
  const closeRef = useRef(null)
  const rootRef = useRef(null)

  useEffect(() => {
    setPanelOpen(open)
    if (!open) return undefined
    document.body.style.overflow = 'hidden'
    closeRef.current?.focus()
    function onKeyDown(event) {
      if (event.key === 'Escape') onClose()
    }
    function onPointerDown(event) {
      if (rootRef.current && !rootRef.current.contains(event.target)) onClose()
    }
    document.addEventListener('keydown', onKeyDown)
    document.addEventListener('mousedown', onPointerDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.removeEventListener('mousedown', onPointerDown)
      document.body.style.overflow = ''
    }
  }, [open, onClose])

  if (!panelOpen) return null

  return (
    <div className="admin-drawer" role="dialog" aria-modal="true" aria-label="Navigation de l’administration">
      <button
        type="button"
        className="admin-drawer__scrim"
        aria-label="Fermer la navigation"
        onClick={onClose}
      />
      <div className="admin-drawer__panel" ref={rootRef}>
        <div className="admin-drawer__head">
          <AdminBrand />
          <button
            ref={closeRef}
            type="button"
            className="admin-drawer__close"
            aria-label="Fermer la navigation"
            onClick={onClose}
          >
            <Icon name="close" size={22} />
          </button>
        </div>
        <AdminNavigation onNavigate={onClose} />
        <div className="admin-drawer__foot">
          <span className="admin-avatar">{adminInitials(admin)}</span>
          <div>
            <strong>{admin?.display_name || 'Administrateur'}</strong>
            <span>{roleLabel(admin?.role)}</span>
          </div>
        </div>
      </div>
    </div>
  )
}
