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
  // KPI « Dépenses courantes » = operating_expenses backend (hors frais MoMo
  // reconnus et hors remboursements sortants), pour que les périodes locales
  // et la semaine backend parlent de la même assiette. Classification frais
  // alignée sur activity_aggregator.is_mobile_money_fee / remboursement_sortant.
  const feeCategory = (category) => {
    const normalized = String(category || '').trim().toLowerCase().replace(/\s+/g, ' ')
    const compact = normalized.replace(/_/g, ' ')
    return compact.includes('frais') && (compact.includes('mobile money') || compact.includes('momo'))
  }
  const signedExpenseRows = rows.filter(
    (tx) => categoryOf(tx) === 'expense' && tx.category !== 'retour_vente',
  )
  const mobileMoneyFees = signedExpenseRows
    .filter((tx) => feeCategory(tx.category))
    .reduce((total, tx) => total + amountOf(tx), 0)
  const outgoingRefunds = signedExpenseRows
    .filter((tx) => String(tx.category || '').trim().toLowerCase() === 'remboursement_sortant')
    .reduce((total, tx) => total + amountOf(tx), 0)
  const operatingExpenses = expenses - mobileMoneyFees - outgoingRefunds
  const stockPurchases = sum('stock_purchase')
  const supplierPayments = sum('supplier_payment')
  const personalWithdrawals = sum('personal_withdrawal')
  const ownerContributions = sum('owner_contribution')
  const transfers = sum('transfer')
  const repayments = sum('repayment')
  const creditSales = sum('credit')
  // Répartition des ventes encaissées par famille de paiement. Le type
  // backend fait foi ; la méthode adaptée sert pour la démo. Une vente de
  // famille inconnue n'est imputée à aucune famille (jamais devinée).
  const collectedFamily = (tx) => {
    const raw = tx.financialType || tx.type
    if (raw === 'cash_sale') return 'cash'
    if (raw === 'mobile_money_sale') return 'mobile'
    if (tx.method === 'cash') return 'cash'
    if (['momo', 'tmoney', 'flooz'].includes(tx.method)) return 'mobile'
    return null
  }
  const collectedByFamily = (family) =>
    rows
      .filter((tx) => categoryOf(tx) === 'sale' && collectedFamily(tx) === family)
      .reduce((total, tx) => total + amountOf(tx), 0)
  const cashCollected = collectedByFamily('cash')
  const mobileCollected = collectedByFamily('mobile')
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
  // Trésorerie (même définition que l'agrégateur backend : entrées = ventes
  // encaissées + remboursements clients + apports ; sorties = dépenses +
  // retours acceptés remboursés + stock + fournisseurs + retraits personnels).
  // Les transferts internes sont neutres et exclus des deux côtés.
  const acceptedReturns = acceptedReturnExpenses - returnReversals
  const inflowTotal = cashSales + repayments + ownerContributions
  const outflowTotal = totalOutflows + acceptedReturns
  const sortiesProfessionnelles = outflowTotal - personalWithdrawals
  const netTreasuryDelta = inflowTotal - outflowTotal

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
    cashCollected,
    mobileCollected,
    acceptedReturns,
    operatingExpenses,
    outgoingRefunds,
    mobileMoneyFees,
    inflowTotal,
    outflowTotal,
    sortiesProfessionnelles,
    sortiesTresorerie: outflowTotal,
    netTreasuryDelta,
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

/* ---------------- Agrégats backend & troncature (L6-3/L6-4) ----------------
 * La liste des transactions chargée côté client est paginée (200 par défaut
 * côté backend) : au-delà, les totaux recalculés localement peuvent être
 * incomplets. Quand le résumé hebdomadaire backend est disponible pour la
 * période affichée, ses champs nommés font foi pour les totaux monétaires ;
 * sinon on garde le calcul local et le consommateur affiche un avertissement
 * « partiel ». Forme inspectée sur dev (`weekly_summary_service`) :
 * activity.{sales_gross, returns, sales_net|sales_total,
 *   collected_sales_total|cash_sales_total+mobile_money_sales_total,
 *   credit_sales_total, repayments_total, expense_total,
 *   stock_purchase_total, supplier_payment_total,
 *   personal_withdrawal_total, owner_contribution_total,
 *   internal_transfer_total, transaction_count}
 * + repli repayments_received_total au niveau racine. Aucun champ inventé :
 * un champ absent conserve la valeur locale (jamais un zéro substitué). */

export const PARTIAL_TRANSACTIONS_THRESHOLD = 200

export function transactionsPartial(transactions, threshold = PARTIAL_TRANSACTIONS_THRESHOLD) {
  return Array.isArray(transactions) && transactions.length >= threshold
}

function finiteNumber(value) {
  if (value === null || value === undefined || value === '') return null
  const n = Number(value)
  return Number.isFinite(n) ? n : null
}

function firstFinite(...values) {
  for (const value of values) {
    const n = finiteNumber(value)
    if (n !== null) return n
  }
  return null
}

/**
 * Applique les totaux backend d'un résumé hebdomadaire à des stats locales
 * de même forme (`statsForRange`). `bounds` ({start,end}) garantit que le
 * résumé correspond bien à la période affichée : en cas de décalage
 * (ex. résumé de la semaine courante pour une semaine passée), les stats
 * locales sont conservées telles quelles (`totalsSource: 'local'`).
 * `moneyIn`/`net` gardent la sémantique locale (ventes encaissées -
 * dépenses courantes), alimentés par les valeurs backend quand présentes.
 */
