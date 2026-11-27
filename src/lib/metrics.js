/**
 * Agrégations factuelles calculées à partir des transactions renvoyées par l'API.
 * Aucune donnée de démonstration, aucune projection : uniquement des sommes
 * et des regroupements sur les opérations réellement chargées.
 */

const DAY_MS = 86400000

export function isoDate(date) {
  const d = new Date(date.getFullYear(), date.getMonth(), date.getDate())
  const month = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${d.getFullYear()}-${month}-${day}`
}

export function parseIso(iso) {
  const [y, m, d] = String(iso).split('-').map(Number)
  return new Date(y, (m || 1) - 1, d || 1)
}

export function addDays(iso, days) {
  const d = parseIso(iso)
  d.setDate(d.getDate() + days)
  return isoDate(d)
}

/** Semaine lundi → dimanche contenant `date`. */
export function weekBounds(date = new Date()) {
  const d = new Date(date.getFullYear(), date.getMonth(), date.getDate())
  const offset = (d.getDay() + 6) % 7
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
  const start = new Date(date.getFullYear(), date.getMonth(), 1)
  const end = new Date(date.getFullYear(), date.getMonth() + 1, 0)
  return { start: isoDate(start), end: isoDate(end) }
}

export function inRange(tx, start, end) {
  return Boolean(tx.date) && tx.date >= start && tx.date <= end
}

export function statsForRange(transactions, start, end) {
  const rows = transactions.filter((tx) => inRange(tx, start, end))
  const sum = (type) =>
    rows.filter((tx) => tx.type === type).reduce((total, tx) => total + (Number(tx.amount) || 0), 0)

  const cashSales = sum('sale')
  const expenses = sum('expense')
  const repayments = sum('repayment')
  const creditSales = sum('credit')
  // Les ventes à crédit restent des ventes (chiffre d'affaires), mais elles
  // n'augmentent pas les encaissements tant qu'elles ne sont pas remboursées.
  const sales = cashSales + creditSales

  return {
    sales,
    cashSales,
    expenses,
    repayments,
    creditSales,
    // Résultat de trésorerie : seules les ventes encaissées comptent.
    net: cashSales - expenses,
    moneyIn: cashSales + repayments,
    moneyOut: expenses,
    count: rows.length,
    salesCount: rows.filter((tx) => tx.type === 'sale' || tx.type === 'credit').length,
    expensesCount: rows.filter((tx) => tx.type === 'expense').length,
    repaymentCount: rows.filter((tx) => tx.type === 'repayment').length,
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
    const rows = transactions.filter((tx) => tx.date === iso)
    days.push({
      iso,
      letter: letters[parseIso(iso).getDay()],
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
    .filter((tx) => (tx.type === 'sale' || tx.type === 'credit') && inRange(tx, start, end))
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
    .filter((tx) => tx.type === 'expense' && inRange(tx, start, end))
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
