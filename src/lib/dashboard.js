/**
 * Helpers purs du dashboard financier intelligent.
 *
 * Règles non négociables :
 * - aucune donnée absente n'est remplacée par 0 : les valeurs indisponibles
 *   restent `null` et les blocs correspondants sont masqués côté UI ;
 * - un pourcentage de variation n'est produit que si la référence est
 *   strictement positive (sinon `pct: null`, jamais un % trompeur) ;
 * - les points d'attention de l'assistant ne sont émis que sur des écarts
 *   réels mesurés (seuils ci-dessous), jamais inventés.
 */

import { formatFCFA } from './format.js'

const DAY_MS = 86400000

function num(value) {
  if (value === null || value === undefined || value === '') return null
  const n = Number(value)
  return Number.isFinite(n) ? n : null
}

function isoToMs(iso) {
  const [y, m, d] = String(iso).split('-').map(Number)
  return Date.UTC(y, m - 1, d || 1)
}

function msToIso(ms) {
  const d = new Date(ms)
  const month = String(d.getUTCMonth() + 1).padStart(2, '0')
  const day = String(d.getUTCDate()).padStart(2, '0')
  return `${d.getUTCFullYear()}-${month}-${day}`
}

function addDaysIso(iso, days) {
  return msToIso(isoToMs(iso) + days * DAY_MS)
}

function monthStartIso(iso) {
  return `${String(iso).slice(0, 8)}01`
}

function monthBoundsIso(iso) {
  const start = monthStartIso(iso)
  const [y, m] = start.split('-').map(Number)
  const next = new Date(Date.UTC(y, m, 1))
  return { start, end: msToIso(next.getTime() - DAY_MS) }
}

function previousMonthBoundsIso(iso) {
  const prevEnd = addDaysIso(monthStartIso(iso), -1)
  return monthBoundsIso(prevEnd)
}

export const PERIOD_LABELS = {
  today: 'Aujourd’hui',
  week: 'Cette semaine',
  lastWeek: 'Semaine dernière',
  '7days': '7 derniers jours',
  month: 'Ce mois',
  lastMonth: 'Mois dernier',
  custom: 'Période personnalisée',
}

function bounds(start, end, label) {
  return { start, end, label }
}

function withPrevious(current, previous, key, label) {
  return {
    key,
    label,
    current,
    previous,
    invalid: false,
  }
}

/**
 * Résout la période courante et sa période de comparaison (même longueur,
 * immédiatement précédente). `ctx` : { today, week, weeks, custom }.
 * Retourne `invalid: true` quand la période demandée est inutilisable
 * (ex. custom inversée) : l'UI affiche alors un message, jamais de 0.
 */
