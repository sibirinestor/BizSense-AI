import { useEffect, useState } from 'react'
import { Icon } from '../components/Icon.jsx'
import { MoneyChart } from '../components/MoneyChart.jsx'
import ShopPhoto from '../components/ShopPhoto.jsx'
import { PageHeader, Segmented, Skeleton, Stat } from '../components/ui.jsx'
import { ArchivedBanner, ArchivedState } from '../components/Archived.jsx'
import { useUI } from '../components/modals.jsx'
import { useRouter } from '../lib/router.jsx'
import { MOBILE_MONEY_SHORT } from '../lib/mobileMoney.js'
import {
  availableBalance,
  creditsStats,
  useStore,
  weekStats,
} from '../lib/store.jsx'
import {
  addDays,
  dailySeriesForRange,
  isoDate,
  statsForRange,
} from '../lib/metrics.js'
import {
  accountBreakdown,
  buildAssistantInsights,
  compareValues,
  paymentSplit,
  recoveryRate,
  resolvePeriod,
  stockValue,
} from '../lib/dashboard.js'
import { formatDateShort, formatFCFA, formatNumber, formatPercent, formatRange, formatRangeCompact, formatSigned } from '../lib/format.js'

const OP_ICONS = {
  sale: 'plus',
  repayment: 'plus',
  expense: 'arrowUpRight',
  credit: 'users',
  transfer: 'arrowRight',
  adjustment: 'reconcile',
}

const METHOD_SHORT = {
  cash: 'Espèces',
  momo: MOBILE_MONEY_SHORT,
  tmoney: 'T-Money / Mixx by Yas',
  flooz: 'Flooz (Moov Money)',
}

function formatKnownNumber(value) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return '·'
  return formatNumber(value)
}

const DAY_BUCKETS = [
  { key: 'matin', label: 'Mat.', from: 0, to: 12 },
  { key: 'apres-midi', label: 'Apr.', from: 12, to: 18 },
  { key: 'soir', label: 'Soir', from: 18, to: 24 },
]

function daySeries(transactions, iso) {
  const amountOf = (tx) => (tx.reversalOfId ? -1 : 1) * (Number(tx.amount) || 0)
  const inLedger = (tx) => tx.status === undefined || tx.status === 'recorded' || tx.status === 'corrected'
  return DAY_BUCKETS.map((bucket) => {
    const rows = transactions.filter((tx) => {
      if (!inLedger(tx) || tx.date !== iso) return false
      const hour = Number.parseInt(String(tx.time || '0').slice(0, 2), 10) || 0
      return hour >= bucket.from && hour < bucket.to
    })
    return {
      iso: `${iso}-${bucket.key}`,
      letter: bucket.label,
      sales: rows
        .filter((tx) => tx.type === 'sale' || tx.type === 'credit')
        .reduce((sum, tx) => sum + amountOf(tx), 0),
      expenses: rows
        .filter((tx) => tx.type === 'expense')
        .reduce((sum, tx) => sum + amountOf(tx), 0),
    }
  })
}

