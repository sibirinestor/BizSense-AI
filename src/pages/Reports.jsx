import { useEffect, useState } from 'react'
import { Icon } from '../components/Icon.jsx'
import { PageHeader, Segmented, Stat } from '../components/ui.jsx'
import { useRouter } from '../lib/router.jsx'
import { creditsStats, monthStats, useStore, weekStats } from '../lib/store.jsx'
import { monthlySnapshot, previousWeeks } from '../data/demo.js'
import { bestSalesDay, largestExpenseCategory } from '../lib/metrics.js'
import {
  formatDateShort,
  formatFCFA,
  formatPercent,
  formatRange,
} from '../lib/format.js'

export default function Reports() {
  const store = useStore()
  const {
    week,
    isCurrentWeek,
    business,
    dispatch,
    notify,
    isLive,
    transactions,
    dataError,
    refresh,
    weeklySummary,
    fetchWeeklySummary,
  } = store
  const [summaryError, setSummaryError] = useState('')
  const stats = weekStats(store)
  const monthTotals = monthStats(store)
  const creditInfo = creditsStats(store)
  const { navigate } = useRouter()
  const [mode, setMode] = useState('weekly')

  useEffect(() => {
    if (!isLive) return undefined
    let active = true
    fetchWeeklySummary()
      .then(() => {
        if (active) setSummaryError('')
      })
      .catch((error) => {
        if (active) setSummaryError(error.message || 'Résumé serveur indisponible.')
      })
    return () => {
      active = false
    }
  }, [isLive, fetchWeeklySummary])

  const monthly = mode === 'monthly'
  const overdue = creditInfo.overdueTotal

  const liveBest = bestSalesDay(transactions, week.start, week.end)
  const liveTopExpense = largestExpenseCategory(transactions, week.start, week.end)
  const monthBest = bestSalesDay(transactions, monthTotals.bounds.start, monthTotals.bounds.end)
  const monthTopExpense = largestExpenseCategory(transactions, monthTotals.bounds.start, monthTotals.bounds.end)

  const liveRemember = (rangeBest, rangeTop) => {
    const parts = []
    if (rangeBest) {
      parts.push(`Meilleure journée : ${formatDateShort(rangeBest.iso)} avec ${formatFCFA(rangeBest.amount)} de ventes.`)
    }
    if (rangeTop) {
      parts.push(`Premier poste de dépense : ${rangeTop.category} (${formatFCFA(rangeTop.amount)}).`)
    }
    if (!parts.length) {
      parts.push('Aucune opération enregistrée sur la période. Le rapport restera vide tant que l’assistant n’aura pas enregistré d’opération.')
    }
    return parts.join(' ')
  }

  const view = monthly
    ? isLive
      ? {
          badge: 'Mois en cours',
          title: 'Le mois, sans arrondi complaisant.',
          meta: `${formatRange(monthTotals.bounds.start, monthTotals.bounds.end)} · Données réelles`,
          sales: monthTotals.sales,
          expenses: monthTotals.expenses,
          net: monthTotals.net,
          salesDelta: monthTotals.salesDelta,
          expensesDelta: monthTotals.expensesDelta,
          count: monthTotals.count,
          remember: liveRemember(monthBest, monthTopExpense),
          note: 'Mouvement de caisse sur la période, hors résultat comptable. Les crédits clients ne sont pas inclus dans le solde.',
        }
      : {
          badge: 'Octobre – novembre',
          title: 'Un mois solide pour votre boutique.',
          meta: `${monthlySnapshot.label} · Préparé par BizSense AI`,
          sales: monthlySnapshot.sales,
          expenses: monthlySnapshot.expenses,
          net: monthlySnapshot.sales - monthlySnapshot.expenses,
          salesDelta: monthlySnapshot.salesDelta,
          expensesDelta: monthlySnapshot.expensesDelta,
          count: monthlySnapshot.transactions,
          remember: `Votre meilleure journée a été le ${monthlySnapshot.bestDay.toLowerCase()}, avec ${formatFCFA(
            monthlySnapshot.bestDaySales,
          )} de ventes. Le stock reste votre premier poste de dépense.`,
          note: 'Mouvement de caisse sur la période, hors résultat comptable. Les crédits clients sont suivis séparément.',
        }
    : {
        badge: isLive ? week.label : week.label,
        title: isLive ? 'La semaine, telle qu’elle a été enregistrée.' : 'Une bonne semaine pour votre boutique.',
        meta: `${formatRange(week.start, week.end)} · ${isLive ? 'Données réelles' : 'Préparé par BizSense AI'}`,
        sales: stats.sales,
        expenses: stats.expenses,
        net: stats.net,
        salesDelta: isCurrentWeek ? stats.salesDelta : null,
        expensesDelta: isCurrentWeek ? stats.expensesDelta : null,
        count: isCurrentWeek ? stats.count : null,
        remember: isLive
          ? liveRemember(liveBest, liveTopExpense)
          : `Samedi a été votre meilleure journée. Gardez le stock prêt pour le week-end et relancez ${formatFCFA(
              overdue,
            )} de crédits en retard.`,
        note: 'Mouvement de caisse, hors résultat comptable. Les crédits clients sont suivis séparément.',
      }

  function printReport() {
    notify('Version imprimable prête', 'Choisissez « Enregistrer au format PDF » dans la fenêtre d’impression.')
    window.setTimeout(() => window.print(), 120)
  }

  function share() {
    const text = [
      `Rapport BizSense AI — ${business.name}`,
      `${view.badge} · ${view.meta.split(' · ')[0]}`,
      `Ventes : ${formatFCFA(view.sales)}`,
      `Dépenses : ${formatFCFA(view.expenses)}`,
      `Solde net : ${formatFCFA(view.net)}`,
      '',
      'Préparé avec BizSense AI.',
    ].join('\n')
    window.open(`https://wa.me/?text=${encodeURIComponent(text)}`, '_blank', 'noopener')
  }

  return (
    <>
      <PageHeader
        eyebrow="Rapports"
        title="Les petits détails. La vue d’ensemble."
        subtitle="Un résumé compréhensible, à garder et à partager."
      />

      {isLive && dataError && (
        <div className="mode-banner mode-banner--error" role="alert">
          <span className="badge badge--danger">Erreur</span>
          <p>{dataError}</p>
          <button type="button" className="btn btn--soft" onClick={refresh}>
            Réessayer
          </button>
        </div>
      )}

      <div className="card" style={{ padding: 14 }}>
        <div className="toolbar">
          <Segmented
            track
            options={[
              { value: 'weekly', label: 'Hebdomadaire' },
              { value: 'monthly', label: 'Mensuel' },
            ]}
            value={mode}
            onChange={setMode}
            ariaLabel="Période du rapport"
          />
          <span style={{ fontSize: 12.5, fontWeight: 600, marginLeft: 6 }}>
            {monthly
              ? isLive
                ? formatRange(monthTotals.bounds.start, monthTotals.bounds.end)
                : monthlySnapshot.label
              : formatRange(week.start, week.end)}
          </span>
          <div className="spacer" />
          <button type="button" className="btn btn--soft" onClick={printReport}>
            <Icon name="download" size={14} />
            Télécharger le PDF
          </button>
          <button type="button" className="btn btn--primary" onClick={share}>
            Partager sur WhatsApp
            <Icon name="arrowRight" size={13} />
          </button>
        </div>
      </div>

      <div className="grid grid--main mt-gap">
        <section className="report-sheet" aria-labelledby="report-title">
          <span className="report-sheet__badge">{view.badge}</span>
          <h2 className="report-sheet__title" id="report-title">
            {view.title}
          </h2>
          <p className="report-sheet__meta">{view.meta}</p>

          <div className="report-line">
            <span className="report-line__label">Ventes</span>
            <span className="report-line__value num">{formatFCFA(view.sales)}</span>
            <span className="report-line__delta">
              {view.salesDelta === null ? '—' : formatPercent(view.salesDelta)}
            </span>
          </div>
          <div className="report-line">
            <span className="report-line__label">Dépenses</span>
            <span className="report-line__value num">{formatFCFA(view.expenses)}</span>
            <span className="report-line__delta">
              {view.expensesDelta === null ? '—' : formatPercent(view.expensesDelta)}
            </span>
          </div>
          <div className="report-line report-line--total">
            <span className="report-line__label">Ventes moins dépenses</span>
            <span className="report-line__value num">{formatFCFA(view.net)}</span>
            <span className="report-line__delta">
              {monthly
                ? 'Sur la période'
                : view.salesDelta === null
                  ? 'Pas de comparaison'
                  : `${formatPercent(view.salesDelta)} de ventes`}
            </span>
          </div>

          <div className="report-remember">
            <h3>Ce qu’il faut retenir</h3>
            <p>{view.remember}</p>
          </div>

          <p className="report-sheet__foot">{view.note}</p>
        </section>

        <div className="stack-gap">
          <section className="card card--dark" aria-labelledby="ritual-title">
            <span className="insight__badge" style={{ display: 'inline-flex' }}>
              Votre rituel du lundi
            </span>
            <h2 className="card-title" id="ritual-title" style={{ color: '#fff', marginTop: 16, fontSize: 24 }}>
              Un démarrage clair
              <br />
              pour votre semaine.
            </h2>
            <p style={{ fontSize: 12, color: '#b9d3c9', marginTop: 10, lineHeight: 1.55 }}>
              Recevez un résumé simple sur WhatsApp chaque lundi à 08:00.
            </p>
            <button
              type="button"
              className="btn btn--light btn--block"
              style={{ marginTop: 18 }}
              onClick={() => navigate('/whatsapp')}
            >
              Gérer l’envoi
              <Icon name="arrowRight" size={13} />
            </button>
          </section>

          <section className="card" aria-labelledby="prev-title">
            <h2 className="card-title" id="prev-title" style={{ fontSize: 19 }}>
              {isLive ? 'Historique' : 'Semaines précédentes'}
            </h2>
            {isLive ? (
              <div style={{ marginTop: 8 }}>
                {summaryError && (
                  <p className="tiny" role="alert" style={{ color: 'var(--danger-ink)' }}>
                    {summaryError}
                  </p>
                )}
                {weeklySummary ? (
                  <>
                    <div className="compare">
                      <div className="compare__row">
                        <span>Ventes (dont crédit)</span>
                        <span className="compare__value num">
                          {formatFCFA(weeklySummary.activity.sales_total)}
                        </span>
                      </div>
                      <div className="compare__row">
                        <span>Encaissements réels</span>
                        <span className="compare__value num">
                          {formatFCFA(weeklySummary.activity.inflow_total)}
                        </span>
                      </div>
                      <div className="compare__row">
                        <span>Décaissements</span>
                        <span className="compare__value num">
                          {formatFCFA(weeklySummary.activity.outflow_total)}
                        </span>
                      </div>
                      <div className="compare__row compare__row--total">
                        <span>Mouvement net</span>
                        <span className="compare__value num">
                          {formatFCFA(weeklySummary.activity.net_treasury_delta)}
                        </span>
                      </div>
                    </div>
                    {weeklySummary.accounts.map((account) => (
                      <div key={account.id} className="compare__row" style={{ marginTop: 8 }}>
                        <span>{account.name}</span>
                        <span className="compare__value num">
                          {account.declared_balance === null
                            ? `${formatFCFA(account.theoretical_balance)} théorique`
                            : `écart ${formatFCFA(account.difference)}`}
                        </span>
                      </div>
                    ))}
                    <p className="tiny" style={{ marginTop: 10 }}>
                      Calculé par le backend sur les opérations confirmées. Les ventes à crédit ne sont
                      pas encore de l’argent reçu.
                    </p>
                  </>
                ) : (
                  !summaryError && <p className="tiny">Chargement du résumé serveur…</p>
                )}
              </div>
            ) : (
            <div style={{ marginTop: 8 }}>
              {previousWeeks.map((w) => {
                const active = w.start === week.start
                return (
                  <button
                    type="button"
                    key={w.start}
                    className="week-list__row"
                    style={{ width: '100%', textAlign: 'left', background: 'none' }}
                    onClick={() => {
                      dispatch({ type: 'set-week', payload: w.start })
                      setMode('weekly')
                      notify('Rapport chargé', `Semaine du ${formatRange(w.start, w.end)}.`)
                    }}
                  >
                    <span>
                      <span className="week-list__date" style={{ display: 'block' }}>
                        {formatRange(w.start, w.end)}
                        {active ? ' · affichée' : ''}
                      </span>
                      <span className="week-list__sales">Ventes {formatFCFA(w.sales)}</span>
                    </span>
                    <Icon name="arrowRight" size={14} style={{ color: active ? 'var(--green-700)' : 'var(--muted)' }} />
                  </button>
                )
              })}
            </div>
            )}
          </section>
        </div>
      </div>

      <div className="grid grid--3 mt-gap">
        <Stat
          label="Solde disponible"
          value={store.balances ? formatFCFA(store.balances.cash + store.balances.tmoney + store.balances.flooz) : '—'}
          foot={store.balances ? 'Espèces + Mobile Money' : 'Soldes non exposés par l’API'}
        />
        <Stat
          label="Crédits clients"
          value={creditInfo.available ? formatFCFA(creditInfo.total) : '—'}
          foot={creditInfo.available ? `${creditInfo.overdueCount} en retard · non inclus dans le solde` : 'Endpoint crédits indisponible'}
        />
        <Stat
          label="Activité enregistrée"
          value={view.count ? `${view.count} transactions` : '—'}
          foot={
            !view.count
              ? 'Non conservé pour cette semaine'
              : monthly
                ? 'Sur la période'
                : `${stats.salesCount} ventes · ${stats.expensesCount} dépenses`
          }
        />
      </div>
    </>
  )
}