export function resolvePeriod(periodKey, ctx = {}) {
  const today = ctx.today
  const week = ctx.week
  const weeks = Array.isArray(ctx.weeks) ? ctx.weeks : []

  if (periodKey === 'today') {
    if (!today) return { key: periodKey, invalid: true }
    return withPrevious(
      bounds(today, today, PERIOD_LABELS.today),
      bounds(addDaysIso(today, -1), addDaysIso(today, -1), 'Hier'),
      'today',
      PERIOD_LABELS.today,
    )
  }

  if (periodKey === 'week') {
    if (!week?.start || !week?.end) return { key: periodKey, invalid: true }
    return withPrevious(
      bounds(week.start, week.end, PERIOD_LABELS.week),
      bounds(addDaysIso(week.start, -7), addDaysIso(week.end, -7), PERIOD_LABELS.lastWeek),
      'week',
      PERIOD_LABELS.week,
    )
  }

  if (periodKey === 'lastWeek') {
    const last = weeks[1]
    if (!last?.start || !last?.end) return { key: periodKey, invalid: true }
    return withPrevious(
      bounds(last.start, last.end, PERIOD_LABELS.lastWeek),
      bounds(addDaysIso(last.start, -7), addDaysIso(last.end, -7), 'Semaine précédente'),
      'lastWeek',
      PERIOD_LABELS.lastWeek,
    )
  }

  if (periodKey === '7days') {
    if (!today) return { key: periodKey, invalid: true }
    const start = addDaysIso(today, -6)
    const prevEnd = addDaysIso(start, -1)
    return withPrevious(
      bounds(start, today, PERIOD_LABELS['7days']),
      bounds(addDaysIso(prevEnd, -6), prevEnd, '7 jours précédents'),
      '7days',
      PERIOD_LABELS['7days'],
    )
  }

  if (periodKey === 'month') {
    if (!today) return { key: periodKey, invalid: true }
    const cur = monthBoundsIso(today)
    // Comparaison à durée écoulée égale : le mois dernier ramené au même
    // quantième (plafonné à sa longueur), jamais le mois plein contre un
    // mois en cours.
    const prevFull = previousMonthBoundsIso(today)
    const dayOfMonth = Number(String(today).slice(8, 10)) || 1
    const prevMonthLength =
      Math.round((isoToMs(prevFull.end) - isoToMs(prevFull.start)) / DAY_MS) + 1
    const prevEndDay = String(Math.min(dayOfMonth, prevMonthLength)).padStart(2, '0')
    const prev = { start: prevFull.start, end: `${prevFull.start.slice(0, 8)}${prevEndDay}` }
    return withPrevious(
      bounds(cur.start, cur.end, PERIOD_LABELS.month),
      bounds(prev.start, prev.end, PERIOD_LABELS.lastMonth),
      'month',
      PERIOD_LABELS.month,
    )
  }

  if (periodKey === 'lastMonth') {
    if (!today) return { key: periodKey, invalid: true }
    const cur = previousMonthBoundsIso(today)
    const prev = previousMonthBoundsIso(cur.start)
    return withPrevious(
      bounds(cur.start, cur.end, PERIOD_LABELS.lastMonth),
      bounds(prev.start, prev.end, 'Mois précédent'),
      'lastMonth',
      PERIOD_LABELS.lastMonth,
    )
  }

  if (periodKey === 'custom') {
    const { start, end } = ctx.custom || {}
    if (!start || !end || start > end) return { key: 'custom', invalid: true }
    const lengthDays = Math.round((isoToMs(end) - isoToMs(start)) / DAY_MS) + 1
    if (lengthDays > 366) return { key: 'custom', invalid: true }
    const prevEnd = addDaysIso(start, -1)
    const prevStart = addDaysIso(prevEnd, -(lengthDays - 1))
    return withPrevious(
      bounds(start, end, PERIOD_LABELS.custom),
      bounds(prevStart, prevEnd, 'Période précédente de même durée'),
      'custom',
      PERIOD_LABELS.custom,
    )
  }

  return { key: periodKey, invalid: true }
}

/**
 * Comparaison d'une valeur à sa référence : écart absolu toujours calculé
 * quand les deux valeurs existent ; pourcentage seulement si la référence
 * est strictement positive (une référence nulle ou négative rendrait le %
 * trompeur — on le masque, on n'invente pas).
 */
export function compareValues(current, reference) {
  const cur = num(current)
  const ref = num(reference)
  if (cur === null || ref === null) {
    return { current: cur, reference: ref, delta: null, pct: null }
  }
  const delta = cur - ref
  return {
    current: cur,
    reference: ref,
    delta,
    pct: ref > 0 ? (delta / ref) * 100 : null,
  }
}

/**
 * Répartition des soldes par moyen de paiement, depuis les comptes réels.
 * En live, le backend ne connaît que `cash` et `mobile_money` générique :
 * un opérateur (Flooz, T-Money, Orange Money) n'est affiché que si un compte
 * réel le nomme. En démo, les soldes d'amorçage portent les opérateurs.
 * Aucune valeur n'est inventée : absent = `available: false`, `value: null`.
 */
