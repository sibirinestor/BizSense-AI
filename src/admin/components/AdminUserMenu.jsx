import { useEffect, useRef, useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { adminInitials } from '../lib/adminIdentity.js'
import { useAdminRouter } from '../router/adminRouter.jsx'

function SignOutIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true" focusable="false">
      <path d="M9.5 4.5H6.2A1.7 1.7 0 0 0 4.5 6.2v11.6a1.7 1.7 0 0 0 1.7 1.7h3.3" />
      <path d="M10.2 12h9.3m0 0-3.6-3.6M19.5 12l-3.6 3.6" />
    </svg>
  )
}

export function AdminUserMenu() {
  const { admin, logout } = useAdminAuth()
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const rootRef = useRef(null)
  const triggerRef = useRef(null)

  useEffect(() => {
    if (!open) return undefined
    function onPointerDown(event) {
      if (!rootRef.current || !rootRef.current.contains(event.target)) {
        setOpen(false)
      }
    }
    function onKeyDown(event) {
      if (event.key === 'Escape') {
        setOpen(false)
        triggerRef.current?.focus()
      }
    }
    document.addEventListener('mousedown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [open])

  async function handleLogout() {
    if (busy) return
    setBusy(true)
    try {
      await logout()
    } finally {
      setBusy(false)
      setOpen(false)
    }
  }

  return (
    <div className="admin-user-menu" ref={rootRef}>
      <button
        type="button"
        ref={triggerRef}
        className="admin-user-menu__trigger"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Compte ${admin?.display_name || admin?.email || 'administrateur'}`}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="admin-avatar" aria-hidden="true">
          {adminInitials(admin)}
        </span>
        <span className="admin-user-menu__name">{admin?.display_name || 'Administrateur'}</span>
        <Icon name="chevronDown" size={14} />
      </button>

      {open ? (
        <div className="admin-user-menu__panel" role="menu" aria-label="Compte administrateur">
          <div className="admin-user-menu__identity">
            <span className="admin-avatar" aria-hidden="true">
              {adminInitials(admin)}
            </span>
            <div>
              <strong>{admin?.display_name || 'Administrateur'}</strong>
              <span>{admin?.email || '·'}</span>
            </div>
          </div>
          <button
            type="button"
            className="admin-user-menu__item admin-user-menu__signout"
            role="menuitem"
            onClick={handleLogout}
            disabled={busy}
          >
            <SignOutIcon />
            <span>{busy ? 'Déconnexion…' : 'Se déconnecter'}</span>
          </button>
        </div>
      ) : null}
    </div>
  )
}
