import test from 'node:test'
import assert from 'node:assert/strict'
import {
  accountBreakdown,
  buildAssistantInsights,
  compareValues,
  paymentSplit,
  recoveryRate,
  resolvePeriod,
  stockValue,
} from '../dashboard.js'
import {
  applyBackendWeeklyTotals,
  bestSalesDay,
  dailySeriesForRange,
  statsForRange,
} from '../metrics.js'

const TODAY = '2026-12-13' // dimanche
const WEEK = { start: '2026-12-07', end: '2026-12-13' }
const WEEKS = [WEEK, { start: '2026-11-30', end: '2026-12-06' }]

/* ---------------- Périodes ---------------- */

test('resolvePeriod today compare à hier', () => {
  const r = resolvePeriod('today', { today: TODAY })
  assert.equal(r.invalid, false)
  assert.deepEqual([r.current.start, r.current.end], ['2026-12-13', '2026-12-13'])
  assert.deepEqual([r.previous.start, r.previous.end], ['2026-12-12', '2026-12-12'])
})

test('resolvePeriod week compare à la semaine précédente de même longueur', () => {
  const r = resolvePeriod('week', { today: TODAY, week: WEEK })
  assert.deepEqual([r.current.start, r.current.end], ['2026-12-07', '2026-12-13'])
  assert.deepEqual([r.previous.start, r.previous.end], ['2026-11-30', '2026-12-06'])
})

test('resolvePeriod lastWeek utilise weeks[1] et compare à la semaine avant', () => {
  const r = resolvePeriod('lastWeek', { today: TODAY, week: WEEK, weeks: WEEKS })
  assert.deepEqual([r.current.start, r.current.end], ['2026-11-30', '2026-12-06'])
  assert.deepEqual([r.previous.start, r.previous.end], ['2026-11-23', '2026-11-29'])
  assert.equal(resolvePeriod('lastWeek', { today: TODAY }).invalid, true)
})

test('resolvePeriod 7days compare aux 7 jours précédents', () => {
  const r = resolvePeriod('7days', { today: TODAY })
  assert.deepEqual([r.current.start, r.current.end], ['2026-12-07', '2026-12-13'])
  assert.deepEqual([r.previous.start, r.previous.end], ['2026-11-30', '2026-12-06'])
})

test('resolvePeriod month couvre le mois calendaire et compare à durée écoulée égale', () => {
  const r = resolvePeriod('month', { today: TODAY })
  assert.deepEqual([r.current.start, r.current.end], ['2026-12-01', '2026-12-31'])
  // 13 décembre : le mois dernier est ramené aux 13 premiers jours (jamais le mois plein).
  assert.deepEqual([r.previous.start, r.previous.end], ['2026-11-01', '2026-11-13'])
  const endOfMonth = resolvePeriod('month', { today: '2026-03-31' })
  assert.deepEqual([endOfMonth.previous.start, endOfMonth.previous.end], ['2026-02-01', '2026-02-28'])
})

test('resolvePeriod lastMonth gère février et les longueurs de mois', () => {
  const r = resolvePeriod('lastMonth', { today: '2026-03-15' })
  assert.deepEqual([r.current.start, r.current.end], ['2026-02-01', '2026-02-28'])
  assert.deepEqual([r.previous.start, r.previous.end], ['2026-01-01', '2026-01-31'])
})

test('resolvePeriod custom compare à la même durée immédiatement avant', () => {
  const r = resolvePeriod('custom', {
    today: TODAY,
    custom: { start: '2026-12-01', end: '2026-12-10' },
  })
  assert.deepEqual([r.current.start, r.current.end], ['2026-12-01', '2026-12-10'])
  assert.deepEqual([r.previous.start, r.previous.end], ['2026-11-21', '2026-11-30'])
})

test('resolvePeriod custom invalide si bornes manquantes ou inversées', () => {
  assert.equal(resolvePeriod('custom', { today: TODAY, custom: { start: '2026-12-10', end: '2026-12-01' } }).invalid, true)
  assert.equal(resolvePeriod('custom', { today: TODAY }).invalid, true)
  assert.equal(resolvePeriod('inconnue', { today: TODAY }).invalid, true)
})

/* ---------------- Comparaisons ---------------- */

test('compareValues calcule écart absolu et pourcentage si référence > 0', () => {
  assert.deepEqual(compareValues(1500, 1000), { current: 1500, reference: 1000, delta: 500, pct: 50 })
  assert.deepEqual(compareValues(800, 1000), { current: 800, reference: 1000, delta: -200, pct: -20 })
})

