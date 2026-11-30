import { useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { formatDateShort, formatFCFA, formatNumber } from '../../lib/format.js'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminPanelState, AdminStatCard } from '../components/index.js'
import { AdminPeriodFilter } from '../components/AdminPeriodFilter.jsx'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { operationsErrorMessage } from '../lib/adminOperations.js'

const TYPE_LABELS = {
  cash_sale: 'Ventes espèces',
  mobile_money_sale: 'Ventes Mobile Money',
  credit_sale: 'Ventes à crédit',
  customer_repayment: 'Remboursements',
  expense: 'Dépenses',
  stock_purchase: 'Achats de stock',
  supplier_payment: 'Paiements fournisseur',
  personal_withdrawal: 'Retraits personnels',
  internal_transfer: 'Transferts internes',
  owner_contribution: 'Apports propriétaire',
}

export default function AdminFinancial() {
  const { api } = useAdminAuth()
  const [days, setDays] = useState(30)
  const resource = useAdminResource(
    (signal) => api.financialAnalytics({ days }, { signal }),
    { deps: [days] },
  )
  const data = resource.data

  return (
    <div className="admin-page admin-financial">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Pilotage · Finances</p>
          <h1 className="admin-page__title">Activité financière</h1>
          <p className="admin-page__sub">
            Agrégations SQL sur les opérations confirmées des commerçants. Aucun revenu BizSense AI n’est inclus.
          </p>
        </div>
        <button type="button" className="admin-btn admin-btn--ghost" onClick={resource.reload} disabled={resource.status === 'loading' || resource.status === 'refreshing'}>
          <Icon name="reconcile" size={16} />
          Actualiser
        </button>
      </header>

      <AdminPeriodFilter days={days} onChange={setDays} />

      {resource.status === 'loading' ? (
        <div className="admin-skeleton admin-skeleton--panel" aria-busy="true" />
      ) : resource.status === 'error' ? (
        <AdminPanelState title="Activité financière" message={operationsErrorMessage(resource.error, 'Les agrégats financiers n’ont pas pu être chargés.')} tone="danger" actionLabel="Réessayer" onAction={resource.reload} />
      ) : (
        <>
          <section className="admin-grid admin-grid--kpi" aria-label="Volumes">
            <AdminStatCard label="Ventes encaissées" value={formatNumber(data.counts.cash_sales + data.counts.mobile_money_sales)} icon="transactions" />
            <AdminStatCard label="Ventes à crédit" value={formatNumber(data.counts.credit_sales)} icon="users" />
            <AdminStatCard label="Remboursements" value={formatNumber(data.counts.repayments)} icon="reconcile" />
            <AdminStatCard label="Rapprochements" value={formatNumber(data.counts.reconciliations)} icon="check" />
            <AdminStatCard label="Corrections" value={formatNumber(data.counts.corrections)} icon="reports" />
            <AdminStatCard label="Annulations" value={formatNumber(data.counts.cancellations)} icon="close" />
            <AdminStatCard label="Transferts internes" value={formatNumber(data.counts.internal_transfers)} icon="arrowUpRight" />
            <AdminStatCard label="Apports propriétaire" value={formatNumber(data.counts.owner_contributions)} icon="store" />
          </section>

          <section className="admin-grid admin-grid--kpi" aria-label="Montants XOF">
            <AdminStatCard label="Encaissements ventes" value={formatFCFA(data.amounts.collected_sales)} icon="transactions" />
            <AdminStatCard label="Crédits accordés" value={formatFCFA(data.amounts.credit_sales)} icon="users" />
            <AdminStatCard label="Dépenses courantes" value={formatFCFA(data.amounts.expenses)} icon="arrowUpRight" />
            <AdminStatCard label="Achats de stock" value={formatFCFA(data.amounts.stock_purchases)} icon="store" />
            <AdminStatCard label="Retraits personnels" value={formatFCFA(data.amounts.personal_withdrawals)} icon="shield" />
            <AdminStatCard label="Apports" value={formatFCFA(data.amounts.owner_contributions)} icon="overview" />
          </section>

          <section className="admin-card" aria-label="Répartition par type">
            <header className="admin-card__head">
              <h2>Répartition des opérations</h2>
              <span className="admin-meta">Période : {data.period_start}</span>
            </header>
            <ul className="admin-breakdown">
              {Object.entries(data.by_type || {}).map(([type, values]) => (
                <li key={type} className="admin-breakdown__row">
                  <div className="admin-breakdown__head">
                    <span className="admin-breakdown__label">{TYPE_LABELS[type] || type}</span>
                    <span className="admin-breakdown__value">{formatNumber(values.count)} · {formatFCFA(values.amount)}</span>
                  </div>
                </li>
              ))}
              {Object.keys(data.by_type || {}).length === 0 ? (
                <li className="admin-empty">Aucune opération confirmée sur la période.</li>
              ) : null}
            </ul>
          </section>

          <p className="admin-hint">{data.note}</p>
        </>
      )}
    </div>
  )
}
