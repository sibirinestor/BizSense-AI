import { useMemo, useState } from 'react'
import { Icon } from '../components/Icon.jsx'
import { EmptyState, PageHeader, Pagination, SearchField, Segmented } from '../components/ui.jsx'
import { ArchivedState } from '../components/Archived.jsx'
import { useUI } from '../components/modals.jsx'
import { useRouter } from '../lib/router.jsx'
import { useMediaQuery } from '../lib/useMediaQuery.js'
import { useStore, weekStats } from '../lib/store.jsx'
import { STATUS_LABELS } from '../lib/adapters.js'
import { MOBILE_MONEY_SHORT } from '../lib/mobileMoney.js'
import {
  METHOD_LABELS,
  TYPE_LABELS,
  formatDateShort,
  formatDateTime,
  formatFCFA,
  formatSigned,
  formatWeekdayLong,
} from '../lib/format.js'

const PAGE_SIZE = 6
const CORRECTABLE_TYPES = new Set([
  'expense',
  'stock_purchase',
  'supplier_payment',
  'personal_withdrawal',
  'cash_sale',
  'mobile_money_sale',
  'internal_transfer',
])

function canCorrect(tx, isLive) {
  return (
    isLive &&
    tx.status === 'recorded' &&
    CORRECTABLE_TYPES.has(tx.backendType) &&
    !tx.saleId &&
    !tx.receivableId
  )
}

const TYPE_BADGE = {
  sale: 'badge--ok',
  expense: 'badge--neutral',
  repayment: 'badge--outline',
  credit: 'badge--neutral',
  withdrawal: 'badge--neutral',
  transfer: 'badge--neutral',
  adjustment: 'badge--neutral',
}

const TABS = [
  { value: 'all', label: 'Toutes les opérations' },
  { value: 'sale', label: 'Ventes' },
  { value: 'expense', label: 'Dépenses' },
  { value: 'repayment', label: 'Remboursements' },
]

