import { useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminActionDialog } from '../components/AdminActionDialog.jsx'
import { AdminPanelState, AdminPagination, AdminTable, AdminWhatsAppStatus } from '../components/index.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { formatAdminDateTime } from '../lib/adminDashboard.js'
import { cleanMerchantReason } from '../lib/adminMerchants.js'
import {
  normalizeConversationList,
  normalizeWhatsappStatus,
  operationsErrorMessage,
} from '../lib/adminOperations.js'

export default function AdminWhatsApp() {
  const { api, hasPermission } = useAdminAuth()
  const canReadMessages = hasPermission('admin:conversation:read')
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(25)
  const [conversationTarget, setConversationTarget] = useState(null)
  const [reason, setReason] = useState('')
  const [conversation, setConversation] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  function reasonError() {
    try {
      cleanMerchantReason(reason)
      return null
    } catch (err) {
      return err.message
    }
  }

  async function openConversation() {
    setBusy(true)
    setError(null)
    try {
      const result = await api.whatsappConversation(conversationTarget.id, reason.trim())
      setConversation(result)
      setConversationTarget(null)
      setReason('')
    } catch (err) {
      setError(err?.message || 'Impossible de consulter cette conversation.')
    } finally {
      setBusy(false)
    }
  }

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
    {
      key: 'actions',
      label: 'Messages',
      render: (row) => canReadMessages ? (
        <button
          type="button"
          className="admin-btn admin-btn--ghost admin-btn--sm"
          onClick={() => {
            setConversation(null)
            setError(null)
            setReason('')
            setConversationTarget(row)
          }}
        >
          Consulter
        </button>
      ) : '—',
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
          <p className="admin-page__sub">
            Liste fournie par l’endpoint d’administration. La lecture des contenus exige une permission dédiée et un motif audité.
          </p>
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

      {conversation ? (
        <section className="admin-card" aria-label="Historique de la conversation">
          <header className="admin-card__head">
            <h2>Messages de la conversation</h2>
            <span className="admin-meta">{conversation.messages?.length || 0} message(s)</span>
          </header>
          <p className="admin-hint">{conversation.audit_note}</p>
          <ul className="admin-conversation-list">
            {(conversation.messages || []).map((message) => (
              <li key={message.id} className={`admin-conversation-line admin-conversation-line--${message.direction}`}>
                <div>
                  <strong>{message.direction === 'outbound' ? 'Assistant' : 'Commerçant'}</strong>
                  <span>{formatAdminDateTime(message.created_at)}</span>
                </div>
                <p>{message.body_text || '(contenu masqué)'}</p>
                <span className="admin-meta">{message.type} · {message.status}</span>
              </li>
            ))}
            {(conversation.messages || []).length === 0 ? (
              <li className="admin-empty">Aucun message enregistré dans cette conversation.</li>
            ) : null}
          </ul>
        </section>
      ) : null}

      <AdminActionDialog
        open={Boolean(conversationTarget)}
        title="Consulter les messages"
        description="Contenu potentiellement personnel. Cette consultation est réservée aux administrateurs autorisés et sera journalisée."
        confirmLabel="Consulter les messages"
        canConfirm={!reasonError()}
        pending={busy}
        error={error || reasonError()}
        onCancel={() => setConversationTarget(null)}
        onConfirm={openConversation}
      >
        <p className="admin-modal__description">Conversation : {conversationTarget?.id || '—'}</p>
        <label className="admin-field">
          <span className="admin-field__label">Motif administratif</span>
          <textarea className="admin-input admin-textarea" rows={3} value={reason} onChange={(event) => setReason(event.target.value)} required />
          <span className="admin-field__hint">Au moins 15 caractères significatifs.</span>
        </label>
      </AdminActionDialog>
    </div>
  )
}