test('compareValues masque le % si référence nulle, négative ou absente', () => {
  assert.equal(compareValues(500, 0).pct, null)
  assert.equal(compareValues(500, 0).delta, 500)
  assert.equal(compareValues(500, -100).pct, null)
  assert.deepEqual(compareValues(null, 100), { current: null, reference: 100, delta: null, pct: null })
  assert.deepEqual(compareValues(100, undefined), { current: 100, reference: null, delta: null, pct: null })
})

/* ---------------- Stats : trésorerie et split ---------------- */

const RANGE_TX = [
  { id: '1', date: '2026-12-07', type: 'sale', financialType: 'cash_sale', method: 'cash', amount: 10000, status: 'recorded' },
  { id: '2', date: '2026-12-07', type: 'sale', financialType: 'mobile_money_sale', method: 'momo', amount: 4000, status: 'recorded' },
  { id: '3', date: '2026-12-08', type: 'credit', financialType: 'credit_sale', amount: 6000, status: 'recorded' },
  { id: '4', date: '2026-12-08', type: 'expense', financialType: 'expense', amount: 3000, category: 'Transport', status: 'recorded' },
  { id: '5', date: '2026-12-09', type: 'repayment', financialType: 'customer_repayment', amount: 2000, status: 'recorded' },
  { id: '6', date: '2026-12-09', type: 'expense', financialType: 'stock_purchase', amount: 5000, status: 'recorded' },
  { id: '7', date: '2026-12-10', type: 'contribution', financialType: 'owner_contribution', amount: 1000, status: 'recorded' },
  { id: '8', date: '2026-12-10', type: 'withdrawal', financialType: 'personal_withdrawal', amount: 1500, status: 'recorded' },
  { id: '9', date: '2026-12-11', type: 'transfer', financialType: 'internal_transfer', amount: 7000, status: 'recorded' },
]

test('statsForRange expose le split encaissé cash/mobile sans deviner', () => {
  const stats = statsForRange(RANGE_TX, '2026-12-07', '2026-12-13')
  assert.equal(stats.cashCollected, 10000)
  assert.equal(stats.mobileCollected, 4000)
  assert.equal(stats.creditSales, 6000)
  const split = paymentSplit(stats)
  assert.equal(split.total, 20000)
  assert.equal(split.cash.value, 10000)
  assert.equal(split.credit.share, 30)
})

test('statsForRange flux net de trésorerie exclut les transferts internes', () => {
  const stats = statsForRange(RANGE_TX, '2026-12-07', '2026-12-13')
  // Entrées : 10000 + 4000 + 2000 (remboursements) + 1000 (apport) = 17000
  assert.equal(stats.inflowTotal, 17000)
  // Sorties : 3000 (dépenses) + 5000 (stock) + 1500 (retrait) = 9500 ; transfert 7000 neutre
  assert.equal(stats.outflowTotal, 9500)
  assert.equal(stats.netTreasuryDelta, 7500)
  assert.equal(stats.sortiesProfessionnelles, 8000)
})

test('paymentSplit retourne null si une famille manque ou si le split ne couvre pas les ventes (jamais de répartition inventée)', () => {
  assert.equal(paymentSplit({ cashCollected: 1000 }), null)
  assert.equal(paymentSplit({}), null)
  assert.equal(paymentSplit(null), null)
  // Vente de famille inconnue : salesRecorded (20000) > cash+mobile+crédit (15000) → masqué.
  assert.equal(
    paymentSplit({ cashCollected: 10000, mobileCollected: 0, creditSales: 5000, salesRecorded: 25000 }),
    null,
  )
})

test('statsForRange : frais Mobile Money hors dépenses courantes, toujours dans les sorties', () => {
  const rows = [
    { id: '1', date: '2026-12-07', type: 'expense', financialType: 'expense', category: 'frais_mobile_money', amount: 500, status: 'recorded' },
    { id: '2', date: '2026-12-07', type: 'expense', financialType: 'expense', category: 'Transport', amount: 3000, status: 'recorded' },
    { id: '3', date: '2026-12-07', type: 'expense', financialType: 'expense', category: 'remboursement_sortant', amount: 700, status: 'recorded' },
  ]
  const stats = statsForRange(rows, '2026-12-07', '2026-12-13')
  assert.equal(stats.expenses, 4200)
  assert.equal(stats.mobileMoneyFees, 500)
  assert.equal(stats.outgoingRefunds, 700)
  assert.equal(stats.operatingExpenses, 3000)
  assert.equal(stats.outflowTotal, 4200)
})

