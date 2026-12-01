import { useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminPanelState, AdminPagination, AdminTable } from '../components/index.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import {
  adminEventStatusLabel,
  adminStatusTone,
  formatAdminDateTime,
} from '../lib/adminDashboard.js'
import { normalizeAuditPage } from '../lib/adminMerchants.js'
import { operationsErrorMessage } from '../lib/adminOperations.js'

const ROLES = ['super_admin', 'admin', 'support', 'merchant_owner', 'system']
const STATUSES = ['success', 'failure', 'failed', 'denied', 'blocked', 'error', 'warning', 'processing']

function exportAuditPage(items) {
  const header = ['date', 'action', 'acteur', 'ressource', 'identifiant', 'statut']
  const lines = [header, ...items.map((row) => [
    row.created_at || '',
    row.action || '',
    row.actor_role || '',
    row.resource_type || '',
    row.resource_id || '',
    row.status || '',
  ])].map((line) => line.map((value) => `"${String(value).replaceAll('"', '""')}"`).join(','))
  const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = 'bizsense-audit.csv'
  link.click()
  URL.revokeObjectURL(url)
}

export default function AdminAuditLogs() {
  const { api } = useAdminAuth()
  const [filters, setFilters] = useState({
    action: '',
    actorRole: '',
    resourceType: '',
    status: '',
    dateFrom: '',
    dateTo: '',
    page: 1,
    pageSize: 25,
  })

  const dateError =
    filters.dateFrom && filters.dateTo && filters.dateFrom > filters.dateTo
      ? 'La date de début doit précéder la date de fin.'
      : ''

  const resource = useAdminResource(
    (signal) => api.auditLogs({ ...filters }, { signal }).then(normalizeAuditPage),
    { deps: Object.values(filters) },
  )

  function patch(next) {
    setFilters((current) => ({ ...current, ...next, page: next.page ?? 1 }))
  }

  const columns = [
    {
      key: 'created_at',
      label: 'Date',
      render: (row) => formatAdminDateTime(row.created_at),
    },
    { key: 'action', label: 'Action' },
    { key: 'actor_role', label: 'Acteur', render: (row) => row.actor_role || '—' },
    {
      key: 'resource',
      label: 'Ressource',
      render: (row) => (
        <span>
          {row.resource_type || '—'}
          {row.resource_id ? <small> · {row.resource_id}</small> : null}
        </span>
      ),
    },
    {
      key: 'status',
      label: 'Statut',
      render: (row) => (
        <span className={`admin-status-pill admin-status-pill--${adminStatusTone(row.status)}`}>
          {adminEventStatusLabel(row.status)}
        </span>
      ),
    },
  ]

  const rows = resource.data?.items || []

  return (
    <div className="admin-page admin-audit-logs">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Sécurité · Plateforme</p>
          <h1 className="admin-page__title">Journaux d’audit</h1>
          <p className="admin-page__sub">
            Événements journalisés par le serveur, avec filtres et pagination. Les données sensibles sont masquées par l’API.
          </p>
        </div>
        <div className="admin-page__actions">
          <button
            type="button"
            className="admin-btn admin-btn--ghost"
            onClick={() => exportAuditPage(resource.data?.items || [])}
            disabled={!resource.data?.items?.length}
          >
            <Icon name="download" size={16} />
            Exporter CSV
          </button>
          <button
            type="button"
            className="admin-btn admin-btn--ghost"
            onClick={resource.reload}
            disabled={resource.status === 'loading' || resource.status === 'refreshing'}
          >
            <Icon name="reconcile" size={16} />
            Actualiser
          </button>
        </div>
      </header>

      <form
        className="admin-filters"
        onSubmit={(event) => {
          event.preventDefault()
          if (!dateError) patch({ page: 1 })
        }}
        aria-label="Filtrer les journaux d’audit"
      >
        <label className="admin-field admin-filters__search">
          <span className="admin-field__label">Action</span>
          <input
            className="admin-input"
            type="search"
            value={filters.action}
            onChange={(event) => patch({ action: event.target.value })}
            placeholder="Ex. : admin.login"
          />
        </label>
        <label className="admin-field">
          <span className="admin-field__label">Rôle</span>
          <select
            className="admin-input admin-select"
            value={filters.actorRole}
            onChange={(event) => patch({ actorRole: event.target.value })}
          >
            <option value="">Tous les rôles</option>
            {ROLES.map((role) => <option key={role} value={role}>{role}</option>)}
          </select>
        </label>
        <label className="admin-field">
          <span className="admin-field__label">Ressource</span>
          <input
            className="admin-input"
            value={filters.resourceType}
            onChange={(event) => patch({ resourceType: event.target.value })}
            placeholder="Ex. : user"
          />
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
              <option key={status} value={status}>{adminEventStatusLabel(status)}</option>
            ))}
          </select>
        </label>
        <label className="admin-field">
          <span className="admin-field__label">Du</span>
          <input
            className="admin-input"
            type="date"
            value={filters.dateFrom}
            onChange={(event) => patch({ dateFrom: event.target.value })}
            aria-invalid={dateError ? true : undefined}
          />
        </label>
        <label className="admin-field">
          <span className="admin-field__label">Au</span>
          <input
            className="admin-input"
            type="date"
            value={filters.dateTo}
            onChange={(event) => patch({ dateTo: event.target.value })}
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
            onClick={() => setFilters({ action: '', actorRole: '', resourceType: '', status: '', dateFrom: '', dateTo: '', page: 1, pageSize: 25 })}
          >
            Réinitialiser
          </button>
        </div>
        {dateError ? <p className="admin-field__error" role="alert">{dateError}</p> : null}
      </form>

      {resource.status === 'loading' ? (
        <div className="admin-table-skeleton" aria-busy="true">
          <span className="sr-only">Chargement des journaux…</span>
          {[1, 2, 3, 4, 5].map((row) => (
            <div key={row} className="admin-skeleton admin-skeleton--row" />
          ))}
        </div>
      ) : resource.status === 'error' ? (
        <AdminPanelState
          title="Journaux d’audit"
          message={operationsErrorMessage(resource.error, 'Les journaux n’ont pas pu être chargés.')}
          tone="danger"
          actionLabel="Réessayer"
          onAction={resource.reload}
        />
      ) : rows.length === 0 ? (
        <AdminPanelState
          title="Journaux d’audit"
          message="Aucun événement ne correspond aux critères sélectionnés."
        />
      ) : (
        <>
          <AdminTable
            columns={columns}
            rows={rows}
            rowKey={(row) => row.id}
            caption="Journaux d’audit de la plateforme"
          />
          <AdminPagination
            label="journaux"
            pagination={resource.data.pagination}
            onPageChange={(page) => patch({ page })}
            onPageSizeChange={(pageSize) => patch({ pageSize })}
            disabled={resource.status === 'refreshing'}
          />
        </>
      )}
    </div>
  )
}