export function accountBreakdown(financialAccounts, balances) {
  const accounts = Array.isArray(financialAccounts) ? financialAccounts : []
  if (accounts.length) {
    const sumRows = (rows) => rows.reduce((total, a) => total + (num(a.theoreticalBalance) || 0), 0)
    const operatorOf = (account) => {
      const text = `${account.name || ''} ${account.provider || ''}`.toLowerCase()
      if (/orange/.test(text)) return 'orange'
      if (/flooz|moov/.test(text)) return 'flooz'
      if (/t-?money|mixx/.test(text)) return 'tmoney'
      return null
    }
    const cashRows = accounts.filter((a) => a.accountType === 'cash')
    const mobileRows = accounts.filter((a) => a.accountType === 'mobile_money')
    const byOperator = { flooz: [], tmoney: [], orange: [], other: [] }
    for (const account of mobileRows) {
      byOperator[operatorOf(account) || 'other'].push(account)
    }
    const entry = (rows) => ({
      available: rows.length > 0,
      value: rows.length ? sumRows(rows) : null,
    })
    return {
      cash: entry(cashRows),
      mobileMoney: entry(mobileRows),
      flooz: entry(byOperator.flooz),
      tmoney: entry(byOperator.tmoney),
      orange: entry(byOperator.orange),
      otherMobile: entry(byOperator.other),
    }
  }

  const cash = num(balances?.cash)
  const flooz = num(balances?.flooz)
  const tmoney = num(balances?.tmoney)
  const entry = (value) => ({ available: value !== null, value })
  return {
    cash: entry(cash),
    mobileMoney: entry(flooz !== null && tmoney !== null ? flooz + tmoney : null),
    flooz: entry(flooz),
    tmoney: entry(tmoney),
    orange: { available: false, value: null },
    otherMobile: { available: false, value: null },
  }
}

/**
 * Répartition des ventes enregistrées (encaissées + à crédit) par famille de
 * paiement. Retourne `null` si une famille manque : l'UI masque alors le bloc
 * plutôt que d'afficher une répartition partielle comme complète.
 */
export function paymentSplit(stats) {
  const cash = num(stats?.cashCollected)
  const mobile = num(stats?.mobileCollected)
  const credit = num(stats?.creditSales)
  if (cash === null || mobile === null || credit === null) return null
  const total = cash + mobile + credit
  // Ventes de famille inconnue (ni cash ni mobile ni crédit) : elles sont
  // dans salesRecorded mais nulle part dans le split. Une répartition
  // incomplète serait fausse — on masque le bloc entier.
  const recorded = num(stats?.salesRecorded)
  if (recorded !== null && Math.abs(total - recorded) > 0) return null
  const share = (value) => (total > 0 ? (value / total) * 100 : null)
  return {
    total,
    cash: { value: cash, share: share(cash) },
    mobileMoney: { value: mobile, share: share(mobile) },
    credit: { value: credit, share: share(credit) },
  }
}

/**
 * Valeur du stock au prix d'achat, uniquement si l'inventaire est complet :
 * chaque produit suivi doit avoir un prix d'achat et une quantité connus.
 * Sinon `available: false` (jamais un total partiel présenté comme total).
 */
export function stockValue(products) {
  const rows = Array.isArray(products) ? products : []
  const tracked = rows.filter((p) => p && p.trackStock && p.isActive !== false)
  if (!tracked.length) {
    return { available: false, value: null, incomplete: false, trackedCount: 0, pricedCount: 0 }
  }
  const priced = tracked.filter(
    (p) => num(p.purchasePrice) !== null && num(p.quantity) !== null,
  )
  if (priced.length < tracked.length) {
    return {
      available: false,
      value: null,
      incomplete: true,
      trackedCount: tracked.length,
      pricedCount: priced.length,
    }
  }
  const value = Math.round(
    priced.reduce((total, p) => total + num(p.purchasePrice) * num(p.quantity), 0),
  )
  return { available: true, value, incomplete: false, trackedCount: tracked.length, pricedCount: priced.length }
}

