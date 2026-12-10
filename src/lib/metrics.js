/**
 * Agrégations factuelles calculées à partir des transactions renvoyées par l'API.
 * Aucune donnée de démonstration, aucune projection : uniquement des sommes
 * et des regroupements sur les opérations réellement chargées.
 */

const DAY_MS = 86400000

// Statuts du ledger : `confirmed` (-> `recorded`) et `corrected` restent dans
// les indicateurs ; `pending_confirmation` et `cancelled` en sont exclus.
// Les données de démonstration n'ont pas de statut : elles restent comptées.
const LEDGER_STATUSES = new Set(['recorded', 'corrected'])

function inLedger(tx) {
  return tx.status === undefined || LEDGER_STATUSES.has(tx.status)
}

// Correspondance des types backend vers les catégories utilisées par les vues.
// Les retraits personnels et les achats de stock ne sont pas des dépenses courantes.
const FINANCIAL_CATEGORY = {
  cash_sale: 'sale',
  mobile_money_sale: 'sale',
  credit_sale: 'credit',
  customer_repayment: 'repayment',
  expense: 'expense',
  stock_purchase: 'stock_purchase',
  supplier_payment: 'supplier_payment',
  personal_withdrawal: 'personal_withdrawal',
  withdrawal: 'personal_withdrawal',
  internal_transfer: 'transfer',
  owner_contribution: 'owner_contribution',
}

function categoryOf(tx) {
  const raw = tx.financialType || tx.type
  return FINANCIAL_CATEGORY[raw] || raw
}

// Les dates financières sont exprimées dans le fuseau métier Africa/Lome
// (UTC+0 toute l'année). On utilise donc explicitement UTC plutôt que le fuseau
// du navigateur, afin que tous les écrans partagent les mêmes bornes.
export function isoDate(date) {
  const month = String(date.getUTCMonth() + 1).padStart(2, '0')
  const day = String(date.getUTCDate()).padStart(2, '0')
  return `${date.getUTCFullYear()}-${month}-${day}`
}

export function parseIso(iso) {
  const [y, m, d] = String(iso).split('-').map(Number)
  return new Date(Date.UTC(y, (m || 1) - 1, d || 1))
}

export function addDays(iso, days) {
  const d = parseIso(iso)
  d.setUTCDate(d.getUTCDate() + days)
  return isoDate(d)
}

/** Semaine lundi → dimanche contenant `date`. */
export function weekBounds(date = new Date()) {
  const d = new Date(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()))
  const offset = (d.getUTCDay() + 6) % 7
  const start = new Date(d.getTime() - offset * DAY_MS)
  const end = new Date(start.getTime() + 6 * DAY_MS)
  return { start: isoDate(start), end: isoDate(end) }
}

export function shiftWeek(bounds, weeks) {
  return {
    start: addDays(bounds.start, weeks * 7),
    end: addDays(bounds.end, weeks * 7),
  }
}

export function monthBounds(date = new Date()) {
  const start = new Date(Date.UTC(date.getFullYear(), date.getMonth(), 1))
  const end = new Date(Date.UTC(date.getFullYear(), date.getMonth() + 1, 0))
  return { start: isoDate(start), end: isoDate(end) }
}

export function inRange(tx, start, end) {
  return Boolean(tx.date) && tx.date >= start && tx.date <= end
}

