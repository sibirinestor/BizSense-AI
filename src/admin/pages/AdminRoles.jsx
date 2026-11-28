import { Icon } from '../../components/Icon.jsx'
import { formatNumber } from '../../lib/format.js'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminPanelState, AdminTable } from '../components/index.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { formatAdminDateTime } from '../lib/adminDashboard.js'
import { permissionLabel, roleLabel } from '../lib/adminPermissions.js'
import {
  normalizeAdminAccounts,
  normalizePermissionOverrides,
  normalizeRoles,
  operationsErrorMessage,
} from '../lib/adminOperations.js'

export default function AdminRoles() {
  const { api } = useAdminAuth()
  const roles = useAdminResource((signal) => api.roles({ signal }).then(normalizeRoles))
  const accounts = useAdminResource((signal) => api.adminAccounts({ signal }).then(normalizeAdminAccounts))
  const overrides = useAdminResource(
    (signal) => api.permissionOverrides({ signal }).then(normalizePermissionOverrides),
  )

  const reloadAll = () => {
    roles.reload()
    accounts.reload()
    overrides.reload()
  }

  const accountColumns = [
    {
      key: 'display_name',
      label: 'Compte',
      render: (row) => (
        <span>
          <strong>{row.display_name || '—'}</strong>
          <small> · {row.email || '—'}</small>
        </span>
      ),
    },
    { key: 'role', label: 'Rôle', render: (row) => roleLabel(row.role) },
    {
      key: 'is_active',
      label: 'Statut',
      render: (row) => (
        <span className={`admin-status-pill admin-status-pill--${row.is_active ? 'ok' : 'warn'}`}>
          {row.is_active ? 'Actif' : 'Suspendu'}
        </span>
      ),
    },
    {
      key: 'admin_token_version',
      label: 'Version session',
      render: (row) => formatNumber(row.admin_token_version),
    },
  ]

  const overrideColumns = [
    { key: 'role', label: 'Rôle', render: (row) => roleLabel(row.role) },
    { key: 'permission', label: 'Permission', render: (row) => permissionLabel(row.permission) },
    {
      key: 'enabled',
      label: 'Dérogation',
      render: (row) => (
        <span className={`admin-status-pill admin-status-pill--${row.enabled ? 'ok' : 'muted'}`}>
          {row.enabled ? 'Activée' : 'Désactivée'}
        </span>
      ),
    },
    {
      key: 'updated_at',
      label: 'Mise à jour',
      render: (row) => formatAdminDateTime(row.updated_at),
    },
  ]

  return (
    <div className="admin-page admin-roles">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Sécurité · Plateforme</p>
          <h1 className="admin-page__title">Rôles et permissions</h1>
          <p className="admin-page__sub">
            Permissions effectives calculées par le serveur. Cette vue est en lecture seule.
          </p>
        </div>
        <button
          type="button"
          className="admin-btn admin-btn--ghost"
          onClick={reloadAll}
          disabled={roles.status === 'loading' || accounts.status === 'loading' || overrides.status === 'loading'}
        >
          <Icon name="reconcile" size={16} />
          Actualiser
        </button>
      </header>

      {roles.status === 'loading' ? (
        <div className="admin-skeleton admin-skeleton--panel" aria-busy="true" />
      ) : roles.status === 'error' ? (
        <AdminPanelState
          title="Rôles"
          message={operationsErrorMessage(roles.error, 'Les rôles n’ont pas pu être chargés.')}
          tone="danger"
          actionLabel="Réessayer"
          onAction={roles.reload}
        />
      ) : (
        <>
          <section className="admin-grid admin-grid--roles" aria-label="Permissions par rôle">
            {roles.data.roles.map((item) => (
              <article key={item.role} className="admin-card">
                <header className="admin-card__head">
                  <h2>{roleLabel(item.role)}</h2>
                  <span className="admin-meta">{formatNumber(item.permissions.length)}</span>
                </header>
                <ul className="admin-permission-list">
                  {item.permissions.map((permission) => (
                    <li key={permission}>
                      <span className="admin-status-pill admin-status-pill--muted">
                        {permissionLabel(permission)}
                      </span>
                      {roles.data.nonDelegable.includes(permission) ? (
                        <small>non délégable</small>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </article>
            ))}
          </section>
          {roles.data.note ? <p className="admin-hint">{roles.data.note}</p> : null}
        </>
      )}

      <header className="admin-page__head admin-page__head--section">
        <div>
          <h2 className="admin-subtitle">Comptes plateforme</h2>
          <p className="admin-page__sub">Comptes administrateurs et de support déclarés sur la plateforme.</p>
        </div>
      </header>

      {accounts.status === 'loading' ? (
        <div className="admin-table-skeleton" aria-busy="true"><span className="sr-only">Chargement des comptes…</span></div>
      ) : accounts.status === 'error' ? (
        <AdminPanelState
          title="Comptes plateforme"
          message={operationsErrorMessage(accounts.error, 'Les comptes n’ont pas pu être chargés.')}
          tone="danger"
          actionLabel="Réessayer"
          onAction={accounts.reload}
        />
      ) : accounts.data.items.length === 0 ? (
        <AdminPanelState title="Comptes plateforme" message="Aucun compte plateforme déclaré." />
      ) : (
        <AdminTable
          columns={accountColumns}
          rows={accounts.data.items}
          rowKey={(row) => row.id}
          caption="Comptes plateforme"
        />
      )}

      <header className="admin-page__head admin-page__head--section">
        <div>
          <h2 className="admin-subtitle">Dérogations de permissions</h2>
          <p className="admin-page__sub">Ajustements appliqués par le serveur aux permissions d’un rôle.</p>
        </div>
      </header>

      {overrides.status === 'loading' ? (
        <div className="admin-table-skeleton" aria-busy="true"><span className="sr-only">Chargement des dérogations…</span></div>
      ) : overrides.status === 'error' ? (
        <AdminPanelState
          title="Dérogations"
          message={operationsErrorMessage(overrides.error, 'Les dérogations n’ont pas pu être chargées.')}
          tone="danger"
          actionLabel="Réessayer"
          onAction={overrides.reload}
        />
      ) : overrides.data.items.length === 0 ? (
        <AdminPanelState title="Dérogations" message="Aucune dérogation de permission enregistrée." />
      ) : (
        <AdminTable
          columns={overrideColumns}
          rows={overrides.data.items}
          rowKey={(row) => `${row.role}:${row.permission}`}
          caption="Dérogations de permissions"
        />
      )}
    </div>
  )
}
