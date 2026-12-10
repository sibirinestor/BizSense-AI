import { useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminLink } from './AdminLink.jsx'
import { adminPath } from '../router/adminRoutes.js'

function resultToHref(r) {
  if (!r?.path) return adminPath('dashboard')
  // Les chemins backend sont relatifs à la base admin (ex. /merchants/xxx)
  return adminPath(r.path)
}

export function AdminGlobalSearch() {
  const { api } = useAdminAuth()
  const [q, setQ] = useState('')
  const [results, setResults] = useState([])
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(false)

  async function run(value) {
    const query = value.trim()
    if (query.length < 2) { setResults([]); return }
    setLoading(true)
    try {
      const data = await api.globalSearch(query)
      setResults(data?.results || [])
      setOpen(true)
    } catch {
      setResults([])
    } finally { setLoading(false) }
  }

  return (
    <div className="admin-global-search" style={{ position: 'relative', minWidth: 200 }}>
      <label className="sr-only" htmlFor="admin-global-search-input">Recherche globale</label>
      <input
        id="admin-global-search-input"
        className="admin-input"
        type="search"
        placeholder="Rechercher (perm. backend)…"
        value={q}
        onChange={(e) => { setQ(e.target.value); run(e.target.value) }}
        onFocus={() => results.length && setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 200)}
      />
      {open && (loading || results.length > 0) ? (
        <div className="admin-card" style={{ position: 'absolute', top: 'calc(100% + 6px)', left: 0, right: 0, zIndex: 50, padding: 8, maxHeight: 360, overflow: 'auto' }} role="listbox" aria-label="Résultats de recherche">
          {loading ? <p className="admin-hint">Recherche…</p> : results.map((r) => (
            <AdminLink key={`${r.kind}-${r.id}`} to={resultToHref(r)} className="admin-nav__link" onClick={() => setOpen(false)}>
              <Icon name="search" size={14} />
              <span>{r.label}</span>
              <span className="admin-meta">{r.kind}{r.meta ? ` · ${r.meta}` : ''}</span>
            </AdminLink>
          ))}
          {!loading && results.length === 0 ? <p className="admin-hint">Aucun résultat.</p> : null}
        </div>
      ) : null}
    </div>
  )
}