export function applyBackendWeeklyTotals(localStats, weeklySummary, bounds) {
  const local = { ...(localStats || {}), totalsSource: 'local' }
  if (!localStats || !weeklySummary) return local
  if (
    bounds?.start &&
    weeklySummary.week_start &&
    String(weeklySummary.week_start) !== bounds.start
  ) {
    return local
  }
  if (bounds?.end && weeklySummary.week_end && String(weeklySummary.week_end) !== bounds.end) {
    return local
  }
  const a = weeklySummary.activity || {}
  const collected =
    firstFinite(a.collected_sales_total, weeklySummary.collected_sales_total) ??
    (finiteNumber(a.cash_sales_total) !== null && finiteNumber(a.mobile_money_sales_total) !== null
      ? a.cash_sales_total + a.mobile_money_sales_total
      : null)
  const creditSales = firstFinite(a.credit_sales_total)
  const expenses = firstFinite(a.expense_total)
  const repayments = firstFinite(a.repayments_total, weeklySummary.repayments_received_total)
  const stockPurchases = firstFinite(a.stock_purchase_total)
  const supplierPayments = firstFinite(a.supplier_payment_total)
  const personalWithdrawals = firstFinite(a.personal_withdrawal_total)
  const applied = {
    sales_gross: firstFinite(a.sales_gross),
    returns: firstFinite(a.returns),
    sales_net: firstFinite(a.sales_net, a.sales_total),
    creditSales,
    cashSales: collected,
    expenses,
    repayments,
    stockPurchases,
    supplierPayments,
    personalWithdrawals,
    ownerContributions: firstFinite(a.owner_contribution_total),
    transfers: firstFinite(a.internal_transfer_total),
    // Split encaissé par famille + trésorerie backend (champs nommés FIN-D4
    // du résumé hebdomadaire). Absent côté backend = valeur locale conservée.
    cashCollected: firstFinite(a.cash_sales_total),
    mobileCollected: firstFinite(a.mobile_money_sales_total),
    acceptedReturns: firstFinite(a.accepted_returns),
    operatingExpenses: firstFinite(a.operating_expenses),
    outgoingRefunds: firstFinite(a.outgoing_refunds),
    mobileMoneyFees: firstFinite(a.mobile_money_fee_total, a.mobile_money_fees),
    count: firstFinite(a.transaction_count),
  }
  const hasBackend = Object.values(applied).some((v) => v !== null)
  if (!hasBackend) return local

  const next = { ...local }
  for (const [key, value] of Object.entries(applied)) {
    if (value !== null) next[key] = value
  }
  next.sales = next.sales_net ?? next.sales
  if (collected !== null || creditSales !== null) {
    next.salesRecorded = (next.cashSales ?? 0) + (next.creditSales ?? 0)
  }
  next.moneyIn = (next.cashSales ?? 0) + (next.repayments ?? 0)
  next.moneyOut = next.expenses ?? 0
  next.net = (next.cashSales ?? 0) - (next.expenses ?? 0)
  next.totalOutflows =
    (next.expenses ?? 0) +
    (next.stockPurchases ?? 0) +
    (next.supplierPayments ?? 0) +
    (next.personalWithdrawals ?? 0)
  // Trésorerie recalculée depuis les composantes fusionnées (jamais des
  // champs backend appliqués isolément) : un payload partiel ne peut pas
  // produire un flux net incohérent avec les dépenses affichées.
  const backendTreasury =
    firstFinite(a.inflow_total) !== null ||
    firstFinite(a.outflow_total) !== null ||
    firstFinite(a.net_treasury_delta) !== null
  if (backendTreasury) {
    next.inflowTotal =
      (next.cashSales ?? 0) + (next.repayments ?? 0) + (next.ownerContributions ?? 0)
    next.outflowTotal =
      (next.expenses ?? 0) +
      (next.mobileMoneyFees ?? 0) +
      (next.acceptedReturns ?? 0) +
      (next.stockPurchases ?? 0) +
      (next.supplierPayments ?? 0) +
      (next.personalWithdrawals ?? 0)
    next.netTreasuryDelta = next.inflowTotal - next.outflowTotal
    next.sortiesProfessionnelles = next.outflowTotal - (next.personalWithdrawals ?? 0)
    next.sortiesTresorerie = next.outflowTotal
  }
  next.totalsSource = 'backend'
  return next
}

export function percentDelta(current, previous) {
  if (!previous || previous <= 0) return null
  return ((current - previous) / previous) * 100
}

export function dailySeriesForRange(transactions, start, end) {
  const days = []
  const letters = ['D', 'L', 'M', 'M', 'J', 'V', 'S']
  // Signé par les reversals, comme les totaux : une annulation de vente
  // réduit le jour d'origine au lieu de gonfler la série.
  const amountOf = (tx) => (tx.reversalOfId ? -1 : 1) * (Number(tx.amount) || 0)
  for (let iso = start; iso <= end; iso = addDays(iso, 1)) {
    const rows = transactions.filter((tx) => inLedger(tx) && tx.date === iso)
    days.push({
      iso,
      letter: letters[parseIso(iso).getUTCDay()],
      sales: rows
        .filter((tx) => tx.type === 'sale' || tx.type === 'credit')
        .reduce((s, tx) => s + amountOf(tx), 0),
      expenses: rows.filter((tx) => tx.type === 'expense').reduce((s, tx) => s + amountOf(tx), 0),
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
    .forEach((tx) =>
      byDay.set(tx.date, (byDay.get(tx.date) || 0) + (tx.reversalOfId ? -1 : 1) * (Number(tx.amount) || 0)),
    )
  let best = null
  byDay.forEach((amount, iso) => {
    if (amount <= 0) return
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
