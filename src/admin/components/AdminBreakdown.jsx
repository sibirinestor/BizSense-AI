import { formatNumber } from '../../lib/format.js'

export function AdminBreakdown({ title, items, empty = 'Aucune donnée disponible.' }) {
  if (!items?.length || items.every((item) => !(item.value || 0))) {
    return (
      <section className="admin-panel admin-panel--empty" aria-label={title}>
        <header className="admin-panel__head"><h2>{title}</h2></header>
        <p className="admin-empty">{empty}</p>
      </section>
    )
  }

  const total = items.reduce((sum, item) => sum + (item.value || 0), 0)

  return (
    <section className="admin-panel" aria-labelledby={`admin-break-${title.replace(/\W+/g, '-')}`}>
      <header className="admin-panel__head">
        <h2 id={`admin-break-${title.replace(/\W+/g, '-')}`}>{title}</h2>
        <span className="admin-meta">{formatNumber(total)} au total</span>
      </header>
      <ol className="admin-breakdown" aria-label={`${title} : répartition`}>
        {items.map((item) => {
          const width = total > 0 ? `${Math.min(100, Math.max(0, (item.value / total) * 100)).toFixed(1)}%` : '0%'
          return (
            <li key={item.name} className="admin-breakdown__row">
              <div className="admin-breakdown__head">
                <span className="admin-breakdown__label">{item.label || item.name}</span>
                <span className="admin-breakdown__value">{formatNumber(item.value || 0)}</span>
              </div>
              <div className="admin-breakdown__track" role="presentation">
                <div className="admin-breakdown__bar" style={{ width }} aria-hidden="true" />
              </div>
            </li>
          )
        })}
      </ol>
    </section>
  )
}
