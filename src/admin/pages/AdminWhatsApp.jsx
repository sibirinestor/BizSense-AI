import { useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminPanelState, AdminPagination, AdminTable, AdminWhatsAppStatus } from '../components/index.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { formatAdminDateTime } from '../lib/adminDashboard.js'
import {
  normalizeConversationList,
  normalizeWhatsappStatus,
  operationsErrorMessage,
} from '../lib/adminOperations.js'

export default function AdminWhatsApp() {
  const { api } = useAdminAuth()
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(25)

  const status = useAdminResource((signal) => api.whatsappStatus({ signal }).then(normalizeWhatsappStatus))
  const conversations = useAdminResource(
    (signal) => api.whatsappConversations({ page, page_size: pageSize }, { signal }).then(normalizeConversationList),
    { deps: [page, pageSize] },
  )

  const columns = [
    {
      key: 'participant',
      label: 'Participant',
      render: (row) => row.participant || '—',
    },
    { key: 'business_id', label: 'Commerce', render: (row) => row.business_id || '—' },
    {
      key: 'state',
      label: 'État',
      render: (row) => <span className="admin-meta">{row.state}</span>,
    },
    {
      key: 'last_message_at',
      label: 'Dernier message',
      render: (row) => formatAdminDateTime(row.last_message_at),
    },
    {
      key: 'created_at',
      label: 'Créée le',
      render: (row) => formatAdminDateTime(row.created_at),
    },
  ]

  const rows = conversations.data?.items || []

  return (
    <div className="admin-page admin-whatsapp">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Services · Plateforme</p>
          <h1 className="admin-page__title">Supervision WhatsApp</h1>
          <p className="admin-page__sub">
            État du canal et conversations enregistrées. Les identifiants et numéros sont masqués par l’API.
          </p>
        </div>
        <button
          type="button"
          className="admin-btn admin-btn--ghost"
          onClick={() => {
            status.reload()
            conversations.reload()
          }}
          disabled={status.status === 'loading' || conversations.status === 'loading'}
        >
          <Icon name="reconcile" size={16} />
          Actualiser
        </button>
      </header>

      {status.status === 'loading' ? (
        <div className="admin-skeleton admin-skeleton--panel" aria-busy="true" />
      ) : status.status === 'error' ? (
        <AdminPanelState
          title="Supervision WhatsApp"
          message={operationsErrorMessage(status.error, 'Le statut WhatsApp n’a pas pu être chargé.')}
          tone="danger"
          actionLabel="Réessayer"
          onAction={status.reload}
        />
      ) : (
        <AdminWhatsAppStatus data={status.data} refreshAction={status.reload} />
      )}

      <header className="admin-page__head admin-page__head--section">
        <div>
          <h2 className="admin-subtitle">Conversations suivies</h2>
          <p className="admin-page__sub">Liste fournie par l’endpoint d’administration, sans lecture des messages.</p>
        </div>
      </header>

      {conversations.status === 'loading' ? (
        <div className="admin-table-skeleton" aria-busy="true">
          <span className="sr-only">Chargement des conversations…</span>
          {[1, 2, 3, 4, 5].map((row) => (
            <div key={row} className="admin-skeleton admin-skeleton--row" />
          ))}
        </div>
      ) : conversations.status === 'error' ? (
        <AdminPanelState
          title="Conversations"
          message={operationsErrorMessage(conversations.error, 'Les conversations n’ont pas pu être chargées.')}
          tone="danger"
          actionLabel="Réessayer"
          onAction={conversations.reload}
        />
      ) : rows.length === 0 ? (
        <AdminPanelState title="Conversations" message="Aucune conversation enregistrée pour le moment." />
      ) : (
        <>
          <AdminTable
            columns={columns}
            rows={rows}
            rowKey={(row) => row.id}
            caption="Conversations WhatsApp suivies"
          />
          <AdminPagination
            label="conversations"
            pagination={conversations.data.pagination}
            onPageChange={setPage}
            onPageSizeChange={(size) => {
              setPageSize(size)
              setPage(1)
            }}
            disabled={conversations.status === 'refreshing'}
          />
        </>
      )}
    </div>
  )
}