test('applyBackendWeeklyTotals recalcule la trésorerie depuis les composantes fusionnées', () => {
  const local = statsForRange(RANGE_TX, '2026-12-07', '2026-12-13')
  const backend = {
    week_start: '2026-12-07',
    week_end: '2026-12-13',
    activity: {
      cash_sales_total: 10000,
      mobile_money_sales_total: 4000,
      credit_sales_total: 6000,
      expense_total: 3000,
      mobile_money_fee_total: 500,
      accepted_returns: 0,
      stock_purchase_total: 5000,
      supplier_payment_total: 0,
      personal_withdrawal_total: 1500,
      owner_contribution_total: 1000,
      repayments_total: 2000,
      // Champs trésorerie volontairement incohérents : ils ne doivent jamais primer.
      inflow_total: 1,
      outflow_total: 999999,
      net_treasury_delta: -1,
    },
  }
  const merged = applyBackendWeeklyTotals(local, backend, { start: '2026-12-07', end: '2026-12-13' })
  assert.equal(merged.inflowTotal, 17000)
  assert.equal(merged.outflowTotal, 10000)
  assert.equal(merged.netTreasuryDelta, 7000)
  assert.equal(merged.sortiesProfessionnelles, 8500)
})

test('dailySeriesForRange et bestSalesDay signent les reversals', () => {
  const rows = [
    { id: '1', date: '2026-12-07', type: 'sale', amount: 10000, status: 'recorded' },
    { id: '2', date: '2026-12-07', type: 'sale', amount: 10000, status: 'recorded', reversalOfId: '1' },
    { id: '3', date: '2026-12-08', type: 'sale', amount: 3000, status: 'recorded' },
  ]
  const series = dailySeriesForRange(rows, '2026-12-07', '2026-12-08')
  assert.equal(series[0].sales, 0)
  assert.equal(series[1].sales, 3000)
  assert.deepEqual(bestSalesDay(rows, '2026-12-07', '2026-12-08'), { iso: '2026-12-08', amount: 3000 })
  assert.equal(bestSalesDay([rows[1]], '2026-12-07', '2026-12-07'), null)
})

/* ---------------- Comptes par opérateur ---------------- */

test('accountBreakdown live : opérateurs nommés seulement, reste en Mobile Money générique', () => {
  const accounts = [
    { accountType: 'cash', name: 'Caisse cash', theoreticalBalance: 50000 },
    { accountType: 'mobile_money', name: 'Flooz', provider: 'moov', theoreticalBalance: 12000 },
    { accountType: 'mobile_money', name: 'Mobile Money', provider: 'mobile_money', theoreticalBalance: 8000 },
  ]
  const b = accountBreakdown(accounts, null)
  assert.deepEqual(b.cash, { available: true, value: 50000 })
  assert.deepEqual(b.flooz, { available: true, value: 12000 })
  assert.deepEqual(b.tmoney, { available: false, value: null })
  assert.deepEqual(b.orange, { available: false, value: null })
  assert.deepEqual(b.otherMobile, { available: true, value: 8000 })
  assert.deepEqual(b.mobileMoney, { available: true, value: 20000 })
})

test('accountBreakdown sans compte ne fabrique aucun zéro ; solde réel nul conservé', () => {
  const empty = accountBreakdown([], null)
  assert.equal(empty.cash.available, false)
  assert.equal(empty.cash.value, null)
  const zero = accountBreakdown([{ accountType: 'cash', name: 'Caisse', theoreticalBalance: 0 }], null)
  assert.deepEqual(zero.cash, { available: true, value: 0 })
})

test('accountBreakdown démo utilise les soldes d’amorçage par opérateur', () => {
  const b = accountBreakdown([], { cash: 61000, tmoney: 34000, flooz: 18500 })
  assert.deepEqual(b.flooz, { available: true, value: 18500 })
  assert.deepEqual(b.tmoney, { available: true, value: 34000 })
  assert.deepEqual(b.mobileMoney, { available: true, value: 52500 })
  assert.equal(b.orange.available, false)
})

/* ---------------- Stock et recouvrement ---------------- */