export default function Transactions() {
  const store = useStore()
  const { transactions, isCurrentWeek, notify, isLive, dataStatus, dataError, transactionsPartial, refresh } = store
  // L6-4 : au-delà de la page backend (200), les lignes chargées peuvent
  // être incompletes — l'export CSV est désactivé plutôt que tronqué en silence.
  const partialRows = isLive && transactionsPartial
  const stats = weekStats(store)
  const { openAddTransaction, openCorrection } = useUI()
  const { navigate, query: params } = useRouter()
  const week = store.week
  const isMobile = useMediaQuery('(max-width: 860px)')

  const [tab, setTab] = useState(
    ['sale', 'expense', 'repayment'].includes(params.type) ? params.type : 'all',
  )
  const [query, setQuery] = useState('')
  const [method, setMethod] = useState(
    ['cash', 'momo', ...(isLive ? [] : ['tmoney', 'flooz'])].includes(params.method)
      ? params.method
      : 'all',
  )
  const [showFilters, setShowFilters] = useState(Boolean(params.from || params.to || params.min))
  const [from, setFrom] = useState(params.from || '')
  const [to, setTo] = useState(params.to || '')
  const [minAmount, setMinAmount] = useState(params.min || '')
  const [page, setPage] = useState(1)

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return transactions
      .filter((t) => t.date >= week.start && t.date <= week.end)
      .filter((t) =>
        tab === 'all'
          ? true
          : tab === 'sale'
            ? t.type === 'sale' || t.type === 'credit'
            : t.type === tab,
      )
      .filter((t) => {
        if (!q) return true
        const haystack = `${t.description} ${t.amount} ${METHOD_LABELS[t.method] || ''}`.toLowerCase()
        return haystack.includes(q)
      })
      .filter((t) => (method === 'all' ? true : t.method === method))
      .filter((t) => (from ? t.date >= from : true))
      .filter((t) => (to ? t.date <= to : true))
      .filter((t) => (minAmount ? t.amount >= Number(minAmount) : true))
  }, [transactions, tab, query, method, from, to, minAmount, week.start, week.end])

  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const safePage = Math.min(page, pages)
  const slice = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE)
  const activeFilters = [from, to, minAmount].filter(Boolean).length

  function update(setter) {
    return (value) => {
      setter(value)
      setPage(1)
    }
  }

  function resetFilters() {
    setFrom('')
    setTo('')
    setMinAmount('')
    setMethod('all')
    setQuery('')
    setTab('all')
    setPage(1)
  }

  function exportCsv() {
    const header = ['Date', 'Heure', 'Description', 'Type', 'Moyen', 'Montant (FCFA)', 'Statut']
    const lines = filtered.map((t) => [
      t.date,
      t.time,
      t.description,
      TYPE_LABELS[t.type] || t.type,
      METHOD_LABELS[t.method] || 'Non précisé',
      t.type === 'expense' || t.type === 'withdrawal' ? -t.amount : t.amount,
      STATUS_LABELS[t.status] || t.status,
    ])
    const csv = [header, ...lines]
      .map((row) => row.map((cell) => `"${String(cell).replace(/"/g, '""')}"`).join(';'))
      .join('\r\n')
    const blob = new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `bizsense-operations-${week.start}-${week.end}.csv`
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
    notify('Téléchargement prêt', `${filtered.length} opérations exportées.`)
  }

  if (!isLive && !isCurrentWeek) {
    return (
      <>
        <PageHeader
          eyebrow="Opérations"
          title="Chaque opération, au même endroit."
          subtitle="Ventes, dépenses et remboursements : rien ne passe inaperçu."
        />
        <ArchivedState text="Le détail des opérations de cette semaine n’est plus disponible en aperçu." />
      </>
    )
  }

  return (
    <>
      <PageHeader
        eyebrow="Opérations"
        title="Chaque opération, au même endroit."
        subtitle="Ventes, dépenses et remboursements : rien ne passe inaperçu."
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

      <div className="summary-strip">
        <div className="summary-strip__item">
          <p className="summary-strip__label">Entrées</p>
          <p className="summary-strip__value num">{formatFCFA(stats.moneyIn)}</p>
        </div>
        <div className="summary-strip__item">
          <p className="summary-strip__label">Sorties</p>
          <p className="summary-strip__value num">{formatFCFA(stats.moneyOut)}</p>
        </div>
        <div className="summary-strip__item summary-strip__item--net">
          <p className="summary-strip__label">Solde de la semaine</p>
          <p className="summary-strip__value num">
            {formatSigned(stats.moneyIn - stats.moneyOut)}
          </p>
        </div>
        <div className="summary-strip__item">
          <p className="summary-strip__label">Opérations enregistrées</p>
          <p className="summary-strip__value num">{isCurrentWeek ? stats.count : '·'}</p>
        </div>
      </div>

      {!isCurrentWeek ? (
        <div className="mt-gap">
          <ArchivedState />
        </div>
      ) : (
        <section className="card mt-gap" aria-label="Registre des opérations">
          <div className="toolbar toolbar--transactions">
            <Segmented
              options={isMobile ? TABS.map((t) => (t.value === 'all' ? { ...t, label: 'Toutes' } : t)) : TABS}
              value={tab}
              onChange={update(setTab)}
              ariaLabel="Filtrer par type"
            />
            <div className="spacer" />
            <div className="toolbar__actions">
              <button
                type="button"
                className="btn btn--soft"
                onClick={exportCsv}
                disabled={!filtered.length || partialRows}
                title={partialRows ? 'Export partiel indisponible : registre incomplet' : undefined}
              >
                <Icon name="download" size={14} />
                {partialRows ? 'Export CSV indisponible (partiel)' : 'Télécharger'}
              </button>
              <button type="button" className="btn btn--primary" onClick={() => openAddTransaction()}>
                <Icon name="plus" size={13} strokeWidth={2.4} />
                Ajouter une opération
              </button>
            </div>
          </div>

          {partialRows && (
            <p className="tiny" role="status" style={{ marginTop: 10, color: 'var(--warn-ink)' }}>
              Registre partiel : plus de 200 opérations sont chargées, la liste affichée peut
              être incomplète. L’export CSV est désactivé pour éviter un fichier tronqué.
            </p>
          )}

          <div className="filter-bar">
            <div className="toolbar__search">
              <SearchField
                value={query}
                onChange={update(setQuery)}
                placeholder="Rechercher une opération"
                label="Rechercher une opération"
              />
            </div>
            <select
              className="select toolbar__select"
              value={method}
              onChange={(e) => update(setMethod)(e.target.value)}
              aria-label="Filtrer par moyen de paiement"
              style={{ width: 208 }}
            >
              <option value="all">Tous les moyens</option>
              <option value="cash">Espèces</option>
              <option value="momo">{MOBILE_MONEY_SHORT}</option>
              {!isLive && <option value="tmoney">T-Money / Mixx by Yas</option>}
              {!isLive && <option value="flooz">Flooz (Moov Money)</option>}
            </select>
            <button
              type="button"
              className="btn btn--soft"
              onClick={() => setShowFilters((v) => !v)}
              aria-expanded={showFilters}
            >
              <Icon name="filter" size={14} />
              Filtres
              {activeFilters > 0 && (
                <span className="badge badge--lime" style={{ height: 20, padding: '0 8px', marginLeft: 2 }}>
                  {activeFilters}
                </span>
              )}
            </button>
          </div>

          {showFilters && (
            <div className="filters-panel">
              <div className="field">
                <label htmlFor="filter-from">Du</label>
                <input
                  id="filter-from"
                  className="input"
                  type="date"
                  value={from}
                  max={to || undefined}
                  onChange={(e) => update(setFrom)(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="filter-to">Au</label>
                <input
                  id="filter-to"
                  className="input"
                  type="date"
                  value={to}
                  min={from || undefined}
                  onChange={(e) => update(setTo)(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="filter-min">Montant minimum (FCFA)</label>
                <input
                  id="filter-min"
                  className="input"
                  inputMode="numeric"
                  value={minAmount}
                  onChange={(e) => update(setMinAmount)(e.target.value.replace(/[^\d]/g, ''))}
                  placeholder="Ex. : 10 000"
                />
              </div>
              <div style={{ gridColumn: '1 / -1', display: 'flex', justifyContent: 'flex-end' }}>
                <button type="button" className="btn--link" onClick={resetFilters}>
                  Réinitialiser les filtres
                </button>
              </div>
            </div>
          )}

          <div style={{ marginTop: 8 }}>
            {isLive && dataStatus === 'loading' && !transactions.length ? (
              <p className="tiny" style={{ marginTop: 16 }}>Chargement des opérations…</p>
            ) : filtered.length === 0 ? (
              <EmptyState
                title="Aucune opération ne correspond"
                text="Ajustez la recherche ou les filtres pour retrouver une opération."
                action={
                  <button type="button" className="btn btn--soft" onClick={resetFilters}>
                    Réinitialiser
                  </button>
                }
              />
            ) : isMobile ? (
              <MobileList rows={slice} isLive={isLive} onCorrect={openCorrection} />
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th style={{ width: 132 }}>Date et heure</th>
                      <th>Description</th>
                      <th style={{ width: 140 }}>Type</th>
                      <th style={{ width: 110 }}>Moyen</th>
                      <th style={{ width: 150, textAlign: 'right' }}>Montant (FCFA)</th>
                      <th style={{ width: 130 }}>Statut</th>
                      {isLive && <th style={{ width: 96 }}>Action</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {slice.map((tx) => (
                      <tr key={tx.id}>
                        <td className="muted" style={{ whiteSpace: 'nowrap' }}>
                          {formatDateTime(tx.date, tx.time)}
                        </td>
                        <td className="cell-strong">{tx.description}</td>
                        <td>
                          <span className={`badge ${TYPE_BADGE[tx.type] || 'badge--neutral'}`}>
                            {TYPE_LABELS[tx.type]}
                          </span>
                        </td>
                        <td className="muted">{METHOD_LABELS[tx.method] || 'Non précisé'}</td>
                        <td className="cell-num">
                          {tx.type === 'expense' || tx.type === 'withdrawal'
                            ? formatSigned(-tx.amount)
                            : formatSigned(tx.amount)}
                        </td>
                        <td>
                          <span className="row" style={{ gap: 7, fontSize: 12 }}>
                            <span className={`dot${tx.status === 'pending' ? ' dot--warn' : ''}`} />
                            {STATUS_LABELS[tx.status] || tx.status}
                          </span>
                        </td>
                        {isLive && (
                          <td>
                            {canCorrect(tx, isLive) ? (
                              <button
                                type="button"
                                className="btn--link"
                                onClick={() => openCorrection(tx.id)}
                              >
                                Corriger
                              </button>
                            ) : (
                              <span className="tiny muted">·</span>
                            )}
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <Pagination
            page={safePage}
            pages={pages}
            onPage={setPage}
            from={filtered.length ? (safePage - 1) * PAGE_SIZE + 1 : 0}
            to={Math.min(safePage * PAGE_SIZE, filtered.length)}
            total={filtered.length}
            noun="opérations"
          />
        </section>
      )}

      <section className="cta-band mt-gap">
        <div>
          <h2 className="cta-band__title">Votre carnet, sans les pages manquantes.</h2>
          <p className="cta-band__text">
            Enregistrez une vente en quelques secondes. Ajoutez une note, retrouvez-la quand vous en avez besoin.
          </p>
        </div>
        <button type="button" className="btn btn--primary btn--lg" onClick={() => navigate('/whatsapp')}>
          Ouvrir l’assistant WhatsApp
          <Icon name="arrowRight" size={14} />
        </button>
      </section>
    </>
  )
}

function MobileList({ rows, isLive, onCorrect }) {
  const groups = rows.reduce((acc, tx) => {
    const last = acc[acc.length - 1]
    if (last && last.date === tx.date) last.items.push(tx)
    else acc.push({ date: tx.date, items: [tx] })
    return acc
  }, [])

  return (
    <div className="tx-mobile">
      {groups.map((group) => (
        <div className="tx-group" key={group.date}>
          <p className="eyebrow tx-group__date">{formatWeekdayLong(group.date)}</p>
          {group.items.map((tx) => (
            <div className="tx-row" key={tx.id}>
              <div style={{ minWidth: 0 }}>
                <p className="tx-row__title">{tx.description}</p>
                <p className="tx-row__meta">
                  {TYPE_LABELS[tx.type]} · {formatDateShort(tx.date)}, {tx.time} ·{' '}
                  {METHOD_LABELS[tx.method] || 'Non précisé'}
                  {STATUS_LABELS[tx.status] ? ` · ${STATUS_LABELS[tx.status]}` : ''}
                </p>
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 4 }}>
                <span className="tx-row__amount num">
                  {tx.type === 'expense' || tx.type === 'withdrawal'
                    ? formatSigned(-tx.amount)
                    : formatSigned(tx.amount)}
                </span>
                {canCorrect(tx, isLive) && (
                  <button type="button" className="btn--link" onClick={() => onCorrect(tx.id)}>
                    Corriger
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      ))}
    </div>
  )
}
