import { Icon } from '../../components/Icon.jsx'
import { formatFCFA, formatNumber } from '../../lib/format.js'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminLink } from '../components/AdminLink.jsx'
import { AdminPanelState, AdminStatCard } from '../components/index.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { adminPath } from '../router/adminRoutes.js'
import { formatAdminDateTime } from '../lib/adminDashboard.js'
import {
  normalizeTransaction,
  operationsErrorMessage,
  transactionStatusLabel,
  transactionStatusTone,
  transactionTypeLabel,
  channelLabel,
} from '../lib/adminOperations.js'

export default function AdminTransactionDetail({ transactionId }) {
  const { api } = useAdminAuth()
  const resource = useAdminResource(
    (signal) => api.transaction(transactionId, { signal }).then((payload) => normalizeTransaction(payload)),
    { deps: [transactionId] },
  )
  const tx = resource.data

  return (
    <div className="admin-page admin-transaction-detail">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Activité · Transaction</p>
          <h1 className="admin-page__title">Détail de la transaction</h1>
          <p className="admin-page__sub">Données exposées par l’API d’administration. Aucune modification financière n’est possible depuis cette page.</p>
        </div>
        <AdminLink to={adminPath('transactions')} className="admin-btn admin-btn--ghost">
          <Icon name="chevronLeft" size={15} />
          Retour aux transactions
        </AdminLink>
      </header>

      {resource.status === 'loading' ? (
        <div className="admin-skeleton admin-skeleton--panel" aria-busy="true" />
      ) : resource.status === 'error' ? (
        <AdminPanelState title="Transaction" message={operationsErrorMessage(resource.error, 'La transaction n’a pas pu être chargée.')} tone="danger" actionLabel="Réessayer" onAction={resource.reload} />
      ) : (
        <>
          <section className="admin-grid admin-grid--kpi" aria-label="Résumé">
            <AdminStatCard label="Montant" value={formatFCFA(tx.amount)} icon="transactions" />
            <AdminStatCard label="Type" value={transactionTypeLabel(tx.type)} icon="reports" />
            <AdminStatCard label="Statut" value={transactionStatusLabel(tx.status)} icon="shield" />
            <AdminStatCard label="Canal" value={channelLabel(tx.channel)} icon="whatsapp" />
          </section>

          <section className="admin-card" aria-label="Informations">
            <header className="admin-card__head">
              <h2>Informations enregistrées</h2>
              <span className={`admin-status-pill admin-status-pill--${transactionStatusTone(tx.status)}`}>
                {transactionStatusLabel(tx.status)}
              </span>
            </header>
            <dl className="admin-kv admin-kv--detail">
              <div><dt>Identifiant</dt><dd className="admin-kv__mono">{tx.id}</dd></div>
              <div><dt>Commerce</dt><dd>{tx.business_name || tx.business_id || '—'}</dd></div>
              <div><dt>Compte</dt><dd className="admin-kv__mono">{tx.account_id || '—'}</dd></div>
              <div><dt>Compte lié</dt><dd className="admin-kv__mono">{tx.counter_account_id || '—'}</dd></div>
              <div><dt>Date d’opération</dt><dd>{formatAdminDateTime(tx.occurred_at)}</dd></div>
              <div><dt>Devise</dt><dd>{tx.currency}</dd></div>
              <div><dt>Moyen de paiement</dt><dd>{tx.payment_method || '—'}</dd></div>
              <div><dt>Catégorie</dt><dd>{tx.category || '—'}</dd></div>
              <div><dt>Description</dt><dd>{tx.description || '—'}</dd></div>
              <div><dt>Référence</dt><dd className="admin-kv__mono">{tx.reference || '—'}</dd></div>
              <div><dt>Écriture d’annulation</dt><dd className="admin-kv__mono">{tx.reversalOfId || tx.reversal_of_id || '—'}</dd></div>
              <div><dt>Client lié</dt><dd className="admin-kv__mono">{tx.customerId || tx.customer_id || '—'}</dd></div>
              <div><dt>Créance liée</dt><dd className="admin-kv__mono">{tx.receivableId || tx.related_receivable_id || '—'}</dd></div>
              <div><dt>Vente liée</dt><dd className="admin-kv__mono">{tx.saleId || tx.sale_id || '—'}</dd></div>
              <div><dt>Clé d’idempotence</dt><dd className="admin-kv__mono">{tx.idempotencyKey || tx.idempotency_key || '—'}</dd></div>
            </dl>
          </section>

          <p className="admin-hint">
            Les champs sensibles sont masqués par le backend. L’historique des corrections et annulations est consultable via les événements d’audit liés à cette ressource.
          </p>
        </>
      )}
    </div>
  )
}
