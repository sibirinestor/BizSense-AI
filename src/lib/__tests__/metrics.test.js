import test from 'node:test'
import assert from 'node:assert/strict'
import {
  addDays,
  bestSalesDay,
  dailySeriesForRange,
  inRange,
  largestExpenseCategory,
  monthBounds,
  parseIso,
  percentDelta,
  shiftWeek,
  statsForRange,
  weekBounds,
} from '../metrics.js'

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
