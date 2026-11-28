import { useEffect, useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { formatNumber } from '../../lib/format.js'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import {
  AdminPanelState,
  AdminPagination,
  AdminTable,
} from '../components/index.js'
import { AdminLink } from '../components/AdminLink.jsx'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { useMerchantQueryParams } from '../hooks/useMerchantQueryParams.js'
import { useAdminRouter } from '../router/adminRouter.jsx'
import {
  formatMerchantDate,
  merchantDetailHref,
  merchantStatusLabel,
  merchantStatusTone,
  merchantsErrorMessage,
  normalizeMerchantList,
} from '../lib/adminMerchants.js'

function ListSkeleton() {
  return (
    <div className="admin-table-skeleton" aria-busy="true">
      <span className="sr-only">Chargement des commerçants…</span>
      {[1, 2, 3, 4, 5].map((row) => (
        <div key={row} className="admin-skeleton admin-skeleton--row" />
      ))}
    </div>
  )
}

export default function AdminMerchants() {
  const { api } = useAdminAuth()
  const { search: routerSearch } = useAdminRouter()
  const { params, setParams } = useMerchantQueryParams()

  const [search, setSearch] = useState(params.search)
  const [status, setStatus] = useState(params.status)
  const [dateFrom, setDateFrom] = useState(params.date_from)
  const [dateTo, setDateTo] = useState(params.date_to)

  useEffect(() => {
    setSearch(params.search)
    setStatus(params.status)
    setDateFrom(params.date_from)
    setDateTo(params.date_to)
  }, [params.search, params.status, params.date_from, params.date_to])

  const list = useAdminResource(
    (signal) => api.merchants(params, { signal }).then(normalizeMerchantList),
    {
      deps: [
        params.search,
        params.status,
        params.date_from,
        params.date_to,
        params.page,
        params.page_size,
      ],
    },
  )

  const dateError =
    dateFrom && dateTo && dateFrom > dateTo
      ? 'La date de début doit précéder la date de fin.'
      : ''

  function handleSubmit(event) {
    event.preventDefault()
    if (dateError) return
    setParams({ search: search.trim(), status, date_from: dateFrom, date_to: dateTo, page: 1 })
  }

  function handleReset() {
    setParams({ search: '', status: '', date_from: '', date_to: '', page: 1, page_size: 25 })
  }

  const columns = [
    {
      key: 'merchant',
      label: 'Commerçant',
      render: (merchant) => (
        <div className="admin-merchant-name">
          <strong>{merchant.display_name || '—'}</strong>
          <span>{merchant.email || '—'}</span>
        </div>
      ),
    },
    {
      key: 'status',
      label: 'Statut',
      render: (merchant) => (
        <span className={`admin-status-pill admin-status-pill--${merchantStatusTone(merchant.is_active ? 'active' : 'suspended')}`}>
          {merchantStatusLabel(merchant.is_active ? 'active' : 'suspended')}
        </span>
      ),
    },
    {
      key: 'business_count',
      label: 'Commerces',
      render: (merchant) => formatNumber(merchant.business_count),
    },
    {
      key: 'operations_count',
      label: 'Opérations',
      render: (merchant) => formatNumber(merchant.operations_count),
    },
    {
      key: 'phone',
      label: 'Téléphone',
      className: 'admin-table__col-phone',
      render: (merchant) =>
        merchant.phone_number ? (
          <span className="admin-merchant__phone" title="Numéro masqué par le serveur">
            {merchant.phone_number}
            <small>masqué</small>
          </span>
        ) : (
          '—'
        ),
    },
    {
      key: 'created_at',
      label: 'Inscription',
      render: (merchant) => formatMerchantDate(merchant.created_at),
    },
    {
      key: 'actions',
      label: 'Détail',
      className: 'admin-table__col-action',
      render: (merchant) => (
        <AdminLink
          to={`${merchantDetailHref(merchant.id)}${routerSearch || ''}`}
          className="admin-table__link"
          aria-label={`Voir la fiche de ${merchant.display_name || merchant.email || 'ce commerçant'}`}
        >
          Voir la fiche
          <Icon name="arrowRight" size={14} />
        </AdminLink>
      ),
    },
  ]

  const rows = list.data?.items || []

  return (
    <div className="admin-page admin-merchants">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Activité · Plateforme</p>
          <h1 className="admin-page__title">Commerçants</h1>
          <p className="admin-page__sub">
            Comptes marchands de la plateforme, recherche, statut et accès à la fiche détaillée.
          </p>
        </div>
        <button
          type="button"
          className="admin-btn admin-btn--ghost"
          onClick={list.reload}
          disabled={list.status === 'loading' || list.status === 'refreshing'}
          aria-busy={list.status === 'refreshing' || undefined}
        >
          <Icon name="reconcile" size={16} />
          Actualiser
        </button>
      </header>

      <form className="admin-filters" onSubmit={handleSubmit} aria-label="Filtrer les commerçants">
        <label className="admin-field admin-filters__search">
          <span className="admin-field__label">Recherche</span>
          <input
            className="admin-input"
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Nom, e-mail ou commerce"
            aria-label="Rechercher un commerçant"
          />
        </label>
        <label className="admin-field">
          <span className="admin-field__label">Statut</span>
          <select
            className="admin-input admin-select"
            value={status}
            onChange={(event) => setStatus(event.target.value)}
            aria-label="Filtrer par statut"
          >
            <option value="">Tous les statuts</option>
            <option value="active">Actif</option>
            <option value="suspended">Suspendu</option>
          </select>
        </label>
        <label className="admin-field">
          <span className="admin-field__label">Inscrit à partir du</span>
          <input
            className="admin-input"
            type="date"
            value={dateFrom}
            onChange={(event) => setDateFrom(event.target.value)}
            aria-label="Date de début"
            aria-invalid={dateError ? true : undefined}
            aria-describedby={dateError ? 'admin-merchants-date-error' : undefined}
          />
        </label>
        <label className="admin-field">
          <span className="admin-field__label">Jusqu’au</span>
          <input
            className="admin-input"
            type="date"
            value={dateTo}
            onChange={(event) => setDateTo(event.target.value)}
            aria-label="Date de fin"
            aria-invalid={dateError ? true : undefined}
            aria-describedby={dateError ? 'admin-merchants-date-error' : undefined}
          />
        </label>
        <div className="admin-filters__actions">
          <button type="submit" className="admin-btn admin-btn--primary" disabled={Boolean(dateError)}>
            <Icon name="search" size={15} />
            Filtrer
          </button>
          <button type="button" className="admin-btn admin-btn--ghost" onClick={handleReset}>
            Réinitialiser
          </button>
        </div>
        {dateError ? (
          <p className="admin-field__error" id="admin-merchants-date-error" role="alert">
            {dateError}
          </p>
        ) : null}
      </form>

      {list.status === 'loading' ? (
        <ListSkeleton />
      ) : list.status === 'error' ? (
        <AdminPanelState
          title="Liste des commerçants"
          message={merchantsErrorMessage(list.error)}
          tone="danger"
          actionLabel="Réessayer"
          onAction={list.reload}
        />
      ) : rows.length === 0 ? (
        <AdminPanelState
          title="Liste des commerçants"
          message="Aucun commerçant ne correspond aux critères sélectionnés."
        />
      ) : (
        <>
          <AdminTable
            columns={columns}
            rows={rows}
            rowKey={(merchant) => merchant.id}
            caption="Commerçants de la plateforme"
          />
          <AdminPagination
            pagination={list.data.pagination}
            onPageChange={(page) => setParams({ page })}
            onPageSizeChange={(pageSize) => setParams({ page_size: pageSize })}
            disabled={list.status === 'refreshing'}
          />
        </>
      )}
    </div>
  )
}
