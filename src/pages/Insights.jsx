import { useEffect, useState } from 'react'
import { Icon } from '../components/Icon.jsx'
import { PageHeader, Skeleton, Stat } from '../components/ui.jsx'
import { ArchivedState } from '../components/Archived.jsx'
import { useRouter } from '../lib/router.jsx'
import { creditsStats, dailySeries, useStore, weekStats } from '../lib/store.jsx'
import { previousWeeks } from '../data/demo.js'
import { bestSalesDay, largestExpenseCategory, shiftWeek, statsForRange } from '../lib/metrics.js'
import { formatDateShort, formatFCFA, formatNumber, formatPercent, formatRange, formatSigned, formatWeekdayLong } from '../lib/format.js'

const CONFIDENCE_LABELS = { low: 'faible', medium: 'moyenne', high: 'élevée' }
const ANALYSIS_STATUS_LABELS = {
  completed: 'Analyse terminée',
  pending: 'Analyse en cours',
  failed: 'Analyse indisponible',
}

const confidenceLabel = (level) => CONFIDENCE_LABELS[level] || 'à confirmer'
const analysisStatusLabel = (status) => ANALYSIS_STATUS_LABELS[status] || 'Analyse'

export default function Insights() {
  const store = useStore()
  const {
    week,
    isCurrentWeek,
    isLive,
    transactions,
    dataError,
    dataStatus,
    refresh,
    closes,
    analyses,
    weeklySummary,
    runAnalysis,
    fetchWeeklySummary,
  } = store
  const stats = weekStats(store)
  const [analysisBusy, setAnalysisBusy] = useState(false)
  const [analysisError, setAnalysisError] = useState('')
  const [analysisResult, setAnalysisResult] = useState(null)
  const [weeklyError, setWeeklyError] = useState('')

  useEffect(() => {
    if (!isLive) return undefined
    let active = true
    fetchWeeklySummary(week.start)
      .then(() => {
        if (active) setWeeklyError('')
      })
      .catch((error) => {
        if (active) setWeeklyError(error.message || 'Résumé indisponible.')
      })
    return () => {
      active = false
    }
  }, [isLive, fetchWeeklySummary, week.start])
  const weekly = weeklySummary
  const credits = creditsStats(store)
  const series = dailySeries(store)
  const { navigate } = useRouter()

  const lastWeek = previousWeeks[0]
  const salesGap = stats.sales - lastWeek.sales
  const expenseGap = lastWeek.expenses - stats.expenses
  const cashGap = stats.net - (lastWeek.sales - lastWeek.expenses)
  const saturday = series[5]
  const saturdayShare = stats.sales ? (saturday.sales / stats.sales) * 100 : 0
  const expenseDrop = lastWeek.expenses
    ? Math.abs(Math.round(((stats.expenses - lastWeek.expenses) / lastWeek.expenses) * 1000) / 10)
    : 0

  if (isLive) {
    const best = bestSalesDay(transactions, week.start, week.end)
    const topExpense = largestExpenseCategory(transactions, week.start, week.end)
    const creditRows = transactions.filter((tx) => tx.type === 'credit')
    const creditGross = creditRows.reduce((total, tx) => total + tx.amount, 0)
    const previousBounds = shiftWeek(week, -1)
    const previousStats = statsForRange(transactions, previousBounds.start, previousBounds.end)
    const salesGapLive = stats.sales - previousStats.sales
    const expenseGapLive = previousStats.expenses - stats.expenses
    const cashGapLive = stats.net - (previousStats.sales - previousStats.expenses)
    const bestShare = best && stats.sales ? (best.amount / stats.sales) * 100 : 0
    const bestWeekdayRaw = best ? formatWeekdayLong(best.iso).split(' ')[0] : ''
    const bestWeekday = bestWeekdayRaw ? bestWeekdayRaw[0].toUpperCase() + bestWeekdayRaw.slice(1) : ''
    const latestClose = closes[0] || null
    // Le backend est la source de vérité : le mouvement net inclut les
    // remboursements clients, contrairement au calcul local ventes - dépenses.
    const liveNet = weekly?.activity?.net_treasury_delta ?? stats.net

    async function launchAnalysis() {
      if (!latestClose || analysisBusy) return
      setAnalysisBusy(true)
      setAnalysisError('')
      try {
        const analysis = await runAnalysis(latestClose.id)
        setAnalysisResult(analysis)
      } catch (error) {
        const detail = error?.data?.detail
        if (error.status === 503) {
          setAnalysisError(
            detail ||
              'L’analyse n’est pas disponible pour le moment. Vos calculs financiers restent accessibles.',
          )
        } else {
          setAnalysisError(detail || error.message || 'L’analyse n’a pas pu être produite.')
        }
      } finally {
        setAnalysisBusy(false)
      }
    }

    // L6-8 : chargement initial — jamais de statistiques à 0 FCFA affichées
    // comme un résultat (même garde que la Vue d'ensemble).
    if (dataStatus === 'loading' && !transactions.length) {
      return (
        <>
          <PageHeader
            eyebrow="Analyses"
            title="Vos chiffres. Des constats clairs."
            subtitle="Des constats clairs à partir des opérations de votre commerce, sans recommandation inventée."
          />
          <div className="mt-gap" aria-busy="true" aria-label="Chargement des analyses">
            <Skeleton height={190} radius={18} />
          </div>
          <div className="grid grid--3 mt-gap" aria-busy="true">
            <Skeleton height={118} radius={18} />
            <Skeleton height={118} radius={18} />
            <Skeleton height={118} radius={18} />
          </div>
        </>
      )
    }

    return (
      <>
        <PageHeader
          eyebrow="Analyses"
          title="Vos chiffres. Des constats clairs."
          subtitle="Des constats clairs à partir des opérations de votre commerce, sans recommandation inventée."
        />

        {stats.partial && (
          <div className="mode-banner" role="status">
            <span className="badge badge--warn">Totaux partiels</span>
            <p>
              Plus de 200 opérations sont chargées : sans agrégats backend pour cette période,
              les totaux affichés peuvent être incomplets.
            </p>
          </div>
        )}

        {dataError && (
          <div className="mode-banner mode-banner--error" role="alert">
            <span className="badge badge--danger">Erreur</span>
            <p>{dataError}</p>
            <button type="button" className="btn btn--soft" onClick={refresh}>
              Réessayer
            </button>
          </div>
        )}

        <section className="big-insight mt-gap" aria-labelledby="live-pulse-title">
          <div>
            <span className="insight__badge">
              Pouls de la semaine · {formatRange(week.start, week.end)}
            </span>
            <h2 className="big-insight__title" id="live-pulse-title">
              {stats.sales > 0 ? (
                <>
                  {liveNet >= 0 ? 'Ce qui reste.' : 'Ce qui manque.'}
                  <br />
                  {liveNet >= 0 ? 'Sans conjecture.' : 'Sans dramatiser.'}
                </>
              ) : (
                <>
                  Rien à analyser.
                  <br />
                  Pour l’instant.
                </>
              )}
            </h2>
            <p className="big-insight__text">
              {stats.sales > 0
                ? `Sur ${formatFCFA(stats.sales)} de ventes${
                    stats.creditSales > 0 ? ` (dont ${formatFCFA(stats.creditSales)} à crédit)` : ''
                  } et ${formatFCFA(stats.expenses)} de dépenses enregistrées, le solde encaissé est de ${formatSigned(liveNet)}.`
                : 'Aucune vente n’est enregistrée sur la semaine. L’analyse attend vos premières opérations.'}
            </p>
          </div>
          <div className="big-insight__figure">
            <p className="big-insight__value num">{formatSigned(liveNet)}</p>
            <p className="big-insight__caption">solde de la semaine</p>
            <p className="big-insight__note">À partir de {stats.count} opérations</p>
          </div>
        </section>

        <div className="grid grid--3 mt-gap">
          <Stat
            label="Meilleure journée"
            value={best ? formatDateShort(best.iso) : '·'}
            foot={best ? `${formatFCFA(best.amount)} de ventes` : 'Aucune vente sur la période'}
          />
          <Stat
            label="Premier poste de dépense"
            value={topExpense ? topExpense.category : '·'}
            foot={topExpense ? formatFCFA(topExpense.amount) : 'Aucune dépense catégorisée'}
          />
          <Stat
            label="Ventes à crédit"
            value={formatFCFA(creditGross)}
            foot={`${creditRows.length} vente(s) à crédit`}
          />
        </div>

        <section className="card mt-gap" aria-labelledby="ai-analysis-title">
          <div className="row row--between" style={{ alignItems: 'flex-start', gap: 18, flexWrap: 'wrap' }}>
            <div style={{ maxWidth: 620 }}>
              <span className="insight__badge">Analyse BizSense</span>
              <h2 className="card-title" id="ai-analysis-title" style={{ marginTop: 12 }}>
                Expliquer la dernière clôture.
              </h2>
              <p className="card-sub">
                Nous analysons l’écart de votre dernière clôture à partir de vos montants. Chaque
                chiffre cité est vérifié avant d’être affiché.
              </p>
            </div>
            <button
              type="button"
              className="btn btn--primary"
              onClick={launchAnalysis}
              disabled={!latestClose || analysisBusy}
            >
              {analysisBusy ? 'Analyse en cours…' : 'Analyser la dernière clôture'}
              <Icon name="arrowRight" size={13} />
            </button>
          </div>

          {!latestClose && (
            <p className="tiny" style={{ marginTop: 14 }}>
              Aucune clôture disponible. Clôturez une journée depuis la page Clôture pour lancer une analyse.
            </p>
          )}
          {latestClose && (
            <p className="tiny" style={{ marginTop: 10 }}>
              Dernière clôture : {latestClose.accountName} · {formatDateShort(latestClose.date)} ·
              écart {formatSigned(latestClose.difference)}
            </p>
          )}
          {analysisError && (
            <div className="mode-banner mode-banner--error" role="alert" style={{ marginTop: 14 }}>
              <span className="badge badge--danger">Analyse indisponible</span>
              <p>{analysisError}</p>
            </div>
          )}

          {analysisResult?.result ? (
            <div className="mt-gap" style={{ borderTop: '1px solid var(--line)', paddingTop: 18 }}>
              <p style={{ fontSize: 14.5, lineHeight: 1.7 }}>{analysisResult.result.summary}</p>
              <p className="tiny" style={{ marginTop: 6 }}>
                Fiabilité {confidenceLabel(analysisResult.result.confidence_label || analysisResult.confidence_label)}
              </p>

              {analysisResult.result.facts.length > 0 && (
                <div style={{ marginTop: 16 }}>
                  <h3 className="card-title" style={{ fontSize: 17 }}>Faits vérifiés</h3>
                  <ul className="tiny" style={{ marginTop: 8, paddingLeft: 18, lineHeight: 1.9 }}>
                    {analysisResult.result.facts.map((fact) => (
                      <li key={`${fact.statement}-${fact.amount}`}>
                        {fact.statement} <strong>{formatFCFA(fact.amount)}</strong>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {analysisResult.result.hypotheses.length > 0 && (
                <div style={{ marginTop: 16 }}>
                  <h3 className="card-title" style={{ fontSize: 17 }}>Hypothèses à vérifier</h3>
                  <ul className="tiny" style={{ marginTop: 8, paddingLeft: 18, lineHeight: 1.9 }}>
                    {analysisResult.result.hypotheses.map((hypothesis, index) => (
                      <li key={`hyp-${index}`}>
                        {hypothesis.statement} <span className="muted">· {hypothesis.reason}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {analysisResult.result.missing_data.length > 0 && (
                <div style={{ marginTop: 16 }}>
                  <h3 className="card-title" style={{ fontSize: 17 }}>Informations à compléter</h3>
                  <p className="tiny" style={{ marginTop: 6 }}>
                    {analysisResult.result.missing_data.map((item) => item.label).join(' · ')}
                  </p>
                </div>
              )}

              {analysisResult.result.recommendations.length > 0 && (
                <div style={{ marginTop: 16 }}>
                  <h3 className="card-title" style={{ fontSize: 17 }}>À faire</h3>
                  <ul className="tiny" style={{ marginTop: 8, paddingLeft: 18, lineHeight: 1.9 }}>
                    {analysisResult.result.recommendations.map((recommendation, index) => (
                      <li key={`rec-${index}`}>{recommendation.action}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          ) : null}

          {analyses.length > 0 && (
            <div style={{ marginTop: 18 }}>
              <h3 className="card-title" style={{ fontSize: 17 }}>Historique des analyses</h3>
              <div style={{ marginTop: 8 }}>
                {analyses.slice(0, 5).map((analysis) => (
                  <div key={analysis.id} className="row row--between" style={{ padding: '8px 0', borderBottom: '1px solid var(--line)', gap: 10 }}>
                    <span className="tiny">
                      {formatDateShort(analysis.period_end)} · {analysisStatusLabel(analysis.status)}
                      {analysis.confidence ? ` · fiabilité ${confidenceLabel(analysis.confidence)}` : ''}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>

        {stats.sales > 0 && best && (
          <>
            <div className="grid grid--3 mt-gap">
              <article className="insight-card insight-card--cream">
                <span className="insight-card__num">01</span>
                <h3 className="insight-card__title">Relancez les crédits en retard</h3>
                <p className="insight-card__value insight-card__value--danger num">
                  {formatFCFA(credits.overdueTotal)}
                </p>
                <p className="insight-card__text">
                  {credits.overdueCount} clients ont dépassé leur échéance. Un rappel aimable peut faire
                  rentrer de l’argent dans la boutique.
                </p>
                <button
                  type="button"
                  className="btn btn--block"
                  style={{ marginTop: 18 }}
                  onClick={() => navigate('/credits?status=overdue')}
                >
                  Voir les crédits en retard
                  <Icon name="arrowRight" size={13} />
                </button>
              </article>

              <article className="insight-card">
                <span className="insight-card__num">02</span>
                <h3 className="insight-card__title">Préparez {bestWeekdayRaw}</h3>
                <p className="insight-card__value num" style={{ color: 'var(--green-700)' }}>
                  {formatFCFA(best.amount)}
                </p>
                <p className="insight-card__text">
                  {bestWeekday} a représenté {bestShare.toFixed(1).replace('.', ',')} % des ventes de la
                  semaine. Vérifiez le stock des produits qui partent vite avant le week-end.
                </p>
                <button
                  type="button"
                  className="btn btn--soft btn--block"
                  style={{ marginTop: 18 }}
                  onClick={() => navigate(`/transactions?from=${best.iso}&to=${best.iso}`)}
                >
                  Voir les ventes de {bestWeekdayRaw}
                  <Icon name="arrowRight" size={13} />
                </button>
              </article>

              <article className="insight-card">
                <span className="insight-card__num">03</span>
                <h3 className="insight-card__title">Gardez les dépenses sous contrôle</h3>
                <p className="insight-card__value num" style={{ color: 'var(--green-700)' }}>
                  {expenseGapLive > 0
                    ? `${formatPercent(stats.expensesDelta).replace('+', '').replace('-', '')} % de moins`
                    : formatFCFA(stats.expenses)}
                </p>
                <p className="insight-card__text">
                  {expenseGapLive > 0
                    ? `Vous avez dépensé ${formatFCFA(expenseGapLive)} de moins que la semaine dernière. Le stock reste votre premier poste de dépense.`
                    : `Les dépenses de la semaine s’élèvent à ${formatFCFA(stats.expenses)}. Le stock reste votre premier poste de dépense.`}
                </p>
                <button
                  type="button"
                  className="btn btn--soft btn--block"
                  style={{ marginTop: 18 }}
                  onClick={() => navigate('/transactions?type=expense')}
                >
                  Explorer les dépenses
                  <Icon name="arrowRight" size={13} />
                </button>
              </article>
            </div>

            <section className="card mt-gap" aria-labelledby="live-compare-title">
              <h2 className="card-title" id="live-compare-title">
                Pourquoi y a-t-il plus d’argent cette semaine ?
              </h2>
              <p className="card-sub">Comparaison simple avec la période du {formatRange(previousBounds.start, previousBounds.end)}</p>

              <div className="compare" style={{ marginTop: 12 }}>
                <div className="compare__row">
                  <span>Ventes plus élevées</span>
                  <span className="compare__value num">{formatSigned(salesGapLive)}</span>
                </div>
                <div className="compare__row">
                  <span>Dépenses plus faibles</span>
                  <span className="compare__value num">{formatSigned(expenseGapLive)}</span>
                </div>
                <div className="compare__row compare__row--total">
                  <span>Argent supplémentaire</span>
                  <span className="compare__value num">{formatSigned(cashGapLive)}</span>
                </div>
              </div>

              <p className="tiny" style={{ marginTop: 14 }}>
                {formatNumber(stats.count)} opérations prises en compte, du {formatRange(week.start, week.end)}.
              </p>
            </section>
          </>
        )}

        <section className="card mt-gap" aria-labelledby="weekly-summary-title">
          <div className="row row--between" style={{ alignItems: 'flex-start', gap: 18, flexWrap: 'wrap' }}>
            <div>
              <span className="insight__badge">Résumé de la semaine</span>
              <h2 className="card-title" id="weekly-summary-title" style={{ marginTop: 12 }}>
                La semaine, sans confondre ventes et argent encaissé.
              </h2>
              <p className="card-sub">
                Calculé sur les opérations confirmées. Les ventes à crédit comptent dans le chiffre
                d’affaires mais pas dans l’argent encaissé.
              </p>
            </div>
            {weekly && (
              <span className="badge badge--outline">
                {formatRange(weekly.week_start, weekly.week_end)}
              </span>
            )}
          </div>

          {weeklyError && (
            <p className="tiny" role="alert" style={{ marginTop: 12, color: 'var(--danger-ink)' }}>
              {weeklyError}
            </p>
          )}

          {weekly ? (
            <>
              <div className="grid grid--3 mt-gap">
                <Stat label="Ventes enregistrées" value={formatFCFA(weekly.activity.sales_total)} foot={`dont ${formatFCFA(weekly.activity.credit_sales_total)} à crédit`} />
                <Stat label="Entrées" value={formatFCFA(weekly.activity.inflow_total)} foot={`remboursements ${formatFCFA(weekly.activity.repayments_total)}`} />
                <Stat label="Sorties" value={formatFCFA(weekly.activity.outflow_total)} foot={`solde ${formatSigned(weekly.activity.net_treasury_delta)}`} />
              </div>
              <div className="grid grid--3" style={{ marginTop: 12 }}>
                <Stat label="Dépenses courantes" value={formatFCFA(weekly.activity.expense_total)} />
                <Stat label="Achats de stock" value={formatFCFA(weekly.activity.stock_purchase_total)} />
                <Stat label="Crédits ouverts" value={formatFCFA(weekly.receivables.total_outstanding)} foot={`${weekly.receivables.overdue_count} en retard`} />
              </div>
              <div style={{ marginTop: 16 }}>
                {weekly.accounts.map((account) => (
                  <div key={account.id} className="row row--between" style={{ padding: '7px 0', borderBottom: '1px solid var(--line)', gap: 12 }}>
                    <span className="tiny">{account.name}</span>
                    <span className="tiny num">
                      attendu {formatFCFA(account.theoretical_balance)}
                      {account.declared_balance !== null
                        ? ` · compté ${formatFCFA(account.declared_balance)} · écart ${formatSigned(account.difference)}`
                        : ' · aucune clôture cette semaine'}
                    </span>
                  </div>
                ))}
              </div>
              {weekly.quality.missing_days.length > 0 && (
                <p className="tiny" style={{ marginTop: 12 }}>
                  Jours sans opération : {weekly.quality.missing_days.map((day) => formatDateShort(day)).join(', ')}.
                </p>
              )}
              <p className="tiny" style={{ marginTop: 10 }}>{weekly.statement}</p>
            </>
          ) : (
            !weeklyError && <p className="tiny" style={{ marginTop: 12 }}>Chargement du résumé…</p>
          )}
        </section>
      </>
    )
  }

  if (!isCurrentWeek) {
    return (
      <>
        <PageHeader
          eyebrow="Analyses"
          title="Vos chiffres. Des prochaines étapes claires."
          subtitle="Des conseils concrets, ancrés dans l’activité de votre boutique."
        />
        <ArchivedState text="Les analyses sont produites chaque semaine à partir du registre détaillé. Elles ne sont pas recalculées pour les semaines archivées." />
      </>
    )
  }

  return (
    <>
      <PageHeader
        eyebrow="Analyses"
        title="Vos chiffres. Des prochaines étapes claires."
        subtitle="Des conseils concrets, ancrés dans l’activité de votre boutique."
      />

      <section className="big-insight" aria-labelledby="pulse-title">
        <div>
          <span className="insight__badge">
            Pouls de la semaine · {formatRange(week.start, week.end)}
          </span>
          <h2 className="big-insight__title" id="pulse-title">
            Vous vendez plus.
            <br />
            Gardons-en davantage.
          </h2>
          <p className="big-insight__text">
            Les ventes progressent de {formatPercent(stats.salesDelta).replace('+', '')} tandis que
            les dépenses reculent de {formatPercent(stats.expensesDelta).replace('−', '')}. Voici
            trois points qui méritent votre attention.
          </p>
        </div>
        <div className="big-insight__figure">
          <p className="big-insight__value num">{formatPercent(stats.salesDelta)}</p>
          <p className="big-insight__caption">ventes vs semaine dernière</p>
          <p className="big-insight__note">
            À partir de {stats.count} opérations enregistrées
          </p>
        </div>
      </section>

      <div className="grid grid--3 mt-gap">
        <article className="insight-card insight-card--cream">
          <span className="insight-card__num">01</span>
          <h3 className="insight-card__title">Relancez les crédits en retard</h3>
          <p className="insight-card__value insight-card__value--danger num">
            {formatFCFA(credits.overdueTotal)}
          </p>
          <p className="insight-card__text">
            {credits.overdueCount} clients ont dépassé leur échéance. Un rappel aimable peut faire
            rentrer de l’argent dans la boutique.
          </p>
          <button
            type="button"
            className="btn btn--block"
            style={{ marginTop: 18 }}
            onClick={() => navigate('/credits?status=overdue')}
          >
            Voir les crédits en retard
            <Icon name="arrowRight" size={13} />
          </button>
        </article>

        <article className="insight-card">
          <span className="insight-card__num">02</span>
          <h3 className="insight-card__title">Préparez samedi</h3>
          <p className="insight-card__value num" style={{ color: 'var(--green-700)' }}>
            {formatFCFA(saturday.sales)}
          </p>
          <p className="insight-card__text">
            Samedi a représenté {saturdayShare.toFixed(1).replace('.', ',')} % des ventes de la
            semaine. Vérifiez le stock des produits qui partent vite avant le week-end.
          </p>
          <button
            type="button"
            className="btn btn--soft btn--block"
            style={{ marginTop: 18 }}
            onClick={() => navigate('/transactions?from=2026-11-14&to=2026-11-14')}
          >
            Voir les ventes de samedi
            <Icon name="arrowRight" size={13} />
          </button>
        </article>

        <article className="insight-card">
          <span className="insight-card__num">03</span>
          <h3 className="insight-card__title">Gardez les dépenses sous contrôle</h3>
          <p className="insight-card__value num" style={{ color: 'var(--green-700)' }}>
            {expenseDrop.toString().replace('.', ',')} % de moins
          </p>
          <p className="insight-card__text">
            Vous avez dépensé {formatFCFA(expenseGap)} de moins que la semaine dernière. Le stock
            reste votre premier poste de dépense.
          </p>
          <button
            type="button"
            className="btn btn--soft btn--block"
            style={{ marginTop: 18 }}
            onClick={() => navigate('/transactions?type=expense')}
          >
            Explorer les dépenses
            <Icon name="arrowRight" size={13} />
          </button>
        </article>
      </div>

      <div className="grid grid--main mt-gap" style={{ alignItems: 'stretch' }}>
        <section className="card" aria-labelledby="why-title">
          <h2 className="card-title" id="why-title">
            Pourquoi y a-t-il plus d’argent cette semaine ?
          </h2>
          <p className="card-sub">Comparaison simple avec la période du {formatRange(lastWeek.start, lastWeek.end)}</p>

          <div className="compare" style={{ marginTop: 12 }}>
            <div className="compare__row">
              <span>Ventes plus élevées</span>
              <span className="compare__value num">{formatSigned(salesGap)}</span>
            </div>
            <div className="compare__row">
              <span>Dépenses plus faibles</span>
              <span className="compare__value num">{formatSigned(expenseGap)}</span>
            </div>
            <div className="compare__row compare__row--total">
              <span>Argent supplémentaire</span>
              <span className="compare__value num">{formatSigned(cashGap)}</span>
            </div>
          </div>

          <p className="tiny" style={{ marginTop: 14 }}>
            {formatNumber(stats.count)} opérations prises en compte, du {formatRange(week.start, week.end)}.
          </p>
        </section>

        <section className="card card--sage" aria-labelledby="transparent-title" style={{ display: 'flex', flexDirection: 'column' }}>
          <h2 className="card-title" id="transparent-title">
            Utile, jamais opaque.
          </h2>
          <p className="card-sub" style={{ lineHeight: 1.6 }}>
            Ces suggestions s’appuient sur vos ventes, vos dépenses et vos crédits clients
            enregistrés. Une opération manquante peut changer la lecture.
          </p>
          <p className="tiny" style={{ marginTop: 18 }}>
            Mis à jour le 16 nov. 08:00 · Analyse hebdomadaire
          </p>
          <button
            type="button"
            className="btn--link"
            style={{ marginTop: 'auto', paddingTop: 14, alignSelf: 'flex-start' }}
            onClick={() => navigate('/transactions')}
          >
            Voir les chiffres derrière ceci
            <Icon name="arrowRight" size={12} />
          </button>
        </section>
      </div>
    </>
  )
}