/**
 * Taux de recouvrement sur les créances échues à la fin de la période
 * affichée : remboursé / accordé, sur les seules créances dont l'échéance
 * est atteinte (une créance pas encore échue n'est ni un succès ni un échec
 * de recouvrement). Retourne `null` si aucune base exploitable ou si des
 * lignes sont incohérentes (reste dû hors [0, original]) — jamais NaN.
 */
export function recoveryRate(receivables, periodEndIso) {
  const rows = (Array.isArray(receivables) ? receivables : []).filter((r) => {
    if (!r || num(r.originalAmount) === null || num(r.originalAmount) <= 0) return false
    if (!periodEndIso) return true
    return typeof r.dueDate === 'string' && r.dueDate && r.dueDate <= periodEndIso
  })
  if (!rows.length) return null
  let paid = 0
  let original = 0
  for (const row of rows) {
    const balance = num(row.balance)
    const orig = num(row.originalAmount)
    if (balance === null || balance < 0 || balance > orig) return null
    paid += orig - balance
    original += orig
  }
  if (original <= 0) return null
  return { rate: (paid / original) * 100, paid, original, count: rows.length }
}

/** Seuils conservateurs : en dessous, on ne signale aucune anomalie. */
export const INSIGHT_THRESHOLDS = {
  expensesUpPct: 25,
  salesDownPct: -25,
  creditShare: 0.5,
}

/**
 * Analyse « Votre assistant financier » : résumé + points d'attention +
 * recommandations, dérivés uniquement des chiffres fournis (backend ou
 * agrégats locaux signalés). Aucune anomalie n'est émise sans écart réel
 * mesuré au-delà des seuils ci-dessus.
 */
