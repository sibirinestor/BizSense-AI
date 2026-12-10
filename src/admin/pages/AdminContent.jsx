import { useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { AdminPanelState } from '../components/index.js'

export default function AdminContent() {
  const { api, hasPermission } = useAdminAuth()
  const canWrite = hasPermission('admin:content:write')
  const resource = useAdminResource((s) => api.superadminAnnouncements({ signal: s }))
  const [form, setForm] = useState({ title: '', body: '', kind: 'info', target: 'all', status: 'draft' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  async function create(e) {
    e.preventDefault(); setBusy(true); setError(null)
    try { await api.createSuperadminAnnouncement(form); setForm({ title: '', body: '', kind: 'info', target: 'all', status: 'draft' }); resource.reload() } catch (err) { setError(err?.message || 'Impossible de créer l’annonce.') } finally { setBusy(false) }
  }

  async function setAnnouncementStatus(announcement, status) {
    setBusy(true); setError(null)
    try { await api.updateSuperadminAnnouncement(announcement.id, { status }); resource.reload() } catch (err) { setError(err?.message || 'Impossible de mettre à jour l’annonce.') } finally { setBusy(false) }
  }

  return (
    <div className="admin-page">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Gestion · Contenu</p>
          <h1 className="admin-page__title">Contenu et annonces</h1>
          <p className="admin-page__sub">Annonces stockées localement. Aucun envoi externe WhatsApp/email/SMS n’est déclenché par leur création.</p>
        </div>
        <button type="button" className="admin-btn admin-btn--ghost" onClick={resource.reload}><Icon name="reconcile" size={16} />Actualiser</button>
      </header>

      {error ? <p className="admin-field__error" role="alert">{error}</p> : null}

      <section className="admin-card" aria-label="Annonces">
        <header className="admin-card__head"><h2>Annonces</h2><span className="admin-meta">{resource.data?.items?.length || 0}</span></header>
        {resource.status === 'loading' ? <div className="admin-skeleton admin-skeleton--panel" aria-busy="true" /> : resource.status === 'error' ? <AdminPanelState title="Annonces" message={resource.error?.message || 'Chargement impossible.'} tone="danger" actionLabel="Réessayer" onAction={resource.reload} /> : !(resource.data?.items || []).length ? <AdminPanelState title="Annonces" message="Aucune annonce pour le moment." /> : (
          <ul className="admin-permission-list">
            {(resource.data?.items || []).map((a) => (
              <li key={a.id}><span><strong>{a.title}</strong> · {a.kind} · {a.status}</span><span><span className="admin-meta">{a.published_at ? String(a.published_at).slice(0, 10) : '—'}</span>{canWrite ? <span className="admin-row-actions"> {a.status !== 'published' ? <button type="button" className="admin-btn admin-btn--ghost admin-btn--sm" disabled={busy} onClick={() => setAnnouncementStatus(a, 'published')}>Publier (stockage)</button> : null} {a.status !== 'archived' ? <button type="button" className="admin-btn admin-btn--ghost admin-btn--sm" disabled={busy} onClick={() => setAnnouncementStatus(a, 'archived')}>Archiver</button> : null}</span> : null}</span></li>
            ))}
          </ul>
        )}
        {resource.data?.note ? <p className="admin-hint">{resource.data.note}</p> : null}
      </section>

      {canWrite ? (
        <form className="admin-card" style={{ marginTop: 16 }} onSubmit={create} aria-label="Créer une annonce">
          <header className="admin-card__head"><h2>Nouvelle annonce</h2></header>
          <div className="admin-filters">
            <label className="admin-field"><span className="admin-field__label">Titre</span><input className="admin-input" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} required /></label>
            <label className="admin-field"><span className="admin-field__label">Type</span><select className="admin-input admin-select" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}><option value="info">Info</option><option value="warning">Alerte</option><option value="maintenance">Maintenance</option><option value="success">Succès</option></select></label>
            <label className="admin-field"><span className="admin-field__label">Statut</span><select className="admin-input admin-select" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}><option value="draft">Brouillon</option><option value="published">Publiée (stockage local)</option><option value="archived">Archivée</option></select></label>
          </div>
          <label className="admin-field" style={{ marginTop: 12 }}><span className="admin-field__label">Corps</span><textarea className="admin-input admin-textarea" rows={4} value={form.body} onChange={(e) => setForm({ ...form, body: e.target.value })} required /></label>
          <div className="admin-filters__actions" style={{ marginTop: 12 }}><button type="submit" className="admin-btn admin-btn--primary" disabled={busy}>Enregistrer (sans envoi externe)</button></div>
        </form>
      ) : <p className="admin-hint">Permission `admin:content:write` requise pour créer des annonces (non délégable).</p>}
    </div>
  )
}
