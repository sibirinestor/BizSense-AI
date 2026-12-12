import test from 'node:test'
import assert from 'node:assert/strict'
import {
  addDays,
  applyBackendWeeklyTotals,
  bestSalesDay,
  dailySeriesForRange,
  inRange,
  largestExpenseCategory,
  monthBounds,
  parseIso,
  percentDelta,
  shiftWeek,
  statsForRange,
  transactionsPartial,
  weekBounds,
} from '../metrics.js'
import { adaptTransaction } from '../adapters.js'

const TX = [
  { id: '1', date: '2026-11-23', type: 'sale', amount: 12000, category: 'Ventes' },
  { id: '2', date: '2026-11-23', type: 'expense', amount: 4000, category: 'Stock' },
  { id: '3', date: '2026-11-24', type: 'sale', amount: 8000, category: 'Ventes' },
  { id: '4', date: '2026-11-24', type: 'credit', amount: 5000, category: 'Crédit' },
  { id: '5', date: '2026-11-25', type: 'repayment', amount: 2000, category: 'Crédit' },
  { id: '6', date: '2026-11-25', type: 'expense', amount: 1000, category: 'Transport' },
  { id: '7', date: '2026-11-16', type: 'sale', amount: 6000, category: 'Ventes' },
]

test('weekBounds renvoie lundi → dimanche de la semaine', () => {
  const bounds = weekBounds(new Date(2026, 10, 25))
  assert.deepEqual(bounds, { start: '2026-11-23', end: '2026-11-29' })
})

test('shiftWeek décale de sept jours par semaine', () => {
  assert.deepEqual(shiftWeek({ start: '2026-11-23', end: '2026-11-29' }, -1), {
    start: '2026-11-16',
    end: '2026-11-22',
  })
})

test('monthBounds couvre le mois calendaire', () => {
  assert.deepEqual(monthBounds(new Date(2026, 10, 23)), {
    start: '2026-11-01',
    end: '2026-11-30',
  })
})

test('les opérations non confirmées sont exclues des indicateurs', () => {
  const rows = [
    { date: '2026-11-23', type: 'sale', amount: 10000, status: 'recorded' },
    { date: '2026-11-23', type: 'sale', amount: 5000, status: 'pending' },
    { date: '2026-11-23', type: 'sale', amount: 7000, status: 'cancelled' },
    { date: '2026-11-23', type: 'sale', amount: 3000, status: 'corrected' },
    { date: '2026-11-23', type: 'sale', amount: 2000 },
  ]
  const stats = statsForRange(rows, '2026-11-23', '2026-11-29')
  assert.equal(stats.cashSales, 15000)
  assert.equal(stats.count, 3)
  assert.equal(stats.salesCount, 3)
})

test('les types financiers backend restent distingués après adaptation', () => {
  const backend = [
    {
      id: 'a',
      type: 'expense',
      amount: 1000,
      currency: 'XOF',
      occurred_at: '2026-11-23T10:00:00Z',
      status: 'confirmed',
    },
    {
      id: 'b',
      type: 'personal_withdrawal',
      amount: 2000,
      currency: 'XOF',
      occurred_at: '2026-11-23T11:00:00Z',
      status: 'confirmed',
    },
    {
      id: 'c',
      type: 'stock_purchase',
      amount: 3000,
      currency: 'XOF',
      occurred_at: '2026-11-23T12:00:00Z',
      status: 'confirmed',
    },
    {
      id: 'd',
      type: 'supplier_payment',
      amount: 4000,
      currency: 'XOF',
      occurred_at: '2026-11-23T13:00:00Z',
      status: 'confirmed',
    },
    {
      id: 'e',
      type: 'credit_sale',
      amount: 5000,
      currency: 'XOF',
      occurred_at: '2026-11-23T14:00:00Z',
      status: 'confirmed',
    },
  ]
  const adapted = backend.map(adaptTransaction)
  assert.deepEqual(
    adapted.map((tx) => tx.financialType),
    ['expense', 'personal_withdrawal', 'stock_purchase', 'supplier_payment', 'credit_sale'],
  )

  const stats = statsForRange(adapted, '2026-11-23', '2026-11-29')
  assert.equal(stats.expenses, 1000)
  assert.equal(stats.personalWithdrawals, 2000)
  assert.equal(stats.stockPurchases, 3000)
  assert.equal(stats.supplierPayments, 4000)
  assert.equal(stats.totalOutflows, 10000)
  assert.equal(stats.creditSales, 5000)
  assert.equal(stats.moneyIn, 0)
})