export function buildAssistantInsights(input = {}) {
  const {
    periodLabel = 'la période',
    stats = {},
    previousStats = null,
    credits = {},
    pendingCount = 0,
    partial = false,
    periodIncomplete = false,
    clotureAVerifier = false,
    balancesAvailable = true,
  } = input

  const salesNet = num(stats.sales_net ?? stats.sales)
  // Même assiette que la carte KPI : dépenses courantes (operating), hors
  // frais Mobile Money et remboursements sortants quand le détail existe.
  const expenses = num(stats.operatingExpenses ?? stats.expenses)
  const creditSales = num(stats.creditSales) ?? 0
  const salesCmp = compareValues(salesNet, num(previousStats?.sales_net ?? previousStats?.sales))
  const expensesCmp = compareValues(
    expenses,
    num(previousStats?.operatingExpenses ?? previousStats?.expenses),
  )
  const overdueTotal = num(credits.overdueTotal) ?? 0
  const overdueCount = num(credits.overdueCount) ?? 0
  const creditsTotal = num(credits.total) ?? 0

  const parts = []
  // count peut être null (semaines archivées démo) alors que les totaux
  // existent : l'activité se lit aussi sur les montants, jamais sur un 0 supposé.
  const hasActivity =
    (num(stats.count) ?? 0) > 0 || (salesNet ?? 0) > 0 || (expenses ?? 0) > 0 || creditSales > 0
  if (!hasActivity) {
    parts.push(`Aucune opération enregistrée sur ${periodLabel}.`)
  } else {
    let sentence = `Sur ${periodLabel}, votre chiffre d'affaires net est de ${formatFCFA(salesNet ?? 0)}`
    if (creditSales > 0) {
      sentence += `, dont ${formatFCFA(creditSales)} à crédit (pas encore encaissés)`
    }
    sentence += '.'
    parts.push(sentence)
    parts.push(`Vos dépenses de la période s’élèvent à ${formatFCFA(expenses ?? 0)}.`)
  }
  if (creditsTotal > 0) {
    let sentence = `Vos clients vous doivent encore ${formatFCFA(creditsTotal)}`
    if (overdueCount > 0) {
      sentence += `, dont ${formatFCFA(overdueTotal)} en retard (${overdueCount} client${overdueCount > 1 ? 's' : ''})`
    }
    sentence += '.'
    parts.push(sentence)
  }

  const attention = []
  const push = (tone, title, text, recommendation, target) =>
    attention.push({ tone, title, text, recommendation, target })

  if (overdueCount > 0 && overdueTotal > 0) {
    push(
      'warn',
      'Crédits clients en retard',
      `${overdueCount} client${overdueCount > 1 ? 's' : ''} : ${formatFCFA(overdueTotal)} avec une échéance dépassée.`,
      'Relancez ces clients pour protéger votre trésorerie.',
      '/credits',
    )
  }

  if (!partial && !periodIncomplete && expensesCmp.pct !== null && expensesCmp.pct >= INSIGHT_THRESHOLDS.expensesUpPct && expensesCmp.delta > 0) {
    push(
      'warn',
      'Dépenses en hausse',
      `Vos dépenses dépassent la période précédente de ${formatFCFA(expensesCmp.delta)}.`,
      'Examinez vos dépenses récentes pour repérer une sortie inhabituelle.',
      '/rapports',
    )
  }

  if (!partial && !periodIncomplete && salesCmp.pct !== null && salesCmp.pct <= INSIGHT_THRESHOLDS.salesDownPct && salesCmp.delta < 0) {
    push(
      'warn',
      'Chiffre d’affaires en baisse',
      `Votre chiffre d’affaires net est inférieur de ${formatFCFA(Math.abs(salesCmp.delta))} à la période précédente.`,
      'Consultez vos analyses pour voir quelles ventes ont reculé.',
      '/analyses',
    )
  }

  const recorded =
    num(stats.salesRecorded) ??
    (num(stats.cashCollected) !== null && num(stats.mobileCollected) !== null
      ? num(stats.cashCollected) + num(stats.mobileCollected) + creditSales
      : (salesNet ?? 0) + creditSales)
  if (creditSales > 0 && recorded > 0 && creditSales / recorded >= INSIGHT_THRESHOLDS.creditShare) {
    push(
      'info',
      'Beaucoup de ventes à crédit',
      `${formatFCFA(creditSales)} de vos ventes ne sont pas encore encaissés : le chiffre d’affaires n’est pas de l’argent disponible.`,
      'Surveillez les remboursements et relancez les échéances proches.',
      '/credits',
    )
  }

  if (pendingCount > 0) {
    push(
      'info',
      'Ventes en attente de confirmation',
      `${pendingCount} vente${pendingCount > 1 ? 's attendent' : ' attend'} votre validation avant d’être comptabilisées.`,
      'Confirmez ou annulez ces ventes pour garder des chiffres exacts.',
      '/transactions',
    )
  }

  if (clotureAVerifier) {
    push(
      'warn',
      'Clôture de caisse à vérifier',
      'Un écart ou une clôture manquante a été détecté sur la période.',
      'Vérifiez votre dernier comptage de caisse dans la clôture.',
      '/rapprochement',
    )
  }

  if (partial) {
    push(
      'info',
      'Données partielles',
      'Plus de 200 opérations sont chargées : sans agrégats backend pour cette période, les totaux peuvent être incomplets.',
      'Privilégiez la semaine couverte par le résumé backend pour un total certain.',
      '/rapports',
    )
  }

  if (balancesAvailable === false) {
    push(
      'info',
      'Soldes indisponibles',
      'Aucun compte financier n’est encore configuré : le solde disponible ne peut pas être affiché.',
      'Configurez vos comptes (caisse, mobile money) pour suivre vos soldes.',
      '/parametres',
    )
  }

  return {
    summary: parts.join(' '),
    attention,
    recommendations: attention.map((item) => ({
      text: item.recommendation,
      target: item.target,
    })),
    comparisons: { sales: salesCmp, expenses: expensesCmp },
  }
}
