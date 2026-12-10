import { useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminActionDialog } from '../components/AdminActionDialog.jsx'
import { AdminPanelState, AdminTable, AdminPagination } from '../components/index.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { operationsErrorMessage } from '../lib/adminOperations.js'

const STATUS_LABELS = { open: 'Ouvert', in_progress: 'En cours', resolved: 'Résolu' }
const PRIORITY_LABELS = { low: 'Faible', normal: 'Normale', high: 'Haute', urgent: 'Urgent' }

function normalizeTickets(payload) {
  if (!payload || !Array.isArray(payload.items)) throw new Error('Réponse invalide')
  return { items: payload.items, pagination: payload.pagination }
}

export default function AdminSupport() {
  const { api, hasPermission } = useAdminAuth()
  const canWrite = hasPermission('admin:support:manage') || hasPermission('admin:user:write')
  const [filters, setFilters] = useState({ status: '', priority: '', page: 1, page_size: 25 })
  const [dialog, setDialog] = useState(null)
  const [form, setForm] = useState({ subject: '', body: '', priority: 'normal', status: 'open', comment: '' })
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  const list = useAdminResource(
    (signal) => api.supportTickets(filters, { signal }).then(normalizeTickets),
    { deps: Object.values(filters) },
  )

  function openDialog(kind, ticket = null) {
    setDialog({ kind, ticket })
    setForm({
      subject: ticket?.subject || '',
      body: ticket?.body || '',
      priority: ticket?.priority || 'normal',
      status: ticket?.status || 'open',
      comment: '',
    })
    setError(null)
  }

  async function submitDialog() {
    setBusy(true)
    setError(null)
    try {
      if (dialog.kind === 'create') {
        await api.createSupportTicket({
          subject: form.subject.trim(),
          body: form.body.trim(),
          priority: form.priority,
        })
      } else if (dialog.kind === 'update') {
        await api.updateSupportTicket(dialog.ticket.id, {
          status: form.status,
          priority: form.priority,
        })
      } else if (dialog.kind === 'comment') {
        await api.addSupportComment(dialog.ticket.id, form.comment.trim())
      }
      setDialog(null)
      list.reload()
    } catch (err) {
      setError(err?.message || 'Impossible d’enregistrer le ticket.')
    } finally {
      setBusy(false)
    }
  }

  const canConfirm = dialog?.kind === 'create'
    ? form.subject.trim().length >= 3 && form.body.trim().length >= 3
    : dialog?.kind === 'comment'
      ? form.comment.trim().length > 0
      : Boolean(form.status && form.priority)

  const columns = [
    { key: 'subject', label: 'Sujet', render: (row) => <span><strong>{row.subject}</strong><small> · {row.id.slice(0, 8)}</small></span> },
    { key: 'priority', label: 'Priorité', render: (row) => PRIORITY_LABELS[row.priority] || row.priority },
    {
      key: 'status',
      label: 'Statut',
      render: (row) => (
        <span className={`admin-status-pill admin-status-pill--${row.status === 'resolved' ? 'ok' : row.status === 'open' ? 'warn' : 'muted'}`}>
          {STATUS_LABELS[row.status] || row.status}
        </span>
      ),
    },
    { key: 'comments', label: 'Commentaires', render: (row) => (row.comments || []).length },
    { key: 'created_at', label: 'Créé le', render: (row) => row.created_at ? row.created_at.slice(0, 10) : '—' },
    {
      key: 'actions',
      label: 'Actions',
      render: (row) => canWrite ? (
        <div className="admin-row-actions">
          <button type="button" className="admin-btn admin-btn--ghost admin-btn--sm" onClick={() => openDialog('comment', row)}>Commenter</button>
          <button type="button" className="admin-btn admin-btn--ghost admin-btn--sm" onClick={() => openDialog('update', row)}>Modifier</button>
        </div>
      ) : '—',
    },
  ]

  return (
    <div className="admin-page admin-support">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Gestion · Support</p>
          <h1 className="admin-page__title">Support</h1>
          <p className="admin-page__sub">Tickets internes réels, attribués et journalisés. Aucun ticket n’est généré automatiquement.</p>
        </div>
        <div className="admin-page__actions">
          {canWrite ? (
            <button type="button" className="admin-btn admin-btn--primary" onClick={() => openDialog('create')}>
              <Icon name="plus" size={15} />
              Nouveau ticket
            </button>
          ) : null}
          <button type="button" className="admin-btn admin-btn--ghost" onClick={list.reload} disabled={list.status === 'loading' || list.status === 'refreshing'}>
            <Icon name="reconcile" size={16} />
            Actualiser
          </button>
        </div>
      </header>

      <form className="admin-filters" onSubmit={(event) => { event.preventDefault(); setFilters((current) => ({ ...current, page: 1 })) }}>
        <label className="admin-field">
          <span className="admin-field__label">Statut</span>
          <select className="admin-input admin-select" value={filters.status} onChange={(e) => setFilters((current) => ({ ...current, status: e.target.value, page: 1 }))}>
            <option value="">Tous</option>
            {Object.entries(STATUS_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label className="admin-field">
          <span className="admin-field__label">Priorité</span>
          <select className="admin-input admin-select" value={filters.priority} onChange={(e) => setFilters((current) => ({ ...current, priority: e.target.value, page: 1 }))}>
            <option value="">Toutes</option>
            {Object.entries(PRIORITY_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <div className="admin-filters__actions">
          <button type="submit" className="admin-btn admin-btn--primary"><Icon name="search" size={15} /> Filtrer</button>
          <button type="button" className="admin-btn admin-btn--ghost" onClick={() => setFilters({ status: '', priority: '', page: 1, page_size: 25 })}>Réinitialiser</button>
        </div>
      </form>

      {list.status === 'loading' ? (
        <div className="admin-table-skeleton" aria-busy="true"><span className="sr-only">Chargement des tickets…</span></div>
      ) : list.status === 'error' ? (
        <AdminPanelState title="Support" message={operationsErrorMessage(list.error, 'Les tickets n’ont pas pu être chargés.')} tone="danger" actionLabel="Réessayer" onAction={list.reload} />
      ) : list.data.items.length === 0 ? (
        <AdminPanelState title="Support" message="Aucun ticket ne correspond aux critères sélectionnés." />
      ) : (
        <>
          <AdminTable columns={columns} rows={list.data.items} rowKey={(row) => row.id} caption="Tickets de support" />
          <AdminPagination pagination={list.data.pagination} onPageChange={(page) => setFilters((current) => ({ ...current, page }))} onPageSizeChange={(page_size) => setFilters((current) => ({ ...current, page_size }))} label="tickets" />
        </>
      )}

      <AdminActionDialog
        open={Boolean(dialog)}
        title={dialog?.kind === 'create' ? 'Nouveau ticket' : dialog?.kind === 'comment' ? 'Ajouter un commentaire' : 'Modifier le ticket'}
        description="Les actions sont enregistrées dans le journal d’audit."
        confirmLabel={dialog?.kind === 'create' ? 'Créer' : dialog?.kind === 'comment' ? 'Ajouter' : 'Enregistrer'}
        canConfirm={canConfirm}
        pending={busy}
        error={error}
        onCancel={() => setDialog(null)}
        onConfirm={submitDialog}
      >
        {dialog?.kind === 'create' ? (
          <>
            <label className="admin-field"><span className="admin-field__label">Sujet</span><input className="admin-input" value={form.subject} onChange={(e) => setForm({ ...form, subject: e.target.value })} /></label>
            <label className="admin-field"><span className="admin-field__label">Description</span><textarea className="admin-input admin-textarea" rows={4} value={form.body} onChange={(e) => setForm({ ...form, body: e.target.value })} /></label>
            <label className="admin-field"><span className="admin-field__label">Priorité</span><select className="admin-input admin-select" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>{Object.entries(PRIORITY_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          </>
        ) : null}
        {dialog?.kind === 'comment' ? (
          <label className="admin-field"><span className="admin-field__label">Commentaire interne</span><textarea className="admin-input admin-textarea" rows={4} value={form.comment} onChange={(e) => setForm({ ...form, comment: e.target.value })} /></label>
        ) : null}
        {dialog?.kind === 'update' ? (
          <>
            <label className="admin-field"><span className="admin-field__label">Statut</span><select className="admin-input admin-select" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>{Object.entries(STATUS_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
            <label className="admin-field"><span className="admin-field__label">Priorité</span><select className="admin-input admin-select" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>{Object.entries(PRIORITY_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          </>
        ) : null}
      </AdminActionDialog>
    </div>
  )
}
