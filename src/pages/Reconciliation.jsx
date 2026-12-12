import { useEffect, useState } from 'react'
import { Icon } from '../components/Icon.jsx'
import { PageHeader, Skeleton, Stat } from '../components/ui.jsx'
import { ArchivedState } from '../components/Archived.jsx'
import { useStore } from '../lib/store.jsx'
import { isoDate } from '../lib/metrics.js'
import { formatDateShort, formatFCFA, formatNumber, formatSigned, formatWeekdayLong, qualityLabel } from '../lib/format.js'
import { MOBILE_MONEY_SHORT } from '../lib/mobileMoney.js'

const WALLETS = [
  { key: 'cash', label: 'Espèces' },
  { key: 'tmoney', label: 'T-Money / Mixx by Yas' },
  { key: 'flooz', label: 'Flooz (Moov Money)' },
]

const STEPS = ['Compter l’argent', 'Vérifier les écarts', 'Confirmer et enregistrer']

function clock() {
  const d = new Date()
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

export default function Reconciliation() {
  const store = useStore()
  const {
    balances,
    isCurrentWeek,
    dispatch,
    notify,
    lastClose,
    isLive,
    todayStats,
    dataError,
    dataStatus,
    refresh,
    financialAccounts,
    closes,
    financeError,
    closeAccount,
    createFinancialAccount,
    weeklySummary,
    fetchWeeklySummary,
  } = store

  const [actual, setActual] = useState({
    cash: 245000,
    tmoney: 120000,
    flooz: 65000,
  })
  const [note, setNote] = useState('')
  const [step, setStep] = useState(1)
  const [savedDifference, setSavedDifference] = useState(null)

  // Rapprochement réel : un comptage saisi par compte, une clôture par compte.
  const [liveAmounts, setLiveAmounts] = useState({})
  const [liveNotes, setLiveNotes] = useState({})
  const [liveBusy, setLiveBusy] = useState(null)
  const [liveError, setLiveError] = useState('')
  const [liveFeedback, setLiveFeedback] = useState(null)
  const today = isoDate(new Date())
  // L6-8 : pendant le chargement initial, « aucun compte » ne signifie pas
  // « caisse à préparer » — aucun CTA de création, des squelettes à la place.
  const loading = isLive && dataStatus === 'loading' && !financialAccounts.length

  useEffect(() => {
    if (!isLive) return undefined
    let active = true
    fetchWeeklySummary?.().catch(() => {
      if (active) setLiveError('')
    })
    return () => {
      active = false
    }
  }, [isLive, fetchWeeklySummary])

  async function initializeAccounts() {
    setLiveBusy('init')
    setLiveError('')
    try {
      const existing = new Set(financialAccounts.map((a) => a.accountType))
      if (!existing.has('cash')) {
        await createFinancialAccount({
          account_type: 'cash',
          name: 'Caisse espèces',
          opening_balance: 0,
          currency: 'XOF',
        })
      }
      if (!existing.has('mobile_money')) {
        await createFinancialAccount({
          account_type: 'mobile_money',
          name: MOBILE_MONEY_SHORT,
          opening_balance: 0,
          currency: 'XOF',
        })
      }
    } catch (error) {
      setLiveError(error.message || 'Impossible de créer les comptes financiers.')
    } finally {
      setLiveBusy(null)
    }
  }

  async function submitClose(account) {
    const raw = liveAmounts[account.id]
    if (raw === undefined || raw === '') {
      setLiveError(`Saisissez le solde réellement compté pour ${account.name}.`)
      return
    }
    setLiveBusy(account.id)
    setLiveError('')
    setLiveFeedback(null)
    try {
      const close = await closeAccount({
        account_id: account.id,
        close_date: today,
        declared_balance: Number(raw),
        note: (liveNotes[account.id] || '').trim() || null,
      })
      setLiveAmounts((prev) => ({ ...prev, [account.id]: '' }))
      setLiveNotes((prev) => ({ ...prev, [account.id]: '' }))
      setLiveFeedback({ accountId: account.id, difference: close.difference })
      await fetchWeeklySummary().catch(() => {
        setLiveError(
          'La clôture est enregistrée, mais le résumé de la semaine n’a pas pu être actualisé.',
        )
      })
    } catch (error) {
      setLiveError(error.message || 'La clôture n’a pas pu être enregistrée.')
    } finally {
      setLiveBusy(null)
    }
  }

  if (isLive) {
    return (
      <>
        <PageHeader
          eyebrow="Clôture"
          title="Clôturez la journée sereinement."
          subtitle="Comparez votre caisse à ce que vous avez réellement compté."
        />

        {dataError && (
          <div className="mode-banner mode-banner--error" role="alert">
            <span className="badge badge--danger">Erreur</span>
            <p>{dataError}</p>
            <button type="button" className="btn btn--soft" onClick={refresh}>
              Réessayer
            </button>
          </div>
        )}

        {financeError && (
          <div className="mode-banner mode-banner--error" role="alert">
            <span className="badge badge--danger">Caisse indisponible</span>
            <p>{financeError}</p>
            <button type="button" className="btn btn--soft" onClick={refresh}>
              Réessayer
            </button>
          </div>
        )}

        <section className="card mt-gap" aria-labelledby="formula-title">
          <h2 className="card-title" id="formula-title">
            Ce que votre caisse devrait contenir.
          </h2>
          <p className="card-sub">
            Argent attendu cumulé = solde de départ + variation de la période. Le détail des flux
            de la semaine est donné à titre informatif. Les ventes à crédit n’ajoutent rien à la
            caisse et les transferts internes ne changent pas le total.
          </p>
          {weeklySummary && (
            <>
              <div className="compare" style={{ marginTop: 12 }}>
                <div className="compare__row">
                  <span>Solde de départ de la semaine</span>
                  <span className="compare__value num">
                    {formatFCFA(weeklySummary.opening_balance_total)}
                  </span>
                </div>
                <div className="compare__row">
                  <span>Variation attendue de la période</span>
                  <span className="compare__value num">
                    {formatFCFA(weeklySummary.expected_cash_period_delta ?? 0)}
                  </span>
                </div>
                <div className="compare__row compare__row--total">
                  <span>Argent attendu (cumulé)</span>
                  <span className="compare__value num">
                    {formatFCFA(weeklySummary.expected_cash_total)}
                  </span>
                </div>
                <div className="compare__row">
                  <span>Qualité du suivi</span>
                  <span className="compare__value">{qualityLabel(weeklySummary.quality.status)}</span>
                </div>
              </div>
              <details className="mt-gap">
                <summary className="btn--link">Détail des flux de la semaine</summary>
                <div className="compare">
                  <div className="compare__row">
                    <span>Ventes encaissées + remboursements</span>
                    <span className="compare__value num">
                      {formatFCFA(
                        weeklySummary.collected_sales_total +
                          weeklySummary.repayments_received_total,
                      )}
                    </span>
                  </div>
                  <div className="compare__row">
                    <span>Dépenses + frais {MOBILE_MONEY_SHORT} + retraits</span>
                    <span className="compare__value num">
                      {formatFCFA(
                        weeklySummary.expenses_total +
                          weeklySummary.mobile_money_fees_total +
                          weeklySummary.personal_withdrawals_total,
                      )}
                    </span>
                  </div>
                </div>
              </details>
            </>
          )}
        </section>

        {loading ? (
          <div className="grid grid--3 mt-gap" aria-busy="true" aria-label="Chargement de la clôture">
            <Skeleton height={118} radius={18} />
            <Skeleton height={118} radius={18} />
            <Skeleton height={118} radius={18} />
          </div>
        ) : (
        <div className="grid grid--3 mt-gap">
          <Stat
            label="Entrées du jour"
            value={formatFCFA(todayStats.moneyIn)}
            foot="Ventes encaissées + remboursements"
          />
          <Stat
            label="Dépenses enregistrées aujourd’hui"
            value={formatFCFA(todayStats.expenses)}
            foot="Opérations du jour"
          />
          <Stat
            label="Solde du jour"
            value={formatSigned(todayStats.moneyIn - todayStats.moneyOut)}
            foot="Calculé à partir de vos opérations"
          />
        </div>
        )}

        {loading ? (
          <div className="mt-gap" aria-busy="true">
            <Skeleton height={220} radius={18} />
          </div>
        ) : financialAccounts.length === 0 ? (
          <section className="card mt-gap" aria-labelledby="live-init-title">
            <h2 className="card-title" id="live-init-title">
              Préparez votre caisse.
            </h2>
            <p className="card-sub">
              Une caisse en espèces et un compte Flooz ou T-Money suffisent pour démarrer. Votre premier
              comptage fixera le solde de départ, et l’écart sera conservé dans l’historique.
            </p>
            {liveError && (
              <p role="alert" style={{ fontSize: 12, color: 'var(--danger-ink)', fontWeight: 600 }}>
                {liveError}
              </p>
            )}
            <button
              type="button"
              className="btn btn--primary"
              style={{ marginTop: 14 }}
              onClick={initializeAccounts}
              disabled={liveBusy === 'init'}
            >
              {liveBusy === 'init' ? 'Préparation…' : 'Préparer ma caisse'}
            </button>
          </section>
        ) : (
          <>
            <section className="card mt-gap" aria-labelledby="live-close-title">
              <div className="card-head">
                <div>
                  <h2 className="card-title" id="live-close-title">
                    Clôture du jour · {formatDateShort(today)}
                  </h2>
                  <p className="card-sub">
                    Le solde attendu est calculé automatiquement. Saisissez uniquement ce que vous
                    avez réellement compté, compte par compte.
                  </p>
                </div>
              </div>

              {liveError && (
                <p role="alert" className="tiny" style={{ color: 'var(--danger-ink)', fontWeight: 600 }}>
                  {liveError}
                </p>
              )}
              {liveFeedback && (
                <div className="mode-banner" role="status" style={{ marginTop: 10 }}>
                  <span className="badge badge--ok">Clôture enregistrée</span>
                  <p>
                    {liveFeedback.difference === 0
                      ? 'Aucun écart : la clôture équilibrée est conservée dans l’historique.'
                      : `L’écart de ${formatSigned(liveFeedback.difference)} est conservé dans l’historique.`}
                  </p>
                </div>
              )}

              <div className="table-wrap" style={{ marginTop: 12 }}>
                <table className="table">
                  <thead>
                    <tr>
                      <th>Compte</th>
                      <th>Solde attendu</th>
                      <th>Montant compté</th>
                      <th>Note</th>
                      <th style={{ width: 130 }} />
                    </tr>
                  </thead>
                  <tbody>
                    {financialAccounts.map((account) => {
                      const closedToday = closes.find(
                        (c) => c.accountId === account.id && c.date === today,
                      )
                      return (
                        <tr key={account.id}>
                          <td>
                            <div className="cell-strong">{account.name}</div>
                            <div className="cell-sub">
                              {account.accountType === 'cash' ? 'Espèces' : MOBILE_MONEY_SHORT}
                              {closedToday ? ' · clôturé aujourd’hui' : ''}
                            </div>
                          </td>
                          <td className="cell-num">{formatFCFA(account.theoreticalBalance)}</td>
                          <td>
                            {closedToday ? (
                              <span className="badge badge--ok">Enregistré</span>
                            ) : (
                              <input
                                className="input num"
                                inputMode="numeric"
                                value={
                                  liveAmounts[account.id]
                                    ? formatNumber(Number(liveAmounts[account.id]))
                                    : ''
                                }
                                onChange={(e) => {
                                  const digits = e.target.value.replace(/[^\d]/g, '').slice(0, 9)
                                  setLiveAmounts((prev) => ({ ...prev, [account.id]: digits }))
                                  setLiveError('')
                                }}
                                placeholder="Montant compté"
                                aria-label={`Montant compté ${account.name}`}
                                disabled={liveBusy === account.id}
                              />
                            )}
                          </td>
                          <td>
                            {closedToday ? (
                              <span className="muted tiny">{closedToday.note || '·'}</span>
                            ) : (
                              <input
                                className="input"
                                value={liveNotes[account.id] || ''}
                                onChange={(e) =>
                                  setLiveNotes((prev) => ({ ...prev, [account.id]: e.target.value }))
                                }
                                placeholder="Facultatif"
                                aria-label={`Note ${account.name}`}
                                maxLength={200}
                                disabled={liveBusy === account.id}
                              />
                            )}
                          </td>
                          <td style={{ textAlign: 'right' }}>
                            {closedToday ? (
                              <span className={`badge ${closedToday.difference === 0 ? 'badge--ok' : 'badge--warn'}`}>
                                Écart {formatSigned(closedToday.difference)}
                              </span>
                            ) : (
                              <button
                                type="button"
                                className="btn btn--primary"
                                onClick={() => submitClose(account)}
                                disabled={liveBusy === account.id}
                              >
                                {liveBusy === account.id ? 'Clôture…' : 'Clôturer'}
                              </button>
                            )}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="card mt-gap" aria-labelledby="live-history-title">
              <h2 className="card-title" id="live-history-title">
                Dernières clôtures.
              </h2>
              <p className="card-sub">
                Chaque clôture est conservée telle quelle et ne peut plus être modifiée.
              </p>
              {closes.length === 0 ? (
                <p className="tiny" style={{ marginTop: 12 }}>
                  Aucune clôture enregistrée pour le moment.
                </p>
              ) : (
                <div className="table-wrap" style={{ marginTop: 12 }}>
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Date</th>
                        <th>Compte</th>
                        <th style={{ textAlign: 'right' }}>Attendu</th>
                        <th style={{ textAlign: 'right' }}>Compté</th>
                        <th style={{ textAlign: 'right' }}>Écart</th>
                      </tr>
                    </thead>
                    <tbody>
                      {closes.slice(0, 10).map((close) => (
                        <tr key={close.id}>
                          <td className="muted">{formatDateShort(close.date)}</td>
                          <td className="cell-strong">{close.accountName}</td>
                          <td className="cell-num">{formatFCFA(close.theoreticalBalance)}</td>
                          <td className="cell-num">{formatFCFA(close.declaredBalance)}</td>
                          <td className="cell-num">{formatSigned(close.difference)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </>
        )}
      </>
    )
  }

  if (!isCurrentWeek) {
    return (
      <>
        <PageHeader
          eyebrow="Clôture"
          title="Clôturez la journée sereinement."
          subtitle="Comparez ce que vous avez enregistré avec ce que vous avez réellement."
        />
        <ArchivedState text="La clôture porte toujours sur la journée en cours et n’est pas conservée semaine par semaine." />
      </>
    )
  }

  const expectedTotal = balances.cash + balances.tmoney + balances.flooz
  const actualTotal = Number(actual.cash || 0) + Number(actual.tmoney || 0) + Number(actual.flooz || 0)
  const difference = actualTotal - expectedTotal
  const balanced = difference === 0

  function setWallet(key, value) {
    setActual((prev) => ({ ...prev, [key]: Number(value.replace(/[^\d]/g, '')) || 0 }))
    if (step === 3) setStep(1)
  }

  function primary() {
    if (step === 1) {
      setStep(2)
      return
    }
    if (step === 2) {
      dispatch({
        type: 'confirm-close',
        payload: { balances: actual, difference, note, date: '2026-11-15', time: clock() },
      })
      setSavedDifference(difference)
      setStep(3)
      notify('Clôture enregistrée', 'Vos soldes ont été alignés sur le comptage réel.')
      return
    }
    setActual({ cash: balances.cash, tmoney: balances.tmoney, flooz: balances.flooz })
    setNote('')
    setSavedDifference(null)
    setStep(1)
  }

  function saveDraft() {
    dispatch({ type: 'touch' })
    notify('Brouillon enregistré', 'Vous pourrez reprendre ce comptage plus tard.')
  }

  const primaryLabel =
    step === 1
      ? balanced
        ? 'Vérifier la clôture'
        : `Vérifier l’écart de ${formatFCFA(Math.abs(difference))}`
      : step === 2
        ? 'Confirmer et enregistrer'
        : 'Nouvelle clôture'

  return (
    <>
      <PageHeader
        eyebrow="Clôture"
        title="Clôturez la journée sereinement."
        subtitle="Comparez ce que vous avez enregistré avec ce que vous avez réellement."
      />

      <div className="stepper" aria-label="Étapes de la clôture">
        {STEPS.map((label, i) => {
          const n = i + 1
          const state = n === step ? 'is-active' : n < step ? 'is-done' : ''
          return (
            <div key={label} style={{ display: 'contents' }}>
              <div className={`step ${state}`} aria-current={n === step ? 'step' : undefined}>
                <span className="step__num">{n < step ? <Icon name="check" size={12} strokeWidth={2.6} /> : n}</span>
                <span className="step__label">{label}</span>
              </div>
              {i < STEPS.length - 1 && (
                <span className="step__arrow" aria-hidden="true">
                  <Icon name="arrowRight" size={14} />
                </span>
              )}
            </div>
          )
        })}
      </div>

      <div className="grid grid--main mt-gap">
        <div className="stack-gap">
          <section className="card" aria-labelledby="recon-title">
            <div className="card-head">
              <div>
                <h2 className="card-title" id="recon-title">
                  Qu’y a-t-il dans votre boutique aujourd’hui ?
                </h2>
                <p className="card-sub">Clôture · {formatWeekdayLong('2026-11-15')} 2026</p>
              </div>
              <span className={`badge ${step === 3 ? 'badge--ok' : 'badge--warn'}`}>
                {step === 3 ? 'Enregistré' : 'En cours'}
              </span>
            </div>

            <div style={{ marginTop: 6 }}>
              {WALLETS.map((w) => (
                <div className="recon-row" key={w.key}>
                  <div>
                    <p className="recon-row__wallet">{w.label}</p>
                    <p className="recon-row__expected-label">Solde attendu</p>
                    <p className="recon-row__expected num">{formatFCFA(balances[w.key])}</p>
                  </div>
                  <div className="recon-input">
                    <p className="recon-input__label">Montant compté (FCFA)</p>
                    <div className="input-affix">
                      <input
                        className="input num"
                        inputMode="numeric"
                        value={actual[w.key] ? formatNumber(actual[w.key]) : ''}
                        onChange={(e) => setWallet(w.key, e.target.value)}
                        aria-label={`Montant compté ${w.label}`}
                      />
                      <span className="input-affix__unit">FCFA</span>
                    </div>
                  </div>
                </div>
              ))}
            </div>

            <div className="field" style={{ marginTop: 14 }}>
              <label htmlFor="recon-note">Pourquoi cet écart ? (facultatif)</label>
              <textarea
                id="recon-note"
                className="textarea"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Ex. : livraison payée depuis la caisse"
              />
            </div>

            {step === 3 && (
              <div className="summary-box" style={{ marginTop: 16, display: 'flex', gap: 10, alignItems: 'center' }}>
                <Icon name="check" size={18} strokeWidth={2.4} style={{ color: 'var(--green-700)' }} />
                <div>
                  <p style={{ fontSize: 12.5, fontWeight: 700 }}>Clôture enregistrée</p>
                  <p style={{ fontSize: 11.5, color: 'var(--muted)', marginTop: 1 }}>
                    {savedDifference === 0
                      ? 'Aucun écart constaté. Vos soldes sont à jour.'
                      : `Écart de ${formatFCFA(Math.abs(savedDifference || 0))} accepté et enregistré.`}
                  </p>
                </div>
              </div>
            )}
          </section>

          <section className="card" aria-label="Dernière clôture">
            <div className="card-head">
              <div>
                <h2 className="card-title" style={{ fontSize: 17 }}>
                  Dernière clôture · {formatDateShort(lastClose.date)} 2026
                </h2>
                <p className="card-sub">
                  Espèces {formatFCFA(lastClose.cash)} · Flooz + T-Money{' '}
                  {formatFCFA(lastClose.mobile)}
                </p>
              </div>
              <span className={`badge ${lastClose.balanced ? 'badge--ok' : 'badge--warn'}`}>
                {lastClose.balanced ? 'Équilibré' : `Écart ${formatFCFA(Math.abs(lastClose.difference || 0))}`}
              </span>
            </div>
            <p className="tiny" style={{ marginTop: 10 }}>
              Enregistré par {lastClose.by} à {lastClose.at}
            </p>
          </section>
        </div>

        <div className="stack-gap">
          <section className="card" aria-labelledby="diff-title">
            <h2 className="card-title" id="diff-title">
              {balanced ? 'Tout est équilibré.' : 'Un écart à vérifier.'}
            </h2>
            <p className="card-sub">
              {balanced
                ? 'Votre comptage correspond à vos enregistrements.'
                : difference < 0
                  ? 'Votre comptage est inférieur à vos enregistrements.'
                  : 'Votre comptage est supérieur à vos enregistrements.'}
            </p>

            <div className="compare" style={{ marginTop: 14 }}>
              <div className="compare__row">
                <span className="muted">Total attendu</span>
                <span className="compare__value num">{formatFCFA(expectedTotal)}</span>
              </div>
              <div className="compare__row">
                <span className="muted">Total compté</span>
                <span className="compare__value num">{formatFCFA(actualTotal)}</span>
              </div>
            </div>

            <div className="diff-box" style={{ marginTop: 14 }}>
              <span className="diff-box__label">{balanced ? 'Écart' : 'Écart de caisse'}</span>
              <span className="diff-box__value num" style={balanced ? { color: 'var(--green-700)' } : undefined}>
                {formatSigned(difference)}
              </span>
            </div>

            <p className="tiny" style={{ marginTop: 12 }}>
              {balanced
                ? 'Vous pouvez confirmer la clôture en toute confiance.'
                : 'Vérifiez les petites dépenses ou la monnaie rendue avant de confirmer.'}
            </p>
          </section>

          <section className="card card--dark" aria-label="Principe de sécurité">
            <h2 className="card-title" style={{ color: '#fff', fontSize: 19 }}>
              Pas besoin de deviner.
            </h2>
            <p style={{ fontSize: 12, color: 'var(--on-dark-muted)', marginTop: 8, lineHeight: 1.55 }}>
              Recomptez, puis vérifiez les opérations du jour. BizSense n’ajuste jamais votre solde
              sans votre accord.
            </p>
          </section>

          <section className="card" style={{ padding: 16 }}>
            <button type="button" className="btn btn--primary btn--block" onClick={primary}>
              {primaryLabel}
            </button>
            <button
              type="button"
              className="btn btn--block"
              style={{ background: 'transparent', marginTop: 4 }}
              onClick={saveDraft}
            >
              Enregistrer le brouillon
            </button>
          </section>
        </div>
      </div>
    </>
  )
}