test('apport propriétaire et reversal restent cohérents dans les indicateurs', () => {
  const base = {
    currency: 'XOF',
    occurred_at: '2026-11-23T10:00:00Z',
    status: 'confirmed',
  }
  const rows = [
    adaptTransaction({ ...base, id: 'c', type: 'owner_contribution', amount: 10000 }),
    adaptTransaction({ ...base, id: 's', type: 'cash_sale', amount: 3000 }),
    adaptTransaction({
      ...base,
      id: 'r',
      type: 'cash_sale',
      amount: 3000,
      reversal_of_id: 's',
    }),
  ]
  const stats = statsForRange(rows, '2026-11-23', '2026-11-29')
  assert.equal(stats.ownerContributions, 10000)
  assert.equal(stats.sales, 0)
  assert.equal(stats.cashSales, 0)
  // Un apport n'est pas un encaissement commercial : moneyIn reste nul.
  assert.equal(stats.moneyIn, 0)
  assert.equal(rows[2].reversalOfId, 's')
})

test('les ventes à crédit comptent comme ventes mais pas comme encaissements', () => {
  const stats = statsForRange(TX, '2026-11-23', '2026-11-29')
  assert.equal(stats.cashSales, 20000)
  assert.equal(stats.creditSales, 5000)
  assert.equal(stats.sales, 25000)
  assert.equal(stats.repayments, 2000)
  assert.equal(stats.expenses, 5000)
  assert.equal(stats.moneyIn, 22000)
  assert.equal(stats.moneyOut, 5000)
  assert.equal(stats.net, 15000)
  assert.equal(stats.count, 6)
  assert.equal(stats.salesCount, 3)
  assert.equal(stats.expensesCount, 2)
  assert.equal(stats.repaymentCount, 1)
})

test('une plage vide renvoie des zéros explicites', () => {
  const stats = statsForRange(TX, '2026-12-01', '2026-12-31')
  assert.equal(stats.sales, 0)
  assert.equal(stats.expenses, 0)
  assert.equal(stats.count, 0)
  assert.equal(stats.net, 0)
})

test('percentDelta gère l’absence de référence', () => {
  assert.equal(percentDelta(120, 100), 20)
  assert.equal(percentDelta(80, 100), -20)
  assert.equal(percentDelta(100, 0), null)
  assert.equal(percentDelta(0, 0), null)
})

test('dailySeriesForRange produit sept jours avec lettres et totaux', () => {
  const series = dailySeriesForRange(TX, '2026-11-23', '2026-11-29')
  assert.equal(series.length, 7)
  assert.equal(series[0].iso, '2026-11-23')
  assert.equal(series[0].letter, 'L')
  assert.equal(series[0].sales, 12000)
  assert.equal(series[0].expenses, 4000)
  assert.equal(series[1].sales, 13000)
  assert.equal(series[6].iso, '2026-11-29')
  assert.equal(series[6].sales, 0)
})

test('bestSalesDay inclut les ventes à crédit de la plage', () => {
  assert.deepEqual(bestSalesDay(TX, '2026-11-23', '2026-11-29'), {
    iso: '2026-11-24',
    amount: 13000,
  })
  assert.equal(bestSalesDay(TX, '2026-12-01', '2026-12-31'), null)
})

test('largestExpenseCategory regroupe les dépenses par catégorie', () => {
  assert.deepEqual(largestExpenseCategory(TX, '2026-11-23', '2026-11-29'), {
    category: 'Stock',
    amount: 4000,
  })
})

test('les utilitaires de dates restent cohérents', () => {
  assert.equal(addDays('2026-11-30', 1), '2026-12-01')
  assert.equal(addDays('2026-03-01', -1), '2026-02-28')
  assert.equal(parseIso('2026-11-23').getMonth(), 10)
  assert.equal(inRange({ date: '2026-11-23' }, '2026-11-23', '2026-11-29'), true)
  assert.equal(inRange({ date: '2026-11-30' }, '2026-11-23', '2026-11-29'), false)
  assert.equal(inRange({}, '2026-11-23', '2026-11-29'), false)
})

