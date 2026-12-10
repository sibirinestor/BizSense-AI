import { useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { formatNumber } from '../../lib/format.js'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminActionDialog } from '../components/AdminActionDialog.jsx'
import { AdminPanelState, AdminTable } from '../components/index.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { formatAdminDateTime } from '../lib/adminDashboard.js'
import { cleanMerchantReason } from '../lib/adminMerchants.js'
import { permissionLabel, roleLabel } from '../lib/adminPermissions.js'
import {
  normalizeAdminAccounts,
  normalizePermissionOverrides,
  normalizeRoles,
  operationsErrorMessage,
} from '../lib/adminOperations.js'

const EMPTY_FORM = {
  email: '',
  displayName: '',
  password: '',
  role: 'admin',
  isActive: true,
  overrideRole: 'admin',
  overridePermission: '',
  overrideEnabled: true,
  reason: '',
}

export default function AdminRoles() {
  const { api, admin, hasPermission } = useAdminAuth()
  const canManage = hasPermission('admin:role:manage')
  const roles = useAdminResource((signal) => api.roles({ signal }).then(normalizeRoles))
  const accounts = useAdminResource((signal) => api.adminAccounts({ signal }).then(normalizeAdminAccounts))
  const overrides = useAdminResource(
    (signal) => api.permissionOverrides({ signal }).then(normalizePermissionOverrides),
  )

  const [action, setAction] = useState(null)
  const [form, setForm] = useState(EMPTY_FORM)
  const [actionError, setActionError] = useState(null)
  const [actionBusy, setActionBusy] = useState(false)

  const reloadAll = () => {
    roles.reload()
    accounts.reload()
    overrides.reload()
  }

  function openAction(next) {
    setAction(next)
    setForm(EMPTY_FORM)
    setActionError(null)
  }

  function closeAction() {
    setAction(null)
    setActionError(null)
  }

  function setField(key, value) {
    setForm((current) => ({ ...current, [key]: value }))
    setActionError(null)
  }

  function reasonError() {
    try {
      cleanMerchantReason(form.reason)
      return null
    } catch (error) {
      return error.message
    }
  }

  async function submitAction() {
    setActionBusy(true)
    setActionError(null)
    try {
      if (action.kind === 'create') {
        await api.createAdminAccount({
          email: form.email.trim(),
          display_name: form.displayName.trim(),
          password: form.password,
          role: form.role,
          reason: form.reason?.trim() || null,
        })
      } else if (action.kind === 'update') {
        await api.updateAdminAccount(action.account.id, {
          role: form.role,
          is_active: form.isActive,
          reason: form.reason?.trim() || null,
        })
      } else if (action.kind === 'revoke') {
        await api.revokeAdminSessions(action.account.id)
      } else if (action.kind === 'override') {
        await api.setPermissionOverride({
          role: form.overrideRole,
          permission: form.overridePermission,
          enabled: form.overrideEnabled,
          reason: form.reason?.trim() || null,
        })
      }
      closeAction()
      reloadAll()
    } catch (error) {
      setActionError(error?.message || 'L’action n’a pas pu être effectuée.')
    } finally {
      setActionBusy(false)
    }
  }

  function canConfirm() {
    if (!action || actionBusy) return false
    if (action.kind === 'create') {
      return Boolean(form.email.trim() && form.displayName.trim() && form.password.length >= 12)
    }
    if (action.kind === 'update') {
      return Boolean(form.role) && !reasonError()
    }
    if (action.kind === 'revoke') return !reasonError()
    if (action.kind === 'override') return Boolean(form.overridePermission)
    return false
  }

  const actionDescription = action?.kind === 'create'
    ? 'Le nouveau compte pourra se connecter immédiatement. Son rôle est vérifié par le serveur.'
    : action?.kind === 'update'
      ? 'La modification est journalisée et révoque les sessions existantes du compte.'
      : action?.kind === 'revoke'
        ? 'Toutes les sessions administrateur actives de ce compte seront révoquées.'
        : 'La dérogation est appliquée par le serveur et journalisée. Les permissions non délégables restent protégées.'

  const accountColumns = [
    {
      key: 'display_name',
      label: 'Compte',
      render: (row) => (
        <span>
          <strong>{row.display_name || '·'}</strong>
          <small> · {row.email || '·'}</small>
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
    {
      key: 'actions',
      label: 'Actions',
      render: (row) => canManage ? (
        <div className="admin-row-actions">
          <button type="button" className="admin-btn admin-btn--ghost admin-btn--sm" onClick={() => openAction({ kind: 'update', account: row })}>
            Modifier
          </button>
          {row.id !== admin?.id ? (
            <button type="button" className="admin-btn admin-btn--ghost admin-btn--sm" onClick={() => openAction({ kind: 'revoke', account: row })}>
              Révoquer
            </button>
          ) : null}
        </div>
      ) : '·',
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
            Permissions effectives calculées par le serveur. Les modifications sont journalisées.
          </p>
        </div>
        <div className="admin-page__actions">
          {canManage ? (
            <button type="button" className="admin-btn admin-btn--primary" onClick={() => openAction({ kind: 'create' })}>
              <Icon name="plus" size={15} />
              Nouveau compte
            </button>
          ) : null}
          <button
          type="button"
          className="admin-btn admin-btn--ghost"
          onClick={reloadAll}
          disabled={roles.status === 'loading' || accounts.status === 'loading' || overrides.status === 'loading'}
        >
          <Icon name="reconcile" size={16} />
          Actualiser
        </button>
        </div>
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
        {canManage ? (
          <button type="button" className="admin-btn admin-btn--ghost" onClick={() => openAction({ kind: 'override' })}>
            <Icon name="plus" size={15} />
            Définir une dérogation
          </button>
        ) : null}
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

      <AdminActionDialog
        open={Boolean(action)}
        title={
          action?.kind === 'create' ? 'Créer un compte administrateur'
            : action?.kind === 'update' ? 'Modifier un compte administrateur'
              : action?.kind === 'revoke' ? 'Révoquer les sessions'
                : 'Définir une dérogation'
        }
        description={actionDescription}
        confirmLabel={
          action?.kind === 'create' ? 'Créer le compte'
            : action?.kind === 'update' ? 'Enregistrer'
              : action?.kind === 'revoke' ? 'Révoquer les sessions'
                : 'Appliquer la dérogation'
        }
        canConfirm={canConfirm()}
        pending={actionBusy}
        error={actionError}
        onCancel={closeAction}
        onConfirm={submitAction}
      >
        {action?.kind === 'create' ? (
          <>
            <label className="admin-field">
              <span className="admin-field__label">Adresse e-mail</span>
              <input className="admin-input" type="email" value={form.email} onChange={(e) => setField('email', e.target.value)} required />
            </label>
            <label className="admin-field">
              <span className="admin-field__label">Nom affiché</span>
              <input className="admin-input" value={form.displayName} onChange={(e) => setField('displayName', e.target.value)} required />
            </label>
            <label className="admin-field">
              <span className="admin-field__label">Rôle</span>
              <select className="admin-input admin-select" value={form.role} onChange={(e) => setField('role', e.target.value)}>
                <option value="admin">Administrateur</option>
                <option value="support">Support</option>
              </select>
            </label>
            <label className="admin-field">
              <span className="admin-field__label">Mot de passe (12 caractères minimum)</span>
              <input className="admin-input" type="password" value={form.password} onChange={(e) => setField('password', e.target.value)} required />
            </label>
            <label className="admin-field">
              <span className="admin-field__label">Motif (optionnel)</span>
              <textarea className="admin-input admin-textarea" rows={2} maxLength={500} value={form.reason} onChange={(e) => setField('reason', e.target.value)} />
              <span className="admin-field__hint">Journalisé avec l'action ; vide accepté.</span>
            </label>
          </>
        ) : null}

        {action?.kind === 'update' ? (
          <>
            <p className="admin-modal__description">Compte : {action.account?.email || action.account?.display_name}</p>
            <label className="admin-field">
              <span className="admin-field__label">Rôle</span>
              <select className="admin-input admin-select" value={form.role} onChange={(e) => setField('role', e.target.value)}>
                <option value="admin">Administrateur</option>
                <option value="support">Support</option>
              </select>
            </label>
            <label className="admin-checkbox">
              <input type="checkbox" checked={form.isActive} onChange={(e) => setField('isActive', e.target.checked)} />
              Compte actif
            </label>
            <label className="admin-field">
              <span className="admin-field__label">Motif administratif</span>
              <textarea className="admin-input admin-textarea" rows={3} value={form.reason} onChange={(e) => setField('reason', e.target.value)} required />
              <span className="admin-field__hint">Au moins 15 caractères significatifs.</span>
            </label>
            {reasonError() ? <p className="admin-field__error" role="alert">{reasonError()}</p> : null}
          </>
        ) : null}

        {action?.kind === 'revoke' ? (
          <>
            <p className="admin-modal__description">Compte : {action.account?.email || action.account?.display_name}</p>
            <label className="admin-field">
              <span className="admin-field__label">Motif administratif</span>
              <textarea className="admin-input admin-textarea" rows={3} value={form.reason} onChange={(e) => setField('reason', e.target.value)} required />
              <span className="admin-field__hint">Au moins 15 caractères significatifs.</span>
            </label>
            {reasonError() ? <p className="admin-field__error" role="alert">{reasonError()}</p> : null}
          </>
        ) : null}

        {action?.kind === 'override' ? (
          <>
            <label className="admin-field">
              <span className="admin-field__label">Rôle</span>
              <select className="admin-input admin-select" value={form.overrideRole} onChange={(e) => setField('overrideRole', e.target.value)}>
                <option value="admin">Administrateur</option>
                <option value="support">Support</option>
              </select>
            </label>
            <label className="admin-field">
              <span className="admin-field__label">Permission délégable</span>
              <select className="admin-input admin-select" value={form.overridePermission} onChange={(e) => setField('overridePermission', e.target.value)} required>
                <option value="">Choisir une permission</option>
                {(roles.data?.delegable || []).map((permission) => (
                  <option key={permission} value={permission}>{permissionLabel(permission)}</option>
                ))}
              </select>
            </label>
            <label className="admin-checkbox">
              <input type="checkbox" checked={form.overrideEnabled} onChange={(e) => setField('overrideEnabled', e.target.checked)} />
              Permission activée
            </label>
            <label className="admin-field">
              <span className="admin-field__label">Motif (optionnel)</span>
              <textarea className="admin-input admin-textarea" rows={2} maxLength={500} value={form.reason} onChange={(e) => setField('reason', e.target.value)} />
              <span className="admin-field__hint">Journalisé avec la dérogation ; vide accepté, borné à 500 caractères côté serveur.</span>
            </label>
          </>
        ) : null}
      </AdminActionDialog>
    </div>
  )
}
