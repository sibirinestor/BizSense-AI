import { useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { AdminReasonDialog } from '../components/index.js'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { AdminPanelState, AdminTable } from '../components/index.js'

const LIFECYCLE_LABELS = {
  in_period: 'En période',
  expired_pending: 'Période terminée (à clôturer)',
  expired: 'Expiré',
  closed: 'Clôturé',
  open_ended: 'Sans fin de période',
}

const PERIODS = [{ value: 'monthly', label: 'Mensuel' }, { value: 'quarterly', label: 'Trimestriel' }, { value: 'yearly', label: 'Annuel' }, { value: 'one_time', label: 'Ponctuel' }]
const STATUSES = ['trial', 'active', 'past_due', 'expired', 'cancelled', 'suspended']
const ACTIVE_STATUSES = ['trial', 'active', 'past_due']
const SOURCES = ['manual', 'trial', 'comp']

export default function AdminSubscriptions() {
  const { api, hasPermission } = useAdminAuth()
  const canWrite = hasPermission('admin:subscription:write')
  const plans = useAdminResource((s) => api.superadminPlans({ signal: s }))
  const subs = useAdminResource((s) => api.superadminSubscriptions({ page: 1, page_size: 25 }, { signal: s }))
  const [planForm, setPlanForm] = useState({ code: '', name: '', price_xof: 0, period: 'monthly', is_active: true, trial_days: 0, description: '' })
  const [subForm, setSubForm] = useState({ business_id: '', plan_code: '', status: 'trial', source: 'manual', reason: '' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [lifecycleAction, setLifecycleAction] = useState(null) // { kind: 'close'|'renew', row }

  async function createPlan(e) {
    e.preventDefault(); setBusy(true); setError(null)
    try { await api.createSuperadminPlan({ ...planForm, price_xof: Number(planForm.price_xof) || 0, trial_days: Number(planForm.trial_days) || 0 }); setPlanForm({ code: '', name: '', price_xof: 0, period: 'monthly', is_active: true, trial_days: 0, description: '' }); plans.reload() } catch (err) { setError(err?.message || 'Impossible de créer le plan.') } finally { setBusy(false) }
  }
  async function assign(e) {
    e.preventDefault(); setBusy(true); setError(null)
    try { await api.createSuperadminSubscription(subForm); setSubForm({ business_id: '', plan_code: '', status: 'trial', source: 'manual', reason: '' }); subs.reload() } catch (err) { setError(err?.message || "Impossible d'assigner l'abonnement.") } finally { setBusy(false) }
  }

  // Lot D : clôture/renouvellement explicites via AdminReasonDialog
  // (motif strict + confirmation) ; seul le serveur confirme l'effet.
  async function confirmLifecycleAction(reason) {
    if (!lifecycleAction) return
    try {
      if (lifecycleAction.kind === 'close') {
        await api.closeSuperadminSubscription(lifecycleAction.row.id, { reason })
      } else {
        await api.renewSuperadminSubscription(lifecycleAction.row.id, reason)
      }
      setLifecycleAction(null)
      subs.reload()
    } catch (err) {
      throw new Error(err?.message || 'Action impossible.')
    }
  }

  return (
    <div className="admin-page">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Gestion · Abonnements</p>
          <h1 className="admin-page__title">Abonnements et plans</h1>
          <p className="admin-page__sub">Plans configurables (sans code). Les abonnements sont assignés manuellement/essai/offert ; aucun paiement n’est simulé comme réussi. Toute action sensible est auditée.</p>
        </div>
        <button type="button" className="admin-btn admin-btn--ghost" onClick={() => { plans.reload(); subs.reload() }}><Icon name="reconcile" size={16} />Actualiser</button>
      </header>

      {error ? <p className="admin-field__error" role="alert">{error}</p> : null}

      <section className="admin-card" aria-label="Plans">
        <header className="admin-card__head"><h2>Plans</h2><span className="admin-meta">{plans.data?.items?.length || 0} plan(s) · facturation réelle : non configurée</span></header>
        {plans.status === 'loading' ? <div className="admin-skeleton admin-skeleton--panel" aria-busy="true" /> : plans.status === 'error' ? <AdminPanelState title="Plans" message={plans.error?.message || 'Chargement impossible.'} tone="danger" actionLabel="Réessayer" onAction={plans.reload} /> : (
          <AdminTable
            columns={[
              { key: 'code', label: 'Code' },
              { key: 'name', label: 'Nom' },
              { key: 'price_xof', label: 'Prix XOF' },
              { key: 'period', label: 'Période' },
              { key: 'active', label: 'Actif', render: (r) => r.active ? 'Oui' : 'Non' },
              { key: 'trial_days', label: 'Essai (j)' },
            ]}
            rows={plans.data?.items || []}
            rowKey={(r) => r.code}
            caption="Plans d’abonnement"
          />
        )}
        {!plans.data?.items?.length && plans.status === 'ready' ? <p className="admin-hint">Aucun plan configuré.</p> : null}
        {canWrite ? (
          <form className="admin-filters" onSubmit={createPlan} aria-label="Créer un plan" style={{ marginTop: 16 }}>
            <label className="admin-field"><span className="admin-field__label">Code</span><input className="admin-input" value={planForm.code} onChange={(e) => setPlanForm({ ...planForm, code: e.target.value })} required /></label>
            <label className="admin-field"><span className="admin-field__label">Nom</span><input className="admin-input" value={planForm.name} onChange={(e) => setPlanForm({ ...planForm, name: e.target.value })} required /></label>
            <label className="admin-field"><span className="admin-field__label">Prix XOF</span><input className="admin-input" type="number" min="0" value={planForm.price_xof} onChange={(e) => setPlanForm({ ...planForm, price_xof: e.target.value })} /></label>
            <label className="admin-field"><span className="admin-field__label">Période</span><select className="admin-input admin-select" value={planForm.period} onChange={(e) => setPlanForm({ ...planForm, period: e.target.value })}>{PERIODS.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}</select></label>
            <label className="admin-field"><span className="admin-field__label">Essai (jours)</span><input className="admin-input" type="number" min="0" value={planForm.trial_days} onChange={(e) => setPlanForm({ ...planForm, trial_days: e.target.value })} /></label>
            <div className="admin-filters__actions"><button type="submit" className="admin-btn admin-btn--primary" disabled={busy}>Créer le plan</button></div>
          </form>
        ) : <p className="admin-hint">Permission `admin:subscription:write` requise pour modifier les plans (non délégable).</p>}
      </section>

      <section className="admin-card" aria-label="Abonnements" style={{ marginTop: 16 }}>
        <header className="admin-card__head"><h2>Abonnements par entreprise</h2><span className="admin-meta">{subs.data?.pagination?.total || 0} enregistrement(s)</span></header>
        {subs.status === 'loading' ? <div className="admin-skeleton admin-skeleton--panel" aria-busy="true" /> : subs.status === 'error' ? <AdminPanelState title="Abonnements" message={subs.error?.message || 'Chargement impossible.'} tone="danger" actionLabel="Réessayer" onAction={subs.reload} /> : (
          <AdminTable
            columns={[
              { key: 'business_name', label: 'Entreprise', render: (r) => r.business_name || r.business_id },
              { key: 'plan_code', label: 'Plan' },
              { key: 'status', label: 'Statut' },
              { key: 'source', label: 'Source' },
              { key: 'amount_xof', label: 'Montant (XOF)' },
              { key: 'current_period_end', label: 'Fin période', render: (r) => r.current_period_end ? String(r.current_period_end).slice(0, 10) : '—' },
              { key: 'lifecycle', label: 'Cycle', render: (r) => LIFECYCLE_LABELS[r.lifecycle?.state] || r.lifecycle?.state || '—' },
              ...(canWrite ? [{
                key: 'actions',
                label: 'Actions',
                render: (r) => ACTIVE_STATUSES.includes(r.status) ? (
                  <span className="admin-row-actions">
                    <button type="button" className="admin-btn admin-btn--ghost admin-btn--sm" disabled={busy} onClick={() => setLifecycleAction({ kind: 'renew', row: r })}>Renouveler</button>
                    <button type="button" className="admin-btn admin-btn--ghost admin-btn--sm" disabled={busy} onClick={() => setLifecycleAction({ kind: 'close', row: r })}>Clôturer</button>
                  </span>
                ) : '—',
              }] : []),
            ]}
            rows={subs.data?.items || []}
            rowKey={(r) => r.id}
            caption="Abonnements"
          />
        )}
        {!subs.data?.items?.length && subs.status === 'ready' ? <p className="admin-hint">Aucun abonnement enregistré.</p> : null}
        {canWrite ? (
          <form className="admin-filters" onSubmit={assign} aria-label="Assigner un abonnement" style={{ marginTop: 16 }}>
            <label className="admin-field"><span className="admin-field__label">ID entreprise</span><input className="admin-input" value={subForm.business_id} onChange={(e) => setSubForm({ ...subForm, business_id: e.target.value })} required /></label>
            <label className="admin-field"><span className="admin-field__label">Code plan</span><input className="admin-input" value={subForm.plan_code} onChange={(e) => setSubForm({ ...subForm, plan_code: e.target.value })} required /></label>
            <label className="admin-field"><span className="admin-field__label">Statut</span><select className="admin-input admin-select" value={subForm.status} onChange={(e) => setSubForm({ ...subForm, status: e.target.value })}>{STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}</select></label>
            <label className="admin-field"><span className="admin-field__label">Source</span><select className="admin-input admin-select" value={subForm.source} onChange={(e) => setSubForm({ ...subForm, source: e.target.value })}>{SOURCES.map((s) => <option key={s} value={s}>{s}</option>)}</select></label>
            <label className="admin-field" style={{ minWidth: 260 }}><span className="admin-field__label">Motif (obligatoire)</span><input className="admin-input" value={subForm.reason} onChange={(e) => setSubForm({ ...subForm, reason: e.target.value })} required /></label>
            <div className="admin-filters__actions"><button type="submit" className="admin-btn admin-btn--primary" disabled={busy}>Assigner</button></div>
          </form>
        ) : null}
      </section>

      <AdminReasonDialog
        open={Boolean(lifecycleAction)}
        title={lifecycleAction?.kind === 'close' ? 'Clôturer l’abonnement' : 'Renouveler l’abonnement'}
        description={lifecycleAction?.kind === 'close'
          ? 'L’abonnement actif passera au statut « expiré ». Aucun paiement n’est impliqué.'
          : 'La fin de période sera prolongée de manière explicite. Le montant assigné (snapshot) ne change pas.'}
        consequences={[
          'Aucune donnée de commerce, vente, dépense ou solde n’est modifiée.',
          'L’action est journalisée avec son motif administratif.',
        ]}
        confirmLabel={lifecycleAction?.kind === 'close' ? 'Confirmer la clôture' : 'Confirmer le renouvellement'}
        onCancel={() => setLifecycleAction(null)}
        onConfirm={confirmLifecycleAction}
      />
    </div>
  )
}
