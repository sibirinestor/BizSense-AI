import { useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { formatNumber } from '../../lib/format.js'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminPanelState, AdminPagination, AdminTable } from '../components/index.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { formatAdminDateTime } from '../lib/adminDashboard.js'
import { AdminLink } from '../components/AdminLink.jsx'
import { adminPath } from '../router/adminRoutes.js'
import {
  channelLabel,
  formatTransactionAmount,
  normalizeTransactionList,
  operationsErrorMessage,
  transactionStatusLabel,
  transactionStatusTone,
  transactionTypeLabel,
} from '../lib/adminOperations.js'

const TYPES = [
  'cash_sale',
  'mobile_money_sale',
  'credit_sale',
  'expense',
  'stock_purchase',
  'supplier_payment',
  'customer_repayment',
  'personal_withdrawal',
  'internal_transfer',
  'owner_contribution',
  'cash_balance_declaration',
  'mobile_money_balance_declaration',
]

const STATUSES = ['confirmed', 'pending_confirmation', 'cancelled', 'corrected']

export default function AdminTransactions() {
  const { api } = useAdminAuth()
  const [filters, setFilters] = useState({
    type: '',
    status: '',
    channel: '',
    business_id: '',
    date_from: '',
    date_to: '',
    page: 1,
    page_size: 25,
  })

  const businesses = useAdminResource(
    (signal) => api.businesses({ page: 1, page_size: 100 }, { signal }),
  )

  const resource = useAdminResource(
    (signal) => api.transactions(filters, { signal }).then(normalizeTransactionList),
    { deps: Object.values(filters) },
  )

  const dateError =
    filters.date_from && filters.date_to && filters.date_from > filters.date_to
      ? 'La date de début doit précéder la date de fin.'
      : ''

  function patch(next) {
    setFilters((current) => ({ ...current, ...next, page: next.page ?? 1 }))
  }

  const columns = [
    {
      key: 'occurred_at',
      label: 'Date',
      render: (row) => formatAdminDateTime(row.occurred_at),
    },
    {
      key: 'type',
      label: 'Type',
      render: (row) => transactionTypeLabel(row.type),
    },
    {
      key: 'amount',
      label: 'Montant',
      render: (row) => formatTransactionAmount(row),
    },
    {
      key: 'business',
      label: 'Commerce',
      render: (row) => row.business_name || '—',
    },
    {
      key: 'channel',
      label: 'Canal',
      render: (row) => channelLabel(row.channel),
    },
    {
      key: 'status',
      label: 'Statut',
      render: (row) => (
        <span className={`admin-status-pill admin-status-pill--${transactionStatusTone(row.status)}`}>
          {transactionStatusLabel(row.status)}
        </span>
      ),
    },
    {
      key: 'description',
      label: 'Description',
      render: (row) => row.description || '—',
    },
    {
      key: 'detail',
      label: 'Détail',
      className: 'admin-table__col-action',
      render: (row) => (
        <AdminLink
          to={`${adminPath('transactions')}/${encodeURIComponent(row.id)}`}
          className="admin-table__link"
          aria-label={`Voir la transaction ${row.id}`}
        >
          Voir le détail
          <Icon name="arrowRight" size={14} />
        </AdminLink>
      ),
    },
  ]

  const rows = resource.data?.items || []

  return (
    <div className="admin-page admin-transactions">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Activité · Plateforme</p>
          <h1 className="admin-page__title">Transactions</h1>
          <p className="admin-page__sub">
            Opérations suivies par l’API d’administration, avec montants et descriptions filtrés par le serveur.
          </p>
        </div>
        <button
          type="button"
          className="admin-btn admin-btn--ghost"
          onClick={resource.reload}
          disabled={resource.status === 'loading' || resource.status === 'refreshing'}
          aria-busy={resource.status === 'refreshing' || undefined}
        >
          <Icon name="reconcile" size={16} />
          Actualiser
        </button>
      </header>

      <form
        className="admin-filters"
        onSubmit={(event) => {
          event.preventDefault()
          if (!dateError) patch({ page: 1 })
        }}
        aria-label="Filtrer les transactions"
      >
        <label className="admin-field">
          <span className="admin-field__label">Type</span>
          <select
            className="admin-input admin-select"
            value={filters.type}
            onChange={(event) => patch({ type: event.target.value })}
          >
            <option value="">Tous les types</option>
            {TYPES.map((type) => (
              <option key={type} value={type}>{transactionTypeLabel(type)}</option>
            ))}
          </select>
        </label>
        <label className="admin-field">
          <span className="admin-field__label">Statut</span>
          <select
            className="admin-input admin-select"
            value={filters.status}
            onChange={(event) => patch({ status: event.target.value })}
          >
            <option value="">Tous les statuts</option>
            {STATUSES.map((status) => (
              <option key={status} value={status}>{transactionStatusLabel(status)}</option>
            ))}
          </select>
        </label>
        <label className="admin-field">
          <span className="admin-field__label">Canal</span>
          <select
            className="admin-input admin-select"
            value={filters.channel}
            onChange={(event) => patch({ channel: event.target.value })}
          >
            <option value="">Tous les canaux</option>
            <option value="whatsapp">WhatsApp</option>
            <option value="web">Web</option>
          </select>
        </label>
        <label className="admin-field admin-filters__search">
          <span className="admin-field__label">Commerce</span>
          <select
            className="admin-input admin-select"
            value={filters.business_id}
            onChange={(event) => patch({ business_id: event.target.value })}
            disabled={businesses.status !== 'ready'}
          >
            <option value="">Tous les commerces</option>
            {(businesses.data?.items || []).map((business) => (
              <option key={business.id} value={business.id}>
                {business.name} · {business.owner_email || business.owner_name || business.id.slice(0, 8)}
              </option>
            ))}
          </select>
        </label>
        <label className="admin-field">
          <span className="admin-field__label">Du</span>
          <input
            className="admin-input"
            type="date"
            value={filters.date_from}
            onChange={(event) => patch({ date_from: event.target.value })}
            aria-invalid={dateError ? true : undefined}
          />
        </label>
        <label className="admin-field">
          <span className="admin-field__label">Au</span>
          <input
            className="admin-input"
            type="date"
            value={filters.date_to}
            onChange={(event) => patch({ date_to: event.target.value })}
            aria-invalid={dateError ? true : undefined}
          />
        </label>
        <div className="admin-filters__actions">
          <button type="submit" className="admin-btn admin-btn--primary" disabled={Boolean(dateError)}>
            <Icon name="search" size={15} />
            Filtrer
          </button>
          <button
            type="button"
            className="admin-btn admin-btn--ghost"
            onClick={() => setFilters({ type: '', status: '', channel: '', business_id: '', date_from: '', date_to: '', page: 1, page_size: 25 })}
          >
            Réinitialiser
          </button>
        </div>
        {dateError ? <p className="admin-field__error" role="alert">{dateError}</p> : null}
      </form>

      {resource.status === 'loading' ? (
        <div className="admin-table-skeleton" aria-busy="true">
          <span className="sr-only">Chargement des transactions…</span>
          {[1, 2, 3, 4, 5].map((row) => (
            <div key={row} className="admin-skeleton admin-skeleton--row" />
          ))}
        </div>
      ) : resource.status === 'error' ? (
        <AdminPanelState
          title="Liste des transactions"
          message={operationsErrorMessage(resource.error, 'Les transactions n’ont pas pu être chargées.')}
          tone="danger"
          actionLabel="Réessayer"
          onAction={resource.reload}
        />
      ) : rows.length === 0 ? (
        <AdminPanelState
          title="Liste des transactions"
          message="Aucune transaction ne correspond aux critères sélectionnés."
        />
      ) : (
        <>
          <AdminTable
            columns={columns}
            rows={rows}
            rowKey={(row) => row.id}
            caption="Transactions de la plateforme"
          />
          <AdminPagination
            label="transactions"
            pagination={resource.data.pagination}
            onPageChange={(page) => patch({ page })}
            onPageSizeChange={(page_size) => patch({ page_size })}
            disabled={resource.status === 'refreshing'}
          />
          <p className="admin-hint">
            {formatNumber(resource.data.pagination.total)} transaction(s) disponible(s) dans la période filtrée.
          </p>
        </>
      )}
    </div>
  )
}