test('D1 CA brut - retours = CA net sans compter remboursement, transfert, apport ni dépense', () => {
  const rows = [
    { date: '2026-11-23', type: 'sale', amount: 10000 },
    { date: '2026-11-23', type: 'sale', amount: 3000, reversalOfId: 'sale-1' },
    { date: '2026-11-24', type: 'credit', amount: 5000 },
    { date: '2026-11-24', type: 'repayment', amount: 4000 },
    { date: '2026-11-24', type: 'expense', amount: 2000 },
    { date: '2026-11-24', type: 'transfer', amount: 2000 },
    { date: '2026-11-24', type: 'contribution', amount: 2000 },
  ]
  const stats = statsForRange(rows, '2026-11-23', '2026-11-29')
  assert.equal(stats.sales_gross, 15000)
  assert.equal(stats.returns, 3000)
  assert.equal(stats.sales_net, 12000)
  assert.equal(stats.sales, stats.sales_net)
  assert.equal(stats.sales_gross - stats.returns, stats.sales_net)
})

test('D1 retour accepté `retour_vente` réduit le CA sans être une dépense opérationnelle', () => {
  const rows = [
    { date: '2026-11-23', type: 'sale', amount: 10000 },
    { date: '2026-11-23', type: 'expense', amount: 3000, category: 'retour_vente' },
    { date: '2026-11-23', type: 'expense', amount: 2000, category: 'remboursement_sortant' },
  ]
  const stats = statsForRange(rows, '2026-11-23', '2026-11-29')
  // `retour_vente`, in this codebase, represents returned goods + payback;
  // separate `remboursement_sortant` is output only when actually separate.
  assert.equal(stats.sales_gross, 10000)
  assert.equal(stats.returns, 3000)
  assert.equal(stats.sales_net, 7000)
})

test('L6-4 : les agrégats backend priment sur le recalcul local (période concordante)', () => {
  const local = statsForRange(TX, '2026-11-23', '2026-11-29')
  const weekly = {
    week_start: '2026-11-23',
    week_end: '2026-11-29',
    activity: {
      sales_gross: 99999,
      returns: 9999,
      sales_net: 90000,
      collected_sales_total: 80000,
      credit_sales_total: 10000,
      repayments_total: 7000,
      expense_total: 6000,
      stock_purchase_total: 3000,
      supplier_payment_total: 1000,
      personal_withdrawal_total: 500,
      transaction_count: 42,
    },
  }
  const merged = applyBackendWeeklyTotals(local, weekly, { start: '2026-11-23', end: '2026-11-29' })
  assert.equal(merged.totalsSource, 'backend')
  assert.equal(merged.sales_gross, 99999)
  assert.equal(merged.returns, 9999)
  assert.equal(merged.sales_net, 90000)
  assert.equal(merged.sales, 90000)
  assert.equal(merged.creditSales, 10000)
  assert.equal(merged.cashSales, 80000)
  assert.equal(merged.repayments, 7000)
  assert.equal(merged.expenses, 6000)
  assert.equal(merged.stockPurchases, 3000)
  assert.equal(merged.count, 42)
  // Sémantique locale conservée, alimentée par les valeurs backend.
  assert.equal(merged.moneyIn, 87000)
  assert.equal(merged.net, 74000)
  assert.equal(merged.totalOutflows, 6000 + 3000 + 1000 + 500)
})

test('L6-4 : résumé d’une autre semaine ignoré, champs absents jamais remplacés par zéro', () => {
  const local = statsForRange(TX, '2026-11-23', '2026-11-29')
  const otherWeek = applyBackendWeeklyTotals(
    local,
    { week_start: '2026-11-16', week_end: '2026-11-22', activity: { sales_gross: 1 } },
    { start: '2026-11-23', end: '2026-11-29' },
  )
  assert.equal(otherWeek.totalsSource, 'local')
  assert.equal(otherWeek.sales_gross, local.sales_gross)

  const partial = applyBackendWeeklyTotals(local, { activity: { expense_total: 1234 } }, {
    start: '2026-11-23',
    end: '2026-11-29',
  })
  assert.equal(partial.totalsSource, 'backend')
  assert.equal(partial.expenses, 1234)
  assert.equal(partial.sales, local.sales)
  assert.equal(partial.creditSales, local.creditSales)

  assert.equal(applyBackendWeeklyTotals(local, null).totalsSource, 'local')
})

test('L6-4 : seuil de troncature à 200 opérations chargées', () => {
  assert.equal(transactionsPartial(Array.from({ length: 199 }, (_, i) => ({ id: i }))), false)
  assert.equal(transactionsPartial(Array.from({ length: 200 }, (_, i) => ({ id: i }))), true)
  assert.equal(transactionsPartial([]), false)
  assert.equal(transactionsPartial(undefined), false)
})