test('stockValue somme au prix d’achat seulement si inventaire complet', () => {
  const ok = stockValue([
    { trackStock: true, purchasePrice: 1000, quantity: 3 },
    { trackStock: true, purchasePrice: 500, quantity: 2 },
    { trackStock: false, purchasePrice: null, quantity: null },
  ])
  assert.deepEqual(ok, { available: true, value: 4000, incomplete: false, trackedCount: 2, pricedCount: 2 })

  const incomplete = stockValue([
    { trackStock: true, purchasePrice: 1000, quantity: 3 },
    { trackStock: true, purchasePrice: null, quantity: 1 },
  ])
  assert.equal(incomplete.available, false)
  assert.equal(incomplete.value, null)
  assert.equal(incomplete.incomplete, true)

  assert.equal(stockValue([]).available, false)
  assert.equal(stockValue([]).value, null)

  // Produit suivi mais inactif : exclu de l'inventaire valorisé.
  const withInactive = stockValue([
    { trackStock: true, isActive: true, purchasePrice: 1000, quantity: 2 },
    { trackStock: true, isActive: false, purchasePrice: null, quantity: null },
  ])
  assert.deepEqual(withInactive, { available: true, value: 2000, incomplete: false, trackedCount: 1, pricedCount: 1 })
})

test('recoveryRate calcule remboursé/accordé sur les créances échues et refuse les incohérences', () => {
  const r = recoveryRate(
    [
      { originalAmount: 10000, balance: 4000, dueDate: '2026-12-01' },
      { originalAmount: 5000, balance: 0, dueDate: '2026-11-15' },
      { originalAmount: 9000, balance: 9000, dueDate: '2027-01-01' },
    ],
    '2026-12-13',
  )
  assert.equal(r.paid, 11000)
  assert.equal(r.original, 15000)
  assert.ok(Math.abs(r.rate - (11000 / 15000) * 100) < 1e-9)
  assert.equal(recoveryRate([{ originalAmount: 1000, balance: 2000, dueDate: '2026-12-01' }], '2026-12-13'), null)
  assert.equal(recoveryRate([], '2026-12-13'), null)
  assert.equal(recoveryRate([{ originalAmount: 1000, balance: 0, dueDate: '2027-01-01' }], '2026-12-13'), null)
})

/* ---------------- Assistant financier ---------------- */

const BASE_STATS = {
  count: 12,
  sales: 50000,
  sales_net: 50000,
  expenses: 10000,
  creditSales: 0,
  cashCollected: 50000,
  mobileCollected: 0,
  salesRecorded: 50000,
}
const BASE_CREDITS = { total: 0, count: 0, overdueTotal: 0, overdueCount: 0 }

