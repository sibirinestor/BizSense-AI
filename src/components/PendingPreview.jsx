import { formatFCFA } from '../lib/format.js'

const OPERATION_LABELS = {
  cash_sale: 'Vente en espèces',
  mobile_money_sale: 'Vente mobile money',
  credit_sale: 'Vente à crédit',
  expense: 'Dépense',
  stock_purchase: 'Achat de stock',
  supplier_payment: 'Paiement fournisseur',
  customer_repayment: 'Remboursement client',
  personal_withdrawal: 'Retrait personnel',
  internal_transfer: 'Transfert interne',
  owner_contribution: 'Apport propriétaire',
  cash_balance_declaration: 'Déclaration caisse',
  mobile_money_balance_declaration: 'Déclaration mobile money',
}

function paymentLabel(method) {
  if (method === 'cash') return 'Espèces'
  if (method === 'mobile_money') return 'Mobile Money'
  return null
}

function accountLabel(account) {
  if (account === 'cash') return 'Caisse'
  if (account === 'mobile_money') return 'Mobile Money'
  return account || null
}

function humanizeCategory(category) {
  if (!category) return null
  const cleaned = String(category).replaceAll('_', ' ')
  return cleaned.charAt(0).toUpperCase() + cleaned.slice(1)
}

function lineTotalOf(line) {
  if (line.price_ambiguous || line.unit_price == null) return null
  return Number(line.quantity || 1) * Number(line.unit_price)
}

/**
 * Aperçu de confirmation en sections nettes : produits d'une vente (nom exact,
 * quantité × prix unitaire, total, statut catalogue/stock) avec résumé
 * (total, encaissé, reste, client, paiement), ou opérations financières
 * génériques. Retourne null quand rien n'est structuré affichable.
 */
export default function PendingPreview({ pending }) {
  const payload = pending?.payload || {}
  const lines = Array.isArray(payload.lines) ? payload.lines : []
  const operations = Array.isArray(payload.operations) ? payload.operations : []
  if (!lines.length && !operations.length) return null

  const linesTotal = lines.reduce((sum, line) => {
    const total = lineTotalOf(line)
    return total == null ? sum : sum + total
  }, 0)
  const linesComplete = lines.length > 0 && lines.every((line) => lineTotalOf(line) != null)
  const amountPaid = Number(payload.amount_paid || 0)
  const discount = Number(payload.discount_total || 0)
  const remaining = linesComplete ? Math.max(0, linesTotal - amountPaid - discount) : null

  return (
    <>
      {lines.length ? (
        <div className="voice-pending__section">
          <h3 className="voice-pending__section-title">Produits</h3>
          <ul className="voice-pending__lines">
            {lines.map((line, index) => {
              const total = lineTotalOf(line)
              return (
                <li key={`${line.description || 'ligne'}-${index}`} className="voice-pending__line">
                  <div className="voice-pending__line-main">
                    <strong>{line.description || 'Produit'}</strong>
                    <span>
                      {line.quantity
                        ? `${line.quantity} ${line.unit || ''}`.trim()
                        : 'Quantité à préciser'}
                      {line.unit_price != null ? ` × ${formatFCFA(line.unit_price)}` : ''}
                    </span>
                  </div>
                  <strong className="voice-pending__line-total">
                    {total != null ? formatFCFA(total) : 'À préciser'}
                  </strong>
                  <div className="voice-pending__line-badges">
                    {line.catalog_status === 'free' ? (
                      <span className="voice-pending__flag">Produit libre · stock non suivi</span>
                    ) : line.catalog_status === 'matched' ? (
                      <span className="voice-pending__flag">Catalogue</span>
                    ) : line.catalog_status === 'ambiguous' ? (
                      <span className="voice-pending__flag">À vérifier</span>
                    ) : null}
                    {line.stock_tracked ? (
                      <span className="voice-pending__flag">Stock suivi</span>
                    ) : null}
                    {line.price_ambiguous ? (
                      <span className="voice-pending__flag">Prix à préciser</span>
                    ) : null}
                  </div>
                </li>
              )
            })}
          </ul>
          <dl className="voice-pending__summary">
            {linesComplete ? (
              <div>
                <dt>Total</dt>
                <dd>{formatFCFA(linesTotal)}</dd>
              </div>
            ) : null}
            {discount > 0 ? (
              <div>
                <dt>Remise</dt>
                <dd>−{formatFCFA(discount)}</dd>
              </div>
            ) : null}
            {amountPaid > 0 ? (
              <div>
                <dt>Encaissé maintenant</dt>
                <dd>{formatFCFA(amountPaid)}</dd>
              </div>
            ) : null}
            {remaining != null && remaining > 0 ? (
              <div>
                <dt>Reste à payer</dt>
                <dd>{formatFCFA(remaining)}</dd>
              </div>
            ) : null}
            {payload.customer_name ? (
              <div>
                <dt>Client</dt>
                <dd>{payload.customer_name}</dd>
              </div>
            ) : null}
            {paymentLabel(payload.payment_method) ? (
              <div>
                <dt>Paiement</dt>
                <dd>{paymentLabel(payload.payment_method)}</dd>
              </div>
            ) : null}
          </dl>
        </div>
      ) : null}
      {operations.length ? (
        <div className="voice-pending__section">
          <h3 className="voice-pending__section-title">Opérations</h3>
          <ul className="voice-pending__ops">
            {operations.map((operation) => {
              const meta = [
                humanizeCategory(operation.category),
                paymentLabel(operation.payment_method),
                operation.customer_name || operation.supplier_name || operation.counterparty_name,
                operation.source_account && operation.destination_account
                  ? `${accountLabel(operation.source_account)} → ${accountLabel(operation.destination_account)}`
                  : null,
              ].filter(Boolean)
              return (
                <li key={operation.id || operation.client_id} className="voice-pending__op">
                  <div className="voice-pending__line-main">
                    <strong>
                      {OPERATION_LABELS[operation.type] ||
                        (operation.type === 'income'
                          ? 'Encaissement'
                          : operation.type === 'expense'
                            ? 'Dépense'
                            : operation.type)}
                    </strong>
                    {meta.length ? <span>{meta.join(' · ')}</span> : null}
                  </div>
                  <strong className="voice-pending__line-total">
                    {formatFCFA(operation.amount)}
                  </strong>
                  {operation.description ? (
                    <span className="voice-pending__desc">{operation.description}</span>
                  ) : null}
                </li>
              )
            })}
          </ul>
        </div>
      ) : null}
    </>
  )
}
