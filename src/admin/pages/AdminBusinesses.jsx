import { useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { formatNumber } from '../../lib/format.js'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminActionDialog } from '../components/AdminActionDialog.jsx'
import { AdminPanelState, AdminTable, AdminPagination } from '../components/index.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { AdminLink } from '../components/AdminLink.jsx'
import { businessDetailHref, cleanMerchantReason } from '../lib/adminMerchants.js'
import { operationsErrorMessage } from '../lib/adminOperations.js'

const EMPTY_FILTERS = { search: '', city: '', page: 1, page_size: 25 }

function normalizeBusinesses(payload) {
  if (!payload || !Array.isArray(payload.items)) {
    throw new Error('Réponse invalide')
  }
  return {
    items: payload.items.map((row) => ({
      id: row.id,
      name: row.name,
      ownerId: row.owner_id,
      ownerEmail: row.owner_email,
      ownerName: row.owner_name,
      city: row.city,
      timezone: row.timezone,
      currency: row.currency,
      createdAt: row.created_at,
      status: row.status,
      transactionCount: row.transaction_count || 0,
      identities: row.whatsapp_identities || [],
    })),
    pagination: payload.pagination,
  }
}

export default function AdminBusinesses() {
  const { api, hasPermission } = useAdminAuth()
  const canReadPhone = hasPermission('admin:pii:phone:read')
  const [filters, setFilters] = useState(EMPTY_FILTERS)
  const [phoneTarget, setPhoneTarget] = useState(null)
  const [phoneReason, setPhoneReason] = useState('')
  const [phoneError, setPhoneError] = useState(null)
  const [phoneBusy, setPhoneBusy] = useState(false)
  const [phoneData, setPhoneData] = useState(null)

  const list = useAdminResource(
    (signal) => api.businesses(filters, { signal }).then(normalizeBusinesses),
    { deps: Object.values(filters) },
  )

  function patch(next) {
    setFilters((current) => ({ ...current, ...next, page: next.page ?? 1 }))
  }

  function reasonError() {
    try {
      cleanMerchantReason(phoneReason)
      return null
    } catch (error) {
      return error.message
    }
  }

  async function revealPhone() {
    setPhoneBusy(true)
    setPhoneError(null)
    try {
      const result = await api.businessPhone(phoneTarget.id, phoneReason.trim())
      setPhoneData(result)
      setPhoneTarget(null)
      setPhoneReason('')
    } catch (error) {
      setPhoneError(error?.message || 'Impossible de consulter ce numéro.')
    } finally {
      setPhoneBusy(false)
    }
  }

  const columns = [
    {
      key: 'name',
      label: 'Commerce',
      render: (row) => (
        <span>

          <AdminLink to={businessDetailHref(row.id)}>
            <strong>{row.name || '—'}</strong>
          </AdminLink>

          {row.ownerName ? <small> · {row.ownerName}</small> : null}
        </span>
      ),
    },
    { key: 'ownerEmail', label: 'Propriétaire', render: (row) => row.ownerEmail || '·' },
    { key: 'city', label: 'Ville', render: (row) => row.city || '·' },
    {
      key: 'status',
      label: 'Statut',
      render: (row) => (
        <span className={`admin-status-pill admin-status-pill--${row.status === 'active' ? 'ok' : 'warn'}`}>
          {row.status === 'active' ? 'Actif' : 'Inactif'}
        </span>
      ),
    },
    { key: 'transactions', label: 'Opérations', render: (row) => formatNumber(row.transactionCount) },
    {
      key: 'whatsapp',
      label: 'WhatsApp',
      render: (row) => (row.identities.length
        ? `${formatNumber(row.identities.length)} identité(s)`
        : '·'),
    },
    {
      key: 'createdAt',
      label: 'Créé le',
      render: (row) => (row.createdAt ? String(row.createdAt).slice(0, 10) : '·'),
    },
    {
      key: 'actions',
      label: 'Actions',

      render: (row) => (
        <span className="admin-row-actions">
          <AdminLink to={businessDetailHref(row.id)} className="admin-btn admin-btn--ghost admin-btn--sm">
            Détail
          </AdminLink>
          {canReadPhone ? (
            <button
              type="button"
              className="admin-btn admin-btn--ghost admin-btn--sm"
              onClick={() => {
                setPhoneData(null)
                setPhoneError(null)
                setPhoneReason('')
                setPhoneTarget(row)
              }}
            >
              Voir le numéro
            </button>
          ) : null}
        </span>
      ),

    },
  ]

  const rows = list.data?.items || []

  return (
    <div className="admin-page admin-businesses">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Activité · Plateforme</p>
          <h1 className="admin-page__title">Entreprises</h1>
          <p className="admin-page__sub">
            Commerces enregistrés par les commerçants. Les données affichées proviennent du backend.
          </p>
        </div>
        <button type="button" className="admin-btn admin-btn--ghost" onClick={list.reload} disabled={list.status === 'loading' || list.status === 'refreshing'}>
          <Icon name="reconcile" size={16} />
          Actualiser
        </button>
      </header>

      <form className="admin-filters" onSubmit={(event) => { event.preventDefault(); patch({ page: 1 }) }} aria-label="Filtrer les entreprises">
        <label className="admin-field admin-filters__search">
          <span className="admin-field__label">Recherche</span>
          <input className="admin-input" type="search" value={filters.search} onChange={(e) => patch({ search: e.target.value })} placeholder="Nom du commerce, propriétaire" />
        </label>
        <label className="admin-field">
          <span className="admin-field__label">Ville</span>
          <input className="admin-input" value={filters.city} onChange={(e) => patch({ city: e.target.value })} placeholder="Ex. : Lomé" />
        </label>
        <div className="admin-filters__actions">
          <button type="submit" className="admin-btn admin-btn--primary"><Icon name="search" size={15} /> Filtrer</button>
          <button type="button" className="admin-btn admin-btn--ghost" onClick={() => setFilters(EMPTY_FILTERS)}>Réinitialiser</button>
        </div>
      </form>

      {phoneData ? (
        <section className="admin-card" aria-label="Numéro consulté">
          <header className="admin-card__head"><h2>Numéro du propriétaire</h2></header>
          <dl className="admin-kv admin-kv--compact">
            <div><dt>Téléphone</dt><dd>{phoneData.phone_number || '·'}</dd></div>
            <div><dt>Téléphone canonicalisé</dt><dd>{phoneData.phone_e164 || '·'}</dd></div>
            <div><dt>Identités WhatsApp</dt><dd>{formatNumber((phoneData.whatsapp_identities || []).length)}</dd></div>
          </dl>
          <p className="admin-hint">Cette consultation a été journalisée côté serveur.</p>
        </section>
      ) : null}

      {list.status === 'loading' ? (
        <div className="admin-table-skeleton" aria-busy="true"><span className="sr-only">Chargement des entreprises…</span></div>
      ) : list.status === 'error' ? (
        <AdminPanelState title="Entreprises" message={operationsErrorMessage(list.error, 'Les entreprises n’ont pas pu être chargées.')} tone="danger" actionLabel="Réessayer" onAction={list.reload} />
      ) : rows.length === 0 ? (
        <AdminPanelState title="Entreprises" message="Aucune entreprise ne correspond aux critères sélectionnés." />
      ) : (
        <>
          <AdminTable columns={columns} rows={rows} rowKey={(row) => row.id} caption="Entreprises de la plateforme" />
          <AdminPagination pagination={list.data.pagination} onPageChange={(page) => patch({ page })} onPageSizeChange={(page_size) => patch({ page_size })} disabled={list.status === 'refreshing'} label="entreprises" />
        </>
      )}

      <AdminActionDialog
        open={Boolean(phoneTarget)}
        title="Consulter un numéro"
        description="Cette consultation sensible est réservée aux administrateurs autorisés et sera journalisée."
        confirmLabel="Consulter le numéro"
        canConfirm={!reasonError()}
        pending={phoneBusy}
        error={phoneError || reasonError()}
        onCancel={() => setPhoneTarget(null)}
        onConfirm={revealPhone}
      >
        <p className="admin-modal__description">Commerce : {phoneTarget?.name || '·'}</p>
        <label className="admin-field">
          <span className="admin-field__label">Motif administratif</span>
          <textarea className="admin-input admin-textarea" rows={3} value={phoneReason} onChange={(e) => setPhoneReason(e.target.value)} required />
          <span className="admin-field__hint">Au moins 15 caractères significatifs.</span>
        </label>
      </AdminActionDialog>
    </div>
  )
}
