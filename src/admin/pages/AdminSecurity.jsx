import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { AdminPanelState } from '../components/index.js'

export default function AdminSecurity() {
  const { api } = useAdminAuth()
  const resource = useAdminResource((s) => api.securitySummary({ signal: s }))
  const data = resource.data
  return (
    <div className="admin-page">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Sécurité · Administration</p>
          <h1 className="admin-page__title">Sécurité</h1>
          <p className="admin-page__sub">Vue de synthèse fondée sur le journal d’audit réel. Aucun secret n’est affiché. Les sessions sont invalidées par révocation de version de jeton.</p>
        </div>
        <button type="button" className="admin-btn admin-btn--ghost" onClick={resource.reload}><Icon name="reconcile" size={16} />Actualiser</button>
      </header>

      {resource.status === 'loading' ? <div className="admin-skeleton admin-skeleton--panel" aria-busy="true" /> : resource.status === 'error' ? <AdminPanelState title="Sécurité" message={resource.error?.message || 'Chargement impossible.'} tone="danger" actionLabel="Réessayer" onAction={resource.reload} /> : data ? (
        <>
          <section className="admin-card" aria-label="Résumé sécurité">
            <header className="admin-card__head"><h2>Résumé</h2></header>
            <dl className="admin-kv admin-kv--compact">
              <div><dt>Refus d’accès (total)</dt><dd>{data.denied_total ?? 0}</dd></div>
              <div><dt>Source</dt><dd>Journal d’audit (append-only)</dd></div>
            </dl>
            <p className="admin-hint">{data.note}</p>
          </section>

          <section className="admin-card" style={{ marginTop: 16 }} aria-label="Refus récents">
            <header className="admin-card__head"><h2>Refus / échecs récents</h2></header>
            {!(data.recent_denied || []).length ? <p className="admin-hint">Aucun refus récent.</p> : (
              <ul className="admin-permission-list">
                {data.recent_denied.map((r) => (
                  <li key={r.id}><span>{r.action} · {r.resource_type || '—'}</span><span className="admin-meta">{r.status} · {r.actor_role || '—'} · {r.created_at ? String(r.created_at).slice(0, 19) : ''}</span></li>
                ))}
              </ul>
            )}
          </section>

          <section className="admin-card" style={{ marginTop: 16 }} aria-label="Connexions admin">
            <header className="admin-card__head"><h2>Connexions admin récentes</h2></header>
            {!(data.recent_admin_logins || []).length ? <p className="admin-hint">Aucune entrée.</p> : (
              <ul className="admin-permission-list">
                {data.recent_admin_logins.map((r) => (
                  <li key={r.id}><span>{r.action}</span><span className="admin-meta">{r.status} · {r.actor_role || '—'} · {r.created_at ? String(r.created_at).slice(0, 19) : ''}</span></li>
                ))}
              </ul>
            )}
          </section>
        </>
      ) : null}
    </div>
  )
}