export default function Overview() {
  const store = useStore()
  const {
    business,
    user,
    balances,
    transactions,
    week,
    weeks,
    isCurrentWeek,
    dispatch,
    isLive,
    financialAccounts,
    pendingSales,
    confirmSale,
    cancelSale,
    dataStatus,
    dataError,
    financeError,
    transactionsPartial,
    fetchWeeklySummary,
    refresh,
    notify,
    weeklySummary,
    products,
    creditsAll,
  } = store
  const initialTodayIso = isLive ? isoDate(new Date()) : weeks[0]?.end || week.end
  const [period, setPeriod] = useState('week')
  const defaultCustomStart = `${initialTodayIso.slice(0, 8)}01`
  const [customStart, setCustomStart] = useState(defaultCustomStart)
  const [customEnd, setCustomEnd] = useState(initialTodayIso)
  const [appliedCustom, setAppliedCustom] = useState({
    start: defaultCustomStart,
    end: initialTodayIso,
  })
  const [customOpen, setCustomOpen] = useState(false)
  const [customError, setCustomError] = useState(false)

  // L6-4 : les totaux monétaires de la semaine affichée viennent du résumé
  // backend quand il est disponible (repli local signalé si tronqué).
  useEffect(() => {
    if (!isLive) return undefined
    let cancelled = false
    fetchWeeklySummary(week.start).catch(() => {
      if (cancelled) return
    })
    return () => {
      cancelled = true
    }
  }, [isLive, fetchWeeklySummary, week.start])

  const credits = creditsStats(store)
  const { navigate } = useRouter()
  const { openAddTransaction } = useUI()
  const [acting, setActing] = useState(null)

  const todayIso = initialTodayIso
  const isLastWeekSelected = Boolean(weeks[1] && week.key === weeks[1].key)
  const usesWeekFlow = period === 'week'
  const resolved = resolvePeriod(usesWeekFlow && isLastWeekSelected ? 'lastWeek' : period, {
    today: todayIso,
    week,
    weeks,
    custom: appliedCustom,
  })
  const resolvedCurrent =
    resolved && !resolved.invalid && resolved.current
      ? resolved.current
      : { start: week.start, end: week.end, label: week.label }
  const resolvedPrevious =
    resolved && !resolved.invalid && resolved.previous
      ? resolved.previous
      : { start: addDays(week.start, -7), end: addDays(week.end, -7), label: 'Semaine dernière' }
  const rangeStart = resolvedCurrent.start
  const rangeEnd = resolvedCurrent.end
  const previousLabel = resolvedPrevious.label || 'Période précédente'
  const stats = usesWeekFlow ? weekStats(store) : statsForRange(transactions, rangeStart, rangeEnd)
  const previousFromRange = statsForRange(transactions, resolvedPrevious.start, resolvedPrevious.end)
  // Démo : le registre ne contient que la semaine courante ; la période
  // précédente y est décrite par les totaux archivés de `weeks` (ventes et
  // dépenses uniquement). Sans donnée comparable, previousStats reste vide
  // plutôt que de comparer à un zéro fabriqué.
  let previousStats = previousFromRange
  if (!usesWeekFlow && !isLive && Number(previousFromRange.count || 0) === 0) {
    // Démo : le registre ne couvre que la semaine d'amorçage. Une période
    // précédente hors registre est inconnue, pas un zéro comparable.
    previousStats = {}
  } else if (usesWeekFlow && !isLive && Number(previousFromRange.count || 0) === 0) {
    const weekIndex = weeks.findIndex((entry) => entry.key === week.key)
    const archivedPrevious = weekIndex >= 0 ? weeks[weekIndex + 1] : null
    previousStats =
      archivedPrevious && (archivedPrevious.sales !== undefined || archivedPrevious.expenses !== undefined)
        ? {
            sales: archivedPrevious.sales,
            sales_net: archivedPrevious.sales,
            expenses: archivedPrevious.expenses,
          }
        : {}
  }
  const seriesEnd = period === 'month' && rangeEnd > todayIso ? todayIso : rangeEnd
  const series =
    period === 'today'
      ? daySeries(transactions, todayIso)
      : dailySeriesForRange(transactions, rangeStart, seriesEnd)
  const chartAvailable = isLive || week.current || period !== 'week'
  const chartAccent = series.length
    ? series.reduce((bestIndex, day, index) => (day.sales > series[bestIndex].sales ? index : bestIndex), 0)
    : 0

  // REG-M35 : jamais de prénom fabriqué à partir du repli « Mon commerce ».
  const firstName = user.greetingName || null
  const available = availableBalance(store)
  const latest = transactions.filter((tx) => tx.date >= rangeStart && tx.date <= rangeEnd).slice(0, 3)
  const loading = isLive && dataStatus === 'loading' && !transactions.length
  const shopPlace = [business.neighborhood, business.city]
    .filter((value) => value && value !== 'Non renseigné')
    .join(' · ')

  // Le solde disponible n’est décrit que pour la semaine courante réelle.
  // Pour un jour, les 7 derniers jours ou une semaine passée, on montre le
  // résultat net de la période filtrée, identifié par ses bornes.
  const showAvailable = period === 'week' && isCurrentWeek && (!isLive || financialAccounts.length > 0)
  const headlineLabel = showAvailable ? 'Solde disponible' : 'Flux net de trésorerie'
  const headlineValue = showAvailable ? available : stats.netTreasuryDelta
  const headlineKnown =
    headlineValue !== null &&
    headlineValue !== undefined &&
    Number.isFinite(Number(headlineValue))
  const headlineCaption = showAvailable
    ? 'Caisse et mobile money, hors crédits clients pas encore remboursés'
    : `${formatRange(rangeStart, rangeEnd)} · Argent entré moins argent sorti (transferts internes exclus)`

  async function act(action, sale) {
    setActing(sale.id)
    try {
      await action(sale.id)
      notify('Vente mise à jour', `Vente ${sale.number} traitée.`)
    } catch (error) {
      notify('Action impossible', error.message)
    } finally {
      setActing(null)
    }
  }

  const weekChipLabel = week.current ? 'Cette semaine' : formatRangeCompact(week.start, week.end)
  const isLastWeek = Boolean(weeks[1] && week.key === weeks[1].key)
  const periodOptions = [
    { value: 'today', label: 'Aujourd’hui' },
    { value: 'week', label: weekChipLabel },
    ...(isLastWeek ? [] : [{ value: 'lastWeek', label: 'Semaine dernière' }]),
    { value: '7days', label: '7 jours' },
    { value: 'month', label: 'Ce mois' },
    { value: 'lastMonth', label: 'Mois dernier' },
    { value: 'custom', label: 'Personnalisée' },
  ]

  function selectPeriod(value) {
    if (value === 'custom') {
      // La période ne bascule qu'à « Appliquer » : Annuler ne change rien.
      setCustomStart(appliedCustom.start)
      setCustomEnd(appliedCustom.end)
      setCustomError(false)
      setCustomOpen(true)
      return
    }
    setCustomOpen(false)
    setCustomError(false)
    if (value === 'lastWeek' && weeks[1]) {
      dispatch({ type: 'set-week', payload: weeks[1].key })
      setPeriod('week')
      return
    }
    if (value !== 'week') {
      setPeriod(value)
      return
    }
    // Le chip ressert à revenir de « Semaine dernière » vers la semaine courante.
    if (isLastWeekSelected && weeks[0]) {
      dispatch({ type: 'set-week', payload: weeks[0].key })
    }
    setPeriod('week')
  }

  function applyCustomPeriod() {
    const clampedEnd = customEnd && customEnd > todayIso ? todayIso : customEnd
    if (clampedEnd !== customEnd) setCustomEnd(clampedEnd)
    const check = resolvePeriod('custom', {
      today: todayIso,
      custom: { start: customStart, end: clampedEnd },
    })
    if (check.invalid) {
      setCustomError(true)
      return
    }
    setAppliedCustom({ start: customStart, end: clampedEnd })
    setPeriod('custom')
    setCustomError(false)
    setCustomOpen(false)
  }

  function cancelCustomPeriod() {
    setCustomStart(appliedCustom.start)
    setCustomEnd(appliedCustom.end)
    setCustomError(false)
    setCustomOpen(false)
  }

  const periodEyebrow =
    period === 'today'
      ? 'Aujourd’hui en un coup d’œil'
      : period === 'week'
        ? isCurrentWeek
          ? 'Votre semaine en un coup d’œil'
          : `${week.label} en un coup d’œil`
        : period === '7days'
          ? '7 derniers jours en un coup d’œil'
          : period === 'month'
            ? 'Ce mois en un coup d’œil'
            : period === 'lastMonth'
              ? 'Mois dernier en un coup d’œil'
              : `Période du ${formatRange(rangeStart, rangeEnd)} en un coup d’œil`
  const periodSubtitle =
    period === 'today'
      ? 'Voici les ventes et les dépenses enregistrées aujourd’hui.'
      : period === '7days'
        ? `Voici l’activité des 7 derniers jours de ${business.name}.`
        : period === 'month'
          ? `Voici l’activité de ce mois pour ${business.name}.`
          : period === 'lastMonth'
            ? `Voici l’activité du mois dernier pour ${business.name}.`
          : period === 'custom'
            ? `Voici l’activité de la période du ${formatRange(rangeStart, rangeEnd)} pour ${business.name}.`
            : isCurrentWeek
              ? `Voici comment se porte ${business.name} cette semaine.`
              : `Voici l’activité de ${business.name} du ${formatRange(rangeStart, rangeEnd)}.`
  const assistantPeriodLabel =
    period === 'today'
      ? 'aujourd’hui'
      : period === 'week'
        ? isLastWeek
          ? 'la semaine dernière'
          : isCurrentWeek
            ? 'cette semaine'
            : `la période du ${formatRange(rangeStart, rangeEnd)}`
        : period === '7days'
          ? 'les 7 derniers jours'
          : period === 'month'
            ? 'ce mois'
            : period === 'lastMonth'
              ? 'le mois dernier'
              : 'cette période personnalisée'
  const expensesLabel =
    period === 'today'
      ? 'Dépenses du jour'
      : period === 'week'
        ? 'Dépenses de la semaine'
        : period === '7days'
          ? 'Dépenses · 7 jours'
          : period === 'month'
            ? 'Dépenses du mois'
            : period === 'lastMonth'
              ? 'Dépenses du mois dernier'
              : 'Dépenses de la période'
  const periodFootLabel =
    period === 'today'
      ? 'Aujourd’hui'
      : period === '7days'
        ? '7 derniers jours'
        : period === 'month'
          ? 'Ce mois'
          : period === 'lastMonth'
            ? 'Mois dernier'
            : period === 'custom'
              ? 'Période personnalisée'
              : 'Sur la semaine'

  const salesComparison = compareValues(
    stats.sales_net ?? stats.sales,
    previousStats?.sales_net ?? previousStats?.sales,
  )
  const expensesComparison = compareValues(
    stats.operatingExpenses ?? stats.expenses,
    previousStats?.operatingExpenses ?? previousStats?.expenses,
  )
  const fluxComparison = compareValues(stats.netTreasuryDelta, previousStats?.netTreasuryDelta)
  function comparisonFoot(comparison) {
    if (partialBanner) return 'Comparaison indisponible (données partielles)'
    if (comparison.delta === null) return 'Pas de période précédente comparable'
    const pctPart =
      comparison.pct !== null && period !== 'today' ? ` · ${formatPercent(comparison.pct)}` : ''
    return `${formatSigned(comparison.delta)} vs ${previousLabel}${pctPart}`
  }

  const partialBanner = Boolean(isLive && (period === 'week' ? stats.partial : transactionsPartial))
  const weeklyBoundsMatch =
    Boolean(weeklySummary) &&
    String(weeklySummary.week_start) === week.start &&
    String(weeklySummary.week_end) === week.end &&
    rangeStart === week.start &&
    rangeEnd === week.end
  const clotureAVerifier = Boolean(
    weeklyBoundsMatch &&
      (weeklySummary?.quality?.status !== 'COMPLET' ||
        (Array.isArray(weeklySummary?.account_gaps) &&
          weeklySummary.account_gaps.some((gapRow) => gapRow && gapRow.gap))),
  )
  const assistant = buildAssistantInsights({
    periodLabel: assistantPeriodLabel,
    stats,
    previousStats,
    credits,
    pendingCount: isLive ? pendingSales.length : 0,
    partial: partialBanner,
    periodIncomplete: period === 'today',
    clotureAVerifier,
    balancesAvailable: !isLive || financialAccounts.length > 0,
  })

  const accountsBreakdown = accountBreakdown(financialAccounts, balances)
  const accountRows = [
    { key: 'cash', label: 'Espèces', ...accountsBreakdown.cash },
    { key: 'flooz', label: 'Flooz', ...accountsBreakdown.flooz },
    { key: 'tmoney', label: 'T-Money', ...accountsBreakdown.tmoney },
    { key: 'orange', label: 'Orange Money', ...accountsBreakdown.orange },
    { key: 'otherMobile', label: 'Mobile Money (autres)', ...accountsBreakdown.otherMobile },
  ].filter((row) => row.available)
  const payment = paymentSplit(stats)
  const stock = stockValue(products)
  // Les soldes de créances sont ceux d'aujourd'hui : le taux n'est fiable que
  // pour une période courant jusqu'à aujourd'hui (échéances bornées à aujourd'hui).
  const recovery =
    rangeEnd >= todayIso ? recoveryRate(creditsAll ?? store.credits, todayIso) : null
  const chartCountsAvailable =
    stats.count !== null &&
    stats.count !== undefined &&
    stats.salesCount !== null &&
    stats.salesCount !== undefined &&
    stats.expensesCount !== null &&
    stats.expensesCount !== undefined &&
    stats.repaymentCount !== null &&
    stats.repaymentCount !== undefined

  return (
    <>
      <PageHeader
        eyebrow={periodEyebrow}
        title={firstName ? `Bonjour, ${firstName}.` : 'Bonjour.'}
        subtitle={periodSubtitle}
      />

      <div className="ov-period">
        <Segmented
          track
          options={periodOptions}
          value={period}
          onChange={selectPeriod}
          ariaLabel="Filtrer le tableau de bord par période"
        />
        {customOpen && (
          <div className="card ov-custom">
            <div className="ov-custom__fields">
              <label className="field">
                Date de début
                <input
                  className="input"
                  type="date"
                  value={customStart}
                  max={todayIso}
                  onChange={(event) => setCustomStart(event.target.value)}
                  aria-label="Date de début"
                />
              </label>
              <label className="field">
                Date de fin
                <input
                  className="input"
                  type="date"
                  value={customEnd}
                  max={todayIso}
                  onChange={(event) => setCustomEnd(event.target.value)}
                  aria-label="Date de fin"
                />
              </label>
            </div>
            <div className="row ov-custom__actions" style={{ gap: 8, flexWrap: 'wrap' }}>
              <button type="button" className="btn btn--primary" onClick={applyCustomPeriod}>
                Appliquer
              </button>
              <button type="button" className="btn btn--soft" onClick={cancelCustomPeriod}>
                Annuler
              </button>
            </div>
            {customError && (
              <p className="ov-custom__error" role="alert">
                La date de début doit être avant ou le même jour que la date de fin (366 jours maximum).
              </p>
            )}
          </div>
        )}
      </div>

      {isLive && dataError && (
        <div className="mode-banner mode-banner--error" role="alert">
          <span className="badge badge--danger">Erreur</span>
          <p>{dataError}</p>
          <button type="button" className="btn btn--soft" onClick={refresh}>
            Réessayer
          </button>
        </div>
      )}

      {isLive && financeError && (
        <div className="mode-banner mode-banner--error" role="alert">
          <span className="badge badge--danger">Finance indisponible</span>
          <p>{financeError}</p>
          <button type="button" className="btn btn--soft" onClick={refresh}>
            Réessayer
          </button>
        </div>
      )}

      {partialBanner && (
        <div className="mode-banner" role="status">
          <span className="badge badge--warn">Totaux partiels</span>
          <p>
            Plus de 200 opérations sont chargées : sans agrégats backend pour cette période,
            les totaux affichés peuvent être incomplets.
          </p>
        </div>
      )}

      {period === 'week' && !isCurrentWeek && (
        <ArchivedBanner onBack={() => dispatch({ type: 'set-week', payload: weeks[0].key })} />
      )}

      {loading ? (
        <div className="grid grid--balance">
          <Skeleton height={164} radius={18} />
          <Skeleton height={164} radius={18} />
          <Skeleton height={164} radius={18} />
        </div>
      ) : (
        <div className="grid grid--balance">
          <section className="balance" aria-label={headlineLabel}>
            <div className="balance__top">
              <span className="balance__label">{headlineLabel}</span>
              <button
                type="button"
                className="balance__arrow"
                onClick={() => navigate('/rapprochement')}
                aria-label="Voir la clôture des comptes"
                title="Voir la clôture des comptes"
              >
                <Icon name="arrowUpRight" size={19} />
              </button>
            </div>
            <div className="balance__value">
              <span className="balance__amount num">{formatKnownNumber(headlineValue)}</span>
              <span className="balance__unit">{headlineKnown ? 'FCFA' : ''}</span>
            </div>
            <div className="balance__meta">
              <span className="balance__caption">{headlineCaption}</span>
            </div>
          </section>

          <Stat
            label="Encaissé sur la période"
            value={formatKnownNumber(stats.inflowTotal)}
            unit="FCFA"
            foot={periodFootLabel}
          />
          <Stat
            label="Sorti sur la période"
            value={formatKnownNumber(stats.outflowTotal)}
            unit="FCFA"
            foot={periodFootLabel}
          />
        </div>
      )}

      {loading ? (
        <div className="grid grid--4 mt-gap" aria-hidden="true">
          {Array.from({ length: 6 }).map((_, index) => (
            <Skeleton key={index} height={118} radius={18} />
          ))}
        </div>
      ) : (
        <div className="grid grid--4 mt-gap">
          <Stat
            label="CA net"
            value={formatKnownNumber(stats.sales_net ?? stats.sales)}
            unit="FCFA"
            info="Chiffre d’affaires : ventes confirmées moins retours, crédit compris. Ce n’est ni de l’argent encaissé, ni un bénéfice."
            foot={
              stats.creditSales > 0
                ? `${comparisonFoot(salesComparison)} ; ${formatNumber(stats.creditSales)} FCFA à crédit`
                : comparisonFoot(salesComparison)
            }
            footTone={salesComparison.delta === null ? undefined : salesComparison.delta >= 0 ? 'up' : 'down'}
          />
          <Stat
            label={expensesLabel}
            value={formatKnownNumber(stats.operatingExpenses ?? stats.expenses)}
            unit="FCFA"
            info="Charges courantes enregistrées, hors achats de stock, paiements fournisseurs, frais Mobile Money, remboursements sortants, retours et retraits personnels."
            foot={comparisonFoot(expensesComparison)}
            footTone={expensesComparison.delta === null ? undefined : expensesComparison.delta >= 0 ? 'down' : 'up'}
          />
          <Stat
            label="Flux net de trésorerie"
            value={formatKnownNumber(stats.netTreasuryDelta)}
            unit="FCFA"
            info="Argent entré moins argent sorti sur la période. Le crédit n’entre qu’au remboursement."
            foot={comparisonFoot(fluxComparison)}
            footTone={fluxComparison.delta === null ? undefined : fluxComparison.delta >= 0 ? 'up' : 'down'}
          />
          <Stat
            label="Crédits clients en cours"
            value={formatKnownNumber(credits.total)}
            unit="FCFA"
            info="Total encore dû par vos clients, pas encore encaissé — hors solde disponible. Encours du jour, toutes périodes confondues."
            foot={`${credits.count} client${credits.count > 1 ? 's' : ''} · ${credits.overdueCount} en retard${
              credits.overdueTotal > 0 ? ` · ${formatFCFA(credits.overdueTotal)} en retard` : ''
            }`}
          />
          <Stat label="CA brut" value={formatKnownNumber(stats.sales_gross)} unit="FCFA" foot="Ventes confirmées, réductions accordées déduites" />
          <Stat label="Retours" value={formatKnownNumber(stats.returns)} unit="FCFA" foot="Retours acceptés, comptés une seule fois" />
        </div>
      )}

      {!loading && (accountRows.length > 0 || payment) && (
        <section className="card mt-gap ov-secondary" aria-labelledby="ov-secondary-title">
          <h2 className="card-title" id="ov-secondary-title">
            Soldes et encaissements
          </h2>
          {accountRows.length > 0 && (
            <div className="ov-secondary__block">
              <h3 className="ov-secondary__subtitle">Soldes par compte</h3>
              <div className="ov-secondary__rows">
                {accountRows.map((row) => (
                  <div className="ov-secondary__row" key={row.key}>
                    <span>{row.label}</span>
                    <strong className="num">{formatFCFA(row.value)}</strong>
                  </div>
                ))}
              </div>
            </div>
          )}
          {payment && (
            <div className="ov-secondary__block">
              <h3 className="ov-secondary__subtitle">Ventes par moyen de paiement</h3>
              <div className="ov-secondary__rows">
                {[
                  { key: 'cash', label: 'Espèces', ...payment.cash },
                  { key: 'mobileMoney', label: 'Mobile Money', ...payment.mobileMoney },
                  { key: 'credit', label: 'Crédit (à encaisser)', ...payment.credit },
                ].map((row) => (
                  <div className="ov-secondary__row" key={row.key}>
                    <span>{row.label}</span>
                    <strong className="num">
                      {formatFCFA(row.value)}
                      {row.share !== null && row.share !== undefined
                        ? ` · ${formatPercent(row.share).replace(/^\+/, '')}`
                        : ''}
                    </strong>
                  </div>
                ))}
              </div>
              <p className="tiny muted ov-secondary__foot">
                Le crédit n’est pas encaissé : il le sera au remboursement.
              </p>
            </div>
          )}
        </section>
      )}

      <div className="grid grid--main mt-gap">
        <section className="card" aria-labelledby="chart-title">
          <div className="chart-head">
            <div>
              <h2 className="card-title" id="chart-title">
                Ce qui entre. Ce qui sort.
              </h2>
              <p className="card-sub">
                {period === 'today'
                  ? `Activité du jour · ${formatDateShort(todayIso)}`
                  : `Activité quotidienne · ${formatRange(rangeStart, rangeEnd)}`}
              </p>
              {chartCountsAvailable && (
                <p className="card-sub chart-counts">
                  {`${stats.count} opérations · ${stats.salesCount} ventes · ${stats.expensesCount} dépenses · ${stats.repaymentCount} remboursements`}
                </p>
              )}
            </div>
            <div className="legend">
              <span className="legend__item">
                <span className="legend__swatch" />
                Ventes
              </span>
              <span className="legend__item">
                <span className="legend__swatch legend__swatch--muted" />
                Dépenses
              </span>
            </div>
          </div>
          {chartAvailable ? (
            <MoneyChart series={series} accentIndex={chartAccent} />
          ) : (
            <div style={{ marginTop: 12 }}>
              <ArchivedState title="Graphique indisponible" text="Le détail quotidien de cette semaine n’est plus disponible." />
            </div>
          )}
        </section>

        {loading ? (
          <div className="insight" aria-hidden="true">
            <Skeleton height={240} radius={18} />
          </div>
        ) : (
        <section className="insight" aria-labelledby="insight-title">
          <span className="insight__badge">
            <Icon name="sparkle" size={11} strokeWidth={2.2} style={{ display: 'inline', verticalAlign: '-1px', marginRight: 4 }} />
            Assistant financier
          </span>
          <h2 className="insight__title" id="insight-title">
            Votre assistant financier
          </h2>
          <p className="insight__text">{assistant.summary}</p>
          <h3 className="assistant__subtitle">Points d’attention</h3>
          {assistant.attention.slice(0, 3).length > 0 ? (
            <ul className="assistant__list">
              {assistant.attention.slice(0, 3).map((item) => (
                <li className={`assistant__item assistant__item--${item.tone}`} key={item.title}>
                  <span className="assistant__tone" aria-hidden="true">
                    {item.tone === 'warn' ? '!' : 'i'}
                  </span>
                  <span className="assistant__body">
                    <span className="assistant__item-title">{item.title}</span>
                    <span className="assistant__item-text">{item.text}</span>
                    {item.target ? (
                      <button
                        type="button"
                        className="btn--link assistant__rec"
                        onClick={() => navigate(item.target)}
                      >
                        {item.recommendation}
                        <Icon name="arrowRight" size={13} />
                      </button>
                    ) : (
                      <span className="assistant__item-text">{item.recommendation}</span>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="insight__text">Aucun point ne demande votre attention sur cette période.</p>
          )}
          {assistant.attention.length > 3 && (
            <p className="tiny muted">
              +{assistant.attention.length - 3} autre{assistant.attention.length - 3 > 1 ? 's points' : ' point'} sur cette période.
            </p>
          )}
          <hr className="assistant__divider" />
          <div className="assistant__vs">
            <div className="assistant__vs-col">
              <h3 className="assistant__vs-title">Bot WhatsApp — pour enregistrer</h3>
              <p className="assistant__vs-text">
                Vous envoyez « Vente 2 sacs de riz, 15 000 FCFA, espèces ». Le bot vous redemande ce
                qui manque puis vous demande de confirmer : rien n’est compté tant que vous n’avez
                pas confirmé.
              </p>
              <button type="button" className="btn" onClick={() => navigate('/whatsapp')}>
                Ouvrir le bot WhatsApp
                <Icon name="arrowRight" size={14} />
              </button>
            </div>
            <div className="assistant__vs-col">
              <h3 className="assistant__vs-title">Assistant IA — pour comprendre</h3>
              <p className="assistant__vs-text">
                Il lit vos chiffres déjà enregistrés et vous les explique. Il ne crée, ne modifie et
                ne confirme aucun montant.
              </p>
            </div>
          </div>
          <p className="assistant__rule">
            <strong>
              Le bot enregistre seulement après votre confirmation ; l’assistant n’écrit jamais de
              montant.
            </strong>
          </p>
        </section>
        )}
      </div>

      {isLive && pendingSales.length > 0 && (
        <section className="card mt-gap" aria-labelledby="pending-title">
          <div className="card-head">
            <div>
              <h2 className="card-title" id="pending-title">
                Ventes en attente de confirmation.
              </h2>
              <p className="card-sub">
                Ces ventes attendent votre validation avant d’être comptabilisées.
              </p>
            </div>
            <span className="badge badge--warn">{pendingSales.length}</span>
          </div>
          <div className="table-wrap" style={{ marginTop: 10 }}>
            <table className="table">
              <thead>
                <tr>
                  <th>Vente</th>
                  <th>Date</th>
                  <th style={{ textAlign: 'right' }}>Total</th>
                  <th style={{ textAlign: 'right' }}>Reste dû</th>
                  <th style={{ width: 220 }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {pendingSales.map((sale) => (
                  <tr key={sale.id}>
                    <td className="cell-strong">{sale.number}</td>
                    <td className="muted">{formatDateShort(sale.date)}</td>
                    <td className="cell-num">{formatFCFA(sale.total)}</td>
                    <td className="cell-num">{formatFCFA(sale.amountDue)}</td>
                    <td>
                      <div className="row" style={{ gap: 8 }}>
                        <button
                          type="button"
                          className="btn btn--primary"
                          disabled={acting === sale.id}
                          onClick={() => act(confirmSale, sale)}
                        >
                          Confirmer
                        </button>
                        <button
                          type="button"
                          className="btn btn--soft"
                          disabled={acting === sale.id}
                          onClick={() => act(cancelSale, sale)}
                        >
                          Annuler
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <div className="grid grid--main mt-gap">
        <section className="card" aria-labelledby="latest-title">
          <div className="row row--between" style={{ marginBottom: 6 }}>
            <h2 className="card-title" id="latest-title">
              Vos dernières opérations
            </h2>
            <button type="button" className="btn--link" onClick={() => navigate('/transactions')}>
              Tout voir
              <Icon name="arrowRight" size={13} />
            </button>
          </div>

          {chartAvailable ? (
            latest.length === 0 ? (
              <p className="tiny" style={{ marginTop: 12 }}>
                Aucune opération enregistrée pour le moment. Les opérations confirmées par
                l’assistant apparaîtront ici.
              </p>
            ) : (
              <div className="ops">
                {latest.map((tx) => (
                  <div className="op" key={tx.id}>
                    <span className={`op__icon${tx.type === 'expense' || tx.type === 'withdrawal' ? ' op__icon--out' : ''}`}>
                      <Icon name={OP_ICONS[tx.type] || 'transactions'} size={15} strokeWidth={2} />
                    </span>
                    <div className="op__main">
                      <p className="op__title">{tx.description}</p>
                      <p className="op__meta">
                        {formatDateShort(tx.date)} · {tx.time} · {METHOD_SHORT[tx.method] || 'Non précisé'}
                      </p>
                    </div>
                    <span className="op__amount num">
                      {tx.type === 'expense' || tx.type === 'withdrawal'
                        ? formatSigned(-tx.amount)
                        : formatSigned(tx.amount)}
                    </span>
                  </div>
                ))}
              </div>
            )
          ) : (
            <ArchivedState text="Les opérations de cette semaine ne sont plus détaillées." />
          )}
        </section>

        <section className="card actions-card" aria-labelledby="actions-title">
          <h2 className="card-title" id="actions-title">
            Gardez vos comptes à jour.
          </h2>
          <button
            type="button"
            className="btn btn--primary btn--block"
            onClick={() => openAddTransaction()}
            style={{ marginTop: 16 }}
          >
            <Icon name="plus" size={14} strokeWidth={2.2} />
            {isLive ? 'Enregistrer une opération' : 'Ajouter une opération'}
          </button>
          <button
            type="button"
            className="btn btn--soft btn--block"
            onClick={() => navigate(isLive ? '/catalogue' : '/rapprochement')}
          >
            {isLive ? 'Gérer mes produits' : 'Clôturer la caisse'}
          </button>
          <p className="actions-card__note">
            {isLive
              ? 'Ajoutez une opération ici ou envoyez un message à l’assistant : tout reste synchronisé.'
              : 'Votre prochain résumé hebdomadaire arrive lundi.'}
          </p>
        </section>
      </div>

      {!loading && (stock.available || stock.incomplete || recovery) && (
        <section className="mt-gap ov-advanced" aria-labelledby="ov-advanced-title">
          <h2 className="card-title ov-advanced__head" id="ov-advanced-title">
            Indicateurs avancés
          </h2>
          <div className="grid grid--4">
            {stock.available && (
              <Stat
                label="Valeur du stock"
                value={formatKnownNumber(stock.value)}
                unit="FCFA"
                info="Valeur au prix d’achat des produits suivis dont la quantité et le prix d’achat sont connus. Ce n’est pas de l’argent disponible."
                foot={`Au prix d'achat, sur ${stock.trackedCount} produit${stock.trackedCount > 1 ? 's' : ''} suivi${stock.trackedCount > 1 ? 's' : ''}. Ce n’est pas de l’argent disponible.`}
              />
            )}
            {!stock.available && stock.incomplete && (
              <Stat
                label="Valeur du stock"
                value="·"
                info="Valeur au prix d’achat des produits suivis. Elle reste masquée tant qu’un prix d’achat ou une quantité manque : un total partiel serait trompeur."
                foot={`Stock incomplet : prix ou quantité manquant sur ${stock.trackedCount - stock.pricedCount} produit(s) suivi(s) sur ${stock.trackedCount}.`}
              />
            )}
            {recovery && (
              <Stat
                label="Taux de recouvrement"
                value={formatPercent(recovery.rate)}
                info="Part déjà remboursée des créances dont l’échéance est atteinte à la fin de la période affichée."
                foot={`Part remboursée des créances échues au ${formatDateShort(rangeEnd)}.`}
              />
            )}
          </div>
        </section>
      )}

      <section className="card ov-shop mt-gap" aria-labelledby="ov-shop-title">
        <ShopPhoto
          src="/media/step-consulter.jpg"
          width={1000}
          height={1500}
          alt="Commerçant souriant dans sa boutique, devant des étagères de produits."
          className="ov-shop__photo"
        />
        <div className="ov-shop__body">
          <p className="eyebrow page__eyebrow">La boutique en image</p>
          <h2 className="card-title" id="ov-shop-title">
            {business.name}
            {shopPlace ? ` · ${shopPlace}` : ''}
          </h2>
          <p className="card-sub ov-shop__text">
            Des étagères à la caisse, votre catalogue et vos opérations restent au même endroit,
            dans l’application comme sur WhatsApp.
          </p>
          <div className="row" style={{ gap: 8, marginTop: 14, flexWrap: 'wrap' }}>
            <button type="button" className="btn btn--primary" onClick={() => navigate('/whatsapp')}>
              Assistant WhatsApp
              <Icon name="arrowRight" size={13} />
            </button>
            <button type="button" className="btn btn--ghost" onClick={() => navigate('/catalogue')}>
              Voir le catalogue
            </button>
          </div>
          <p className="tiny muted" style={{ marginTop: 10 }}>
            Photo d’illustration
          </p>
        </div>
      </section>
    </>
  )
}
