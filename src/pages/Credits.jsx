import { useEffect, useMemo, useState } from 'react'
import { Icon } from '../components/Icon.jsx'
import { EmptyState, PageHeader, Pagination, SearchField, Segmented, Stat } from '../components/ui.jsx'
import { ArchivedState } from '../components/Archived.jsx'
import { useUI } from '../components/modals.jsx'
import { useRouter } from '../lib/router.jsx'
import { useMediaQuery } from '../lib/useMediaQuery.js'
import { creditsStats, useStore } from '../lib/store.jsx'
import {
  formatDateShort,
  formatFCFA,
  formatSigned,
  toDate,
} from '../lib/format.js'

const PAGE_SIZE = 5
const TODAY = toDate('2026-11-15')

function daysLate(dueDate) {
  const diff = Math.round((TODAY - toDate(dueDate)) / 86400000)
  return diff
}

export default function Credits() {
  const store = useStore()
  const { credits, isCurrentWeek, dispatch, notify, business, isLive, dataError, refresh } = store
  const stats = creditsStats(store)
  const { openRepayment, openAddTransaction } = useUI()
  const isMobile = useMediaQuery('(max-width: 860px)')
  const { query: params, navigate } = useRouter()

  const [tab, setTab] = useState(['overdue', 'upcoming'].includes(params.status) ? params.status : 'all')
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(1)
  const [selectedId, setSelectedId] = useState(credits[0]?.id)

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return credits
      .filter((c) => (tab === 'all' ? true : tab === 'overdue' ? c.status === 'overdue' : c.status === 'upcoming'))
      .filter((c) => (q ? `${c.name} ${c.phone}`.toLowerCase().includes(q) : true))
  }, [credits, tab, query])

  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const safePage = Math.min(page, pages)
  const slice = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE)

  const selected =
    filtered.find((c) => c.id === selectedId) ||
    credits.find((c) => c.id === selectedId) ||
    filtered[0] ||
    credits[0]

  useEffect(() => {
    if (filtered.length && !filtered.some((c) => c.id === selectedId)) {
      setSelectedId(filtered[0].id)
    }
  }, [filtered, selectedId])

  function changeTab(next) {
    setTab(next)
    setPage(1)
  }

  function remind(credit) {
    dispatch({ type: 'remind', payload: credit.id })
    notify('Rappel préparé', `Un message WhatsApp sera proposé pour ${credit.name}.`)
  }

  if (isLive) {
    return (
      <>
        <PageHeader
          eyebrow="Crédits clients"
          title="De bonnes relations. Des comptes clairs."
          subtitle="Les créances réelles de votre commerce, calculées par le backend."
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

        {store.financeError && (
          <div className="mode-banner mode-banner--error" role="alert">
            <span className="badge badge--danger">Crédits indisponibles</span>
            <p>{store.financeError}</p>
            <button type="button" className="btn btn--soft" onClick={refresh}>
              Réessayer
            </button>
          </div>
        )}

        <div className="grid grid--3 mt-gap">
          <Stat
            label="Créances en cours"
            value={formatFCFA(stats.total)}
            foot={`${stats.count} client${stats.count > 1 ? 's' : ''}`}
          />
          <Stat
            label="En retard"
            value={formatFCFA(stats.overdueTotal)}
            foot={`${stats.overdueCount} client${stats.overdueCount > 1 ? 's' : ''} à relancer`}
          />
          <Stat
            label="Remboursé cette semaine"
            value={formatFCFA(stats.repaidThisWeek)}
            foot="Encaissements enregistrés"
          />
        </div>

        <section className="card mt-gap" aria-labelledby="live-credits-title">
          <div className="card-head">
            <div>
              <h2 className="card-title" id="live-credits-title">
                Ce qui reste dû, client par client.
              </h2>
              <p className="card-sub">
                Chaque remboursement met à jour la créance, le compte financier et la transaction.
              </p>
            </div>
            <button
              type="button"
              className="btn btn--soft"
              onClick={() => navigate('/whatsapp')}
            >
              Enregistrer une vente
            </button>
          </div>

          {credits.length === 0 ? (
            <EmptyState
              icon="users"
              title="Aucune créance en cours"
              text="Les ventes à crédit confirmées par l’assistant apparaîtront ici avec leur reste dû réel."
              action={
                <button type="button" className="btn btn--primary" onClick={() => navigate('/whatsapp')}>
                  Ouvrir l’assistant
                </button>
              }
            />
          ) : (
            <div className="table-wrap" style={{ marginTop: 12 }}>
              <table className="table">
                <thead>
                  <tr>
                    <th>Client</th>
                    <th>Échéance</th>
                    <th>Statut</th>
                    <th style={{ textAlign: 'right' }}>Reste dû</th>
                    <th style={{ width: 130 }} />
                  </tr>
                </thead>
                <tbody>
                  {credits.map((c) => (
                    <tr key={c.id}>
                      <td>
                        <div className="cell-strong">{c.name}</div>
                        <div className="cell-sub">
                          {c.paidAmount > 0
                            ? `${formatFCFA(c.paidAmount)} déjà réglés`
                            : 'Aucun remboursement'}
                        </div>
                      </td>
                      <td className="muted">{formatDateShort(c.dueDate)}</td>
                      <td>
                        <span className={`badge ${c.status === 'overdue' ? 'badge--warn' : 'badge--ok'}`}>
                          {c.status === 'overdue' ? 'En retard' : 'À venir'}
                        </span>
                      </td>
                      <td className="cell-strong num">{formatFCFA(c.balance)}</td>
                      <td style={{ textAlign: 'right' }}>
                        <button
                          type="button"
                          className="btn btn--primary"
                          onClick={() => openRepayment(c.id)}
                        >
                          Encaisser
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {store.pendingSales.length > 0 && (
          <p className="tiny" style={{ marginTop: 14 }}>
            {store.pendingSales.length} vente(s) attendent encore votre confirmation avant de produire
            une créance définitive.
          </p>
        )}
      </>
    )
  }

  if (!isCurrentWeek) {
    return (
      <>
        <PageHeader
          eyebrow="Crédits clients"
          title="De bonnes relations. Des comptes clairs."
          subtitle="Sachez qui vous doit quoi, et relancez avec bienveillance."
        />
        <ArchivedState text="Le suivi nominatif des crédits reflète la situation actuelle : il n’est pas conservé semaine par semaine." />
      </>
    )
  }

  return (
    <>
      <PageHeader
        eyebrow="Crédits clients"
        title="De bonnes relations. Des comptes clairs."
        subtitle="Sachez qui vous doit quoi, et relancez avec bienveillance."
      />

      <div className="grid grid--3 credits-stats">
        <div className="stat" style={{ minHeight: 0 }}>
          <span className="stat__label">Créances en cours</span>
          <span className="stat__value num">{formatFCFA(stats.total)}</span>
          <span className="stat__foot">Réparties sur {stats.count} clients</span>
        </div>
        <div className="stat stat--cream" style={{ minHeight: 0 }}>
          <span className="stat__label">En retard</span>
          <span className="stat__value num" style={{ color: 'var(--danger)' }}>
            {formatFCFA(stats.overdueTotal)}
          </span>
          <span className="stat__foot">
            {stats.overdueCount} {stats.overdueCount > 1 ? 'clients à relancer' : 'client à relancer'}
          </span>
        </div>
        <div className="stat" style={{ minHeight: 0 }}>
          <span className="stat__label">Remboursé cette semaine</span>
          <span className="stat__value num">{formatFCFA(stats.repaidThisWeek)}</span>
          <span className="stat__foot">Chaque remboursement compte</span>
        </div>
      </div>

      <div className="grid grid--main mt-gap">
        <section className="card" aria-label="Liste des crédits clients">
          <div className="card-head card-head--stack">
            <div>
              <h2 className="card-title">Une vision claire de ce qui est dû.</h2>
              <p className="card-sub">Relancez avec bienveillance. Gardez une trace de chaque remboursement.</p>
            </div>
            <button
              type="button"
              className="btn btn--primary"
              onClick={() => openAddTransaction({ type: 'credit' })}
            >
              <Icon name="plus" size={13} strokeWidth={2.4} />
              Nouveau crédit
            </button>
          </div>

          <div className="filter-bar">
            <Segmented
              options={[
                { value: 'all', label: 'Tous les clients', count: stats.count },
                { value: 'overdue', label: 'En retard', count: stats.overdueCount, tone: 'cream' },
                { value: 'upcoming', label: 'À venir', count: stats.upcomingCount },
              ]}
              value={tab}
              onChange={changeTab}
              ariaLabel="Filtrer les crédits"
            />
          </div>

          <div className="filter-bar" style={{ marginTop: 12 }}>
            <SearchField
              value={query}
              onChange={(v) => {
                setQuery(v)
                setPage(1)
              }}
              placeholder="Rechercher un client ou un numéro"
              label="Rechercher un client"
            />
          </div>

          {filtered.length === 0 ? (
            <EmptyState
              title="Aucun client trouvé"
              text="Essayez un autre nom ou un autre numéro de téléphone."
              action={
                <button
                  type="button"
                  className="btn btn--soft"
                  onClick={() => {
                    setQuery('')
                    setTab('all')
                  }}
                >
                  Réinitialiser
                </button>
              }
            />
          ) : isMobile ? (
            <div className="credit-mobile">
              {slice.map((c) => (
                <button
                  type="button"
                  key={c.id}
                  className="credit-mobile__row"
                  onClick={() => setSelectedId(c.id)}
                >
                  <div style={{ minWidth: 0, textAlign: 'left' }}>
                    <p className="credit-mobile__name">{c.name}</p>
                    <p
                      className="credit-mobile__meta"
                      style={{ color: c.status === 'overdue' ? 'var(--danger-ink)' : 'var(--muted)' }}
                    >
                      Échéance {formatDateShort(c.dueDate)}
                      {c.status === 'overdue' ? ' · En retard' : ''}
                    </p>
                  </div>
                  <div className="row" style={{ gap: 6 }}>
                    <span className="num" style={{ fontWeight: 800, fontSize: 14 }}>
                      {formatFCFA(c.balance)}
                    </span>
                    <Icon name="chevronRight" size={13} style={{ color: 'var(--muted-2)' }} />
                  </div>
                </button>
              ))}
            </div>
          ) : (
            <div className="table-wrap" style={{ marginTop: 4 }}>
              <table className="table">
                <thead>
                  <tr>
                    <th>Client</th>
                    <th style={{ width: 150 }}>Solde (FCFA)</th>
                    <th style={{ width: 110 }}>Échéance</th>
                    <th style={{ width: 120 }}>Statut</th>
                  </tr>
                </thead>
                <tbody>
                  {slice.map((c) => (
                    <tr
                      key={c.id}
                      className={selected?.id === c.id ? 'is-selected' : undefined}
                      onClick={() => setSelectedId(c.id)}
                      style={{ cursor: 'pointer' }}
                    >
                      <td>
                        <div className="cell-strong">{c.name}</div>
                        <div className="cell-sub">{c.phone}</div>
                      </td>
                      <td className="cell-strong num">{formatFCFA(c.balance)}</td>
                      <td className="muted">{formatDateShort(c.dueDate)}</td>
                      <td>
                        <span className={`badge ${c.status === 'overdue' ? 'badge--warn' : 'badge--ok'}`}>
                          {c.status === 'overdue' ? 'En retard' : 'À venir'}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <Pagination
            page={safePage}
            pages={pages}
            onPage={setPage}
            from={filtered.length ? (safePage - 1) * PAGE_SIZE + 1 : 0}
            to={Math.min(safePage * PAGE_SIZE, filtered.length)}
            total={filtered.length}
            noun="clients"
          />
        </section>

        {selected && (
          <section className="card detail" aria-label={`Détail du crédit de ${selected.name}`}>
            <span className="badge badge--neutral" style={{ alignSelf: 'flex-start' }}>
              Détail client
            </span>
            <h2 className="detail__name">{selected.name}</h2>
            <p className="detail__contact">
              {selected.phone} · {selected.neighborhood}
            </p>
            <hr className="divider" style={{ marginTop: 18 }} />

            <p className="detail__balance-label">Solde restant</p>
            <p className="detail__balance num">{formatFCFA(selected.balance)}</p>
            {selected.status === 'overdue' ? (
              <span className="badge badge--warn" style={{ alignSelf: 'flex-start', marginTop: 10 }}>
                {daysLate(selected.dueDate) > 0
                  ? `${daysLate(selected.dueDate)} jours de retard`
                  : 'Échéance aujourd’hui'}
              </span>
            ) : (
              <span className="badge badge--ok" style={{ alignSelf: 'flex-start', marginTop: 10 }}>
                Échéance le {formatDateShort(selected.dueDate)}
              </span>
            )}

            <div className="detail__actions">
              <button
                type="button"
                className="btn btn--primary btn--block"
                onClick={() => openRepayment(selected.id)}
              >
                <Icon name="plus" size={13} strokeWidth={2.4} />
                Enregistrer un remboursement
              </button>
              <button
                type="button"
                className="btn btn--soft btn--block"
                onClick={() => remind(selected)}
                disabled={selected.reminded}
              >
                <Icon name="whatsapp" size={15} />
                {selected.reminded ? 'Rappel préparé' : 'Envoyer un rappel WhatsApp'}
              </button>
            </div>

            <div className="activity">
              <p className="section-title" style={{ fontSize: 15 }}>
                Activité récente
              </p>
              {selected.activity.slice(0, 4).map((a, i) => (
                <div className="activity__row" key={`${a.date}-${i}`}>
                  <div>
                    <p className="activity__date">{formatDateShort(a.date)}</p>
                    <p>{a.label}</p>
                  </div>
                  <span
                    className="activity__amount num"
                    style={{ color: a.amount < 0 ? 'var(--ok-ink)' : 'var(--ink)' }}
                  >
                    {formatSigned(a.amount)}
                  </span>
                </div>
              ))}
            </div>

            <p className="tiny" style={{ marginTop: 18 }}>
              Les rappels ne sont envoyés qu’avec votre accord.
            </p>
          </section>
        )}
      </div>

      <section className="cta-band mt-gap" style={{ background: 'var(--cream)' }}>
        <div>
          <h2 className="cta-band__title">Un petit rappel peut aider.</h2>
          <p className="cta-band__text" style={{ color: 'var(--warn-ink)' }}>
            Revoyez les {stats.overdueCount} clients en retard avant d’envoyer un message personnel.
            {business.name} garde la main sur chaque envoi.
          </p>
        </div>
        <button
          type="button"
          className="btn btn--primary btn--lg"
          onClick={() => {
            setTab('overdue')
            setPage(1)
            const first = credits.find((c) => c.status === 'overdue')
            if (first) setSelectedId(first.id)
          }}
        >
          Voir les retards
          <Icon name="arrowRight" size={14} />
        </button>
      </section>
    </>
  )
}
