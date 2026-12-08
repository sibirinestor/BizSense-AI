import { useState } from 'react'
import { Icon } from '../components/Icon.jsx'
import { MoneyChart } from '../components/MoneyChart.jsx'
import ShopPhoto from '../components/ShopPhoto.jsx'
import { PageHeader, Skeleton, Stat } from '../components/ui.jsx'
import { ArchivedBanner, ArchivedState } from '../components/Archived.jsx'
import { useUI } from '../components/modals.jsx'
import { useRouter } from '../lib/router.jsx'
import { MOBILE_MONEY_SHORT } from '../lib/mobileMoney.js'
import {
  availableBalance,
  creditsStats,
  dailySeries,
  mobileMoney,
  useStore,
  weekStats,
} from '../lib/store.jsx'
import { bestSalesDay } from '../lib/metrics.js'
import { formatDateShort, formatFCFA, formatNumber, formatPercent, formatRange, formatSigned } from '../lib/format.js'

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

export default function Overview() {
  const store = useStore()
  const {
    business,
    user,
    balances,
    transactions,
    week,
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
    refresh,
    notify,
  } = store
  const stats = weekStats(store)
  const credits = creditsStats(store)
  const series = dailySeries(store)
  const { navigate } = useRouter()
  const { openAddTransaction } = useUI()
  const [acting, setActing] = useState(null)

  const firstName = user.name.split(' ')[0]
  const available = availableBalance(store)
  const mobile = mobileMoney(store)
  const latest = transactions.slice(0, 3)
  const best = bestSalesDay(transactions, week.start, week.end)
  const loading = isLive && dataStatus === 'loading' && !transactions.length
  const shopPlace = [business.neighborhood, business.city]
    .filter((value) => value && value !== 'Non renseigné')
    .join(' · ')

  // Le solde n’est affiché que lorsqu’un compte financier réel existe.
  // Sinon, on montre le flux net de la semaine, clairement identifié.
  const showAvailable = isCurrentWeek && (!isLive || financialAccounts.length > 0)
  const headlineLabel = showAvailable
    ? 'Solde disponible'
    : isCurrentWeek
      ? 'Solde de la semaine'
      : 'Résultat de la semaine'
  const headlineValue = showAvailable ? available : stats.net
  const headlineCaption = showAvailable
    ? 'Espèces, Flooz, T-Money et Orange Money, hors crédits clients'
    : isCurrentWeek
      ? 'Ventes moins dépenses, hors crédits clients'
      : 'Ventes moins dépenses · détail indisponible'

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

  return (
    <>
      <PageHeader
        eyebrow="Votre semaine en un coup d’œil"
        title={`Bonjour, ${firstName}.`}
        subtitle={`Voici comment se porte ${business.name} cette semaine.`}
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

      {isLive && financeError && (
        <div className="mode-banner mode-banner--error" role="alert">
          <span className="badge badge--danger">Finance indisponible</span>
          <p>{financeError}</p>
          <button type="button" className="btn btn--soft" onClick={refresh}>
            Réessayer
          </button>
        </div>
      )}

      {!isCurrentWeek && (
        <ArchivedBanner onBack={() => dispatch({ type: 'set-week', payload: '2026-11-09' })} />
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
              <span className="balance__amount num">
                {headlineValue === null ? '·' : formatNumber(headlineValue)}
              </span>
              <span className="balance__unit">{headlineValue === null ? '' : 'FCFA'}</span>
            </div>
            <div className="balance__meta">
              {isCurrentWeek ? (
                <>
                  <span
                    className={`delta${stats.salesDelta !== null && stats.salesDelta < 0 ? ' delta--down' : ''}`}
                  >
                    <Icon
                      name={stats.salesDelta !== null && stats.salesDelta < 0 ? 'arrowDown' : 'arrowUp'}
                      size={10}
                      strokeWidth={2.6}
                    />
                    {stats.salesDelta === null
                      ? 'Semaine en cours'
                      : `${formatPercent(stats.salesDelta)} vs semaine dernière`}
                  </span>
                  <span className="balance__caption">{headlineCaption}</span>
                </>
              ) : (
                <>
                  <span className="badge" style={{ background: 'rgba(255,255,255,.12)', color: '#dbeadf' }}>
                    {week.label}
                  </span>
                  <span className="balance__caption">{headlineCaption}</span>
                </>
              )}
            </div>
          </section>

          <Stat
            label={showAvailable ? 'Espèces' : 'Reçu'}
            value={formatNumber(showAvailable ? balances.cash : stats.moneyIn)}
            unit="FCFA"
            foot={showAvailable ? 'Dernier comptage' : 'Sur la semaine'}
          />
          <Stat
            label={showAvailable ? 'Flooz + T-Money' : 'Dépensé'}
            value={formatNumber(showAvailable ? mobile : stats.moneyOut)}
            unit="FCFA"
            foot={showAvailable ? 'T-Money + Flooz' : 'Sur la semaine'}
          />
        </div>
      )}

      <div className="grid grid--4 mt-gap">
        <Stat
          label="Ventes de la semaine"
          value={formatNumber(stats.sales)}
          unit="FCFA"
          foot={
            stats.creditSales > 0
              ? `Dont ${formatNumber(stats.creditSales)} FCFA à crédit`
              : stats.salesDelta === null
                ? isLive
                  ? 'Pas de semaine précédente comparable'
                  : 'Semaine en cours'
                : `${formatPercent(stats.salesDelta)} vs semaine dernière`
          }
          footTone={stats.salesDelta === null ? undefined : stats.salesDelta >= 0 ? 'up' : 'down'}
        />
        <Stat
          label="Dépenses de la semaine"
          value={formatNumber(stats.expenses)}
          unit="FCFA"
          foot={
            stats.expensesDelta === null ? 'Semaine en cours' : `${formatPercent(stats.expensesDelta)} vs semaine dernière`
          }
          footTone={stats.expensesDelta === null ? undefined : stats.expensesDelta >= 0 ? 'down' : 'up'}
        />
        {isLive ? (
          <Stat
            label="Crédits clients"
            value={formatNumber(credits.total)}
            unit="FCFA"
            foot={`${credits.count} client${credits.count > 1 ? 's' : ''} · ${credits.overdueCount} en retard`}
          />
        ) : isCurrentWeek ? (
          <Stat
            label="Crédits clients"
            value={formatNumber(credits.total)}
            unit="FCFA"
            foot={`${credits.count} clients · ${credits.overdueCount} en retard`}
          />
        ) : (
          <Stat label="Crédits clients" value="·" foot="Détail indisponible" />
        )}
        {isCurrentWeek ? (
          <Stat
            label="Opérations"
            value={stats.count}
            foot={`${stats.salesCount} vente${stats.salesCount > 1 ? 's' : ''} · ${stats.expensesCount} dépense${stats.expensesCount > 1 ? 's' : ''} · ${stats.repaymentCount} remboursement${stats.repaymentCount > 1 ? 's' : ''}`}
          />
        ) : (
          <Stat label="Opérations" value="·" foot="Détail indisponible" />
        )}
      </div>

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

      <div className="grid grid--main mt-gap">
        <section className="card" aria-labelledby="chart-title">
          <div className="chart-head">
            <div>
              <h2 className="card-title" id="chart-title">
                Ce qui entre. Ce qui sort.
              </h2>
              <p className="card-sub">
                Activité quotidienne · {formatRange(week.start, week.end)}
              </p>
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
          {isCurrentWeek ? (
            <MoneyChart series={series} accentIndex={5} />
          ) : (
            <div style={{ marginTop: 12 }}>
              <ArchivedState title="Graphique indisponible" text="Le détail quotidien de cette semaine n’est plus disponible." />
            </div>
          )}
        </section>

        <section className="insight" aria-labelledby="insight-title">
          <span className="insight__badge">
            <Icon name="sparkle" size={11} strokeWidth={2.2} style={{ display: 'inline', verticalAlign: '-1px', marginRight: 4 }} />
            {isLive ? 'Le constat' : 'Analyse BizSense'}
          </span>
          <h2 className="insight__title" id="insight-title">
            {stats.sales > 0 ? (
              <>
                Une semaine
                <br />
                {stats.net >= 0 ? 'sous contrôle.' : 'à surveiller.'}
              </>
            ) : (
              <>
                Rien
                <br />
                d’enregistré.
              </>
            )}
          </h2>
          <p className="insight__text">
            {stats.sales > 0
              ? isLive && stats.creditSales > 0
                ? `${formatFCFA(stats.sales)} de ventes enregistrées, dont ${formatFCFA(stats.creditSales)} à crédit non encore encaissés, pour ${formatFCFA(stats.expenses)} de dépenses.${
                    best
                      ? ` Meilleure journée : ${formatDateShort(best.iso)} avec ${formatFCFA(best.amount)} de ventes.`
                      : ''
                  }`
                : `Il vous reste ${formatFCFA(stats.net)} après ${formatFCFA(stats.expenses)} de dépenses.${
                    best
                      ? ` Meilleure journée : ${formatDateShort(best.iso)} avec ${formatFCFA(best.amount)} de ventes.`
                      : ''
                  }`
              : isLive
                ? 'Aucune vente enregistrée sur la période. Envoyez un message à l’assistant pour enregistrer votre première opération.'
                : 'Aucune vente enregistrée sur cette semaine d’aperçu.'}
          </p>
          <button
            type="button"
            className="btn"
            onClick={() => navigate(stats.sales > 0 ? '/analyses' : '/whatsapp')}
          >
            {stats.sales > 0 ? 'Voir mes analyses' : 'Ouvrir l’assistant'}
            <Icon name="arrowRight" size={14} />
          </button>
        </section>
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

          {isCurrentWeek ? (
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
    </>
  )
}