test('insights : résumé factuel sans anomalie inventée quand tout est plat', () => {
  const out = buildAssistantInsights({
    periodLabel: 'cette semaine',
    stats: BASE_STATS,
    previousStats: { ...BASE_STATS },
    credits: BASE_CREDITS,
  })
  assert.match(out.summary, /chiffre d'affaires net/)
  assert.deepEqual(out.attention, [])
  assert.deepEqual(out.recommendations, [])
  assert.equal(out.comparisons.sales.pct, 0)
})

test('insights : crédits en retard génèrent attention + recommandation liées', () => {
  const out = buildAssistantInsights({
    periodLabel: 'cette semaine',
    stats: BASE_STATS,
    previousStats: BASE_STATS,
    credits: { total: 30000, count: 2, overdueTotal: 12000, overdueCount: 1 },
  })
  assert.equal(out.attention.length, 1)
  assert.equal(out.attention[0].target, '/credits')
  assert.match(out.attention[0].text, /12\s000/)
  assert.equal(out.recommendations[0].target, '/credits')
})

test('insights : hausse des dépenses >= 25 % signalée, 24 % non', () => {
  const spike = buildAssistantInsights({
    periodLabel: 'cette semaine',
    stats: { ...BASE_STATS, expenses: 13000 },
    previousStats: { ...BASE_STATS, expenses: 10000 },
    credits: BASE_CREDITS,
  })
  assert.ok(spike.attention.some((a) => a.title.includes('Dépenses en hausse')))

  const flat = buildAssistantInsights({
    periodLabel: 'cette semaine',
    stats: { ...BASE_STATS, expenses: 12400 },
    previousStats: { ...BASE_STATS, expenses: 10000 },
    credits: BASE_CREDITS,
  })
  assert.ok(!flat.attention.some((a) => a.title.includes('Dépenses en hausse')))
})

test('insights : référence nulle n’invente aucun pourcentage d’alerte', () => {
  const out = buildAssistantInsights({
    periodLabel: 'cette semaine',
    stats: { ...BASE_STATS, sales_net: 0, sales: 0, expenses: 5000 },
    previousStats: { ...BASE_STATS, sales_net: 0, sales: 0, expenses: 0 },
    credits: BASE_CREDITS,
  })
  assert.equal(out.comparisons.sales.pct, null)
  assert.equal(out.comparisons.expenses.pct, null)
  assert.ok(!out.attention.some((a) => a.title.includes('en baisse')))
})

test('insights : part à crédit dominante distinguée de la trésorerie', () => {
  const out = buildAssistantInsights({
    periodLabel: 'cette semaine',
    stats: { ...BASE_STATS, sales_net: 60000, sales: 60000, creditSales: 40000, salesRecorded: 60000, cashCollected: 20000 },
    previousStats: null,
    credits: { total: 40000, count: 1, overdueTotal: 0, overdueCount: 0 },
  })
  assert.ok(out.attention.some((a) => a.title.includes('à crédit')))
  assert.match(out.summary, /pas encore encaissés/)
})

test('insights : totaux archivés sans compteur ne sont pas résumés comme vide', () => {
  const out = buildAssistantInsights({
    periodLabel: 'la semaine dernière',
    stats: { count: null, sales_net: 40000, sales: 40000, expenses: 9000, creditSales: 0 },
    previousStats: null,
    credits: BASE_CREDITS,
  })
  assert.doesNotMatch(out.summary, /Aucune opération/)
  assert.match(out.summary, /40000|40 000|40 000/)
})

test('insights : en mode partiel, aucune alerte de variation malgré des écarts au-delà des seuils', () => {
  const out = buildAssistantInsights({
    periodLabel: 'cette semaine',
    stats: { ...BASE_STATS, sales_net: 6000, sales: 6000, expenses: 20000 },
    previousStats: { ...BASE_STATS, sales_net: 10000, sales: 10000, expenses: 10000 },
    credits: BASE_CREDITS,
    partial: true,
  })
  // Écarts réels : CA -40 %, dépenses +100 % — mais lecture partielle : pas d'alerte de variation.
  assert.ok(!out.attention.some((a) => a.title.includes('en hausse')))
  assert.ok(!out.attention.some((a) => a.title.includes('en baisse')))
  assert.ok(out.attention.some((a) => a.title.includes('Données partielles')))
})

test('insights : baisse CA au seuil -25 % signalée, en dessous non', () => {
  const drop = buildAssistantInsights({
    periodLabel: 'cette semaine',
    stats: { ...BASE_STATS, sales_net: 7000, sales: 7000 },
    previousStats: { ...BASE_STATS, sales_net: 10000, sales: 10000 },
    credits: BASE_CREDITS,
  })
  assert.ok(drop.attention.some((a) => a.title.includes('en baisse')))

  const mild = buildAssistantInsights({
    periodLabel: 'cette semaine',
    stats: { ...BASE_STATS, sales_net: 8000, sales: 8000 },
    previousStats: { ...BASE_STATS, sales_net: 10000, sales: 10000 },
    credits: BASE_CREDITS,
  })
  assert.ok(!mild.attention.some((a) => a.title.includes('en baisse')))
})

test('resolvePeriod custom : 366 jours acceptés, 367 rejetés', () => {
  const ok = resolvePeriod('custom', {
    today: '2026-12-31',
    custom: { start: '2026-01-01', end: '2026-12-31' },
  })
  assert.equal(ok.invalid, false)
  const tooLong = resolvePeriod('custom', {
    today: '2027-01-02',
    custom: { start: '2026-01-01', end: '2027-01-02' },
  })
  assert.equal(tooLong.invalid, true)
})

test('insights : période vide et données partielles explicites, jamais de zéro déguisé', () => {
  const out = buildAssistantInsights({
    periodLabel: 'aujourd’hui',
    stats: { count: 0, sales_net: 0, sales: 0, expenses: 0, creditSales: 0 },
    previousStats: null,
    credits: BASE_CREDITS,
    partial: true,
  })
  assert.match(out.summary, /Aucune opération/)
  assert.ok(out.attention.some((a) => a.title.includes('Données partielles')))
})