export function statsForRange(transactions, start, end) {
  const rows = transactions.filter((tx) => inLedger(tx) && inRange(tx, start, end))
  const amountOf = (tx) => (tx.reversalOfId ? -1 : 1) * (Number(tx.amount) || 0)
  const sum = (category) =>
    rows
      .filter((tx) => categoryOf(tx) === category)
      .reduce((total, tx) => total + amountOf(tx), 0)

  const cashSales = sum('sale')
  const expenses = rows
    .filter((tx) => categoryOf(tx) === 'expense' && tx.category !== 'retour_vente')
    .reduce((total, tx) => total + amountOf(tx), 0)
  const stockPurchases = sum('stock_purchase')
  const supplierPayments = sum('supplier_payment')
  const personalWithdrawals = sum('personal_withdrawal')
  const ownerContributions = sum('owner_contribution')
  const transfers = sum('transfer')
  const repayments = sum('repayment')
  const creditSales = sum('credit')
  // Les ventes à crédit restent des ventes (chiffre d'affaires), mais elles
  // n'augmentent pas les encaissements tant qu'elles ne sont pas remboursées.
  const sales = cashSales + creditSales
  const saleRows = rows.filter((tx) => ['sale', 'credit'].includes(categoryOf(tx)))
  const acceptedReturnRows = rows.filter(
    (tx) => categoryOf(tx) === 'expense' && tx.category === 'retour_vente',
  )
  const rawAmount = (tx) => Number(tx.amount)
  const salesGross = saleRows
    .filter((tx) => !tx.reversalOfId)
    .reduce((total, tx) => total + rawAmount(tx), 0)
  const saleReturns = saleRows
    .filter((tx) => tx.reversalOfId)
    .reduce((total, tx) => total + rawAmount(tx), 0)
  const acceptedReturnExpenses = acceptedReturnRows
    .filter((tx) => !tx.reversalOfId)
    .reduce((total, tx) => total + rawAmount(tx), 0)
  const returnReversals = acceptedReturnRows
    .filter((tx) => tx.reversalOfId)
    .reduce((total, tx) => total + rawAmount(tx), 0)
  const returns = saleReturns + acceptedReturnExpenses - returnReversals
  const salesNet = salesGross - returns
  const totalOutflows = expenses + stockPurchases + supplierPayments + personalWithdrawals

  return {
    // `sales` remains compatible alias for CA net; `cashSales + creditSales`
    // independently confirms sales_gross - returns in the backend contract.
    sales: salesNet,
    sales_gross: salesGross,
    returns,
    sales_net: salesNet,
    salesRecorded: sales,
    cashSales,
    expenses,
    stockPurchases,
    supplierPayments,
    personalWithdrawals,
    ownerContributions,
    transfers,
    totalOutflows,
    repayments,
    creditSales,
    // Résultat de trésorerie : seules les ventes encaissées comptent.
    net: cashSales - expenses,
    moneyIn: cashSales + repayments,
    moneyOut: expenses,
    count: rows.length,
    salesCount: rows.filter((tx) => categoryOf(tx) === 'sale' || categoryOf(tx) === 'credit').length,
    expensesCount: rows.filter((tx) => categoryOf(tx) === 'expense').length,
    repaymentCount: rows.filter((tx) => categoryOf(tx) === 'repayment').length,
    archived: false,
  }
}

export function percentDelta(current, previous) {
  if (!previous || previous <= 0) return null
  return ((current - previous) / previous) * 100
}

export function dailySeriesForRange(transactions, start, end) {
  const days = []
  const letters = ['D', 'L', 'M', 'M', 'J', 'V', 'S']
  for (let iso = start; iso <= end; iso = addDays(iso, 1)) {
    const rows = transactions.filter((tx) => inLedger(tx) && tx.date === iso)
    days.push({
      iso,
      letter: letters[parseIso(iso).getUTCDay()],
      sales: rows
        .filter((tx) => tx.type === 'sale' || tx.type === 'credit')
        .reduce((s, tx) => s + tx.amount, 0),
      expenses: rows.filter((tx) => tx.type === 'expense').reduce((s, tx) => s + tx.amount, 0),
    })
  }
  return days
}

export function bestSalesDay(transactions, start, end) {
  const byDay = new Map()
  transactions
    .filter(
      (tx) =>
        inLedger(tx) &&
        (tx.type === 'sale' || tx.type === 'credit') &&
        inRange(tx, start, end),
    )
    .forEach((tx) => byDay.set(tx.date, (byDay.get(tx.date) || 0) + tx.amount))
  let best = null
  byDay.forEach((amount, iso) => {
    if (!best || amount > best.amount) best = { iso, amount }
  })
  return best
}

export function largestExpenseCategory(transactions, start, end) {
  const byCategory = new Map()
  transactions
    .filter((tx) => inLedger(tx) && tx.type === 'expense' && inRange(tx, start, end))
    .forEach((tx) => {
      const key = tx.category || 'Sans catégorie'
      byCategory.set(key, (byCategory.get(key) || 0) + tx.amount)
    })
  let best = null
  byCategory.forEach((amount, category) => {
    if (!best || amount > best.amount) best = { category, amount }
  })
  return best
}
