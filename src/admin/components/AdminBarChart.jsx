import { formatAdminDate } from '../lib/adminDashboard.js'

function sumValues(rows) {
  return rows.reduce((total, row) => total + (row.count || 0), 0)
}

export function AdminBarChart({ title, series, empty = 'Aucune donnée sur la période.' }) {
  if (!series?.length || sumValues(series) === 0) {
    return (
      <section className="admin-panel admin-panel--empty" aria-label={title}>
        <header className="admin-panel__head"><h2>{title}</h2></header>
        <p className="admin-empty">{empty}</p>
      </section>
    )
  }

  const max = Math.max(1, ...series.map((row) => row.count || 0))
  return (
    <section className="admin-panel" aria-labelledby={`admin-bars-${title.replace(/\W+/g, '-')}`}>
      <header className="admin-panel__head">
        <h2 id={`admin-bars-${title.replace(/\W+/g, '-')}`}>{title}</h2>
        <span className="admin-meta">{formatAdminDate(series[0].date)} au {formatAdminDate(series[series.length - 1].date)}</span>
      </header>
      <ol className="admin-bars" aria-label={`${title} : journées`}>
        {series.map((row) => (
          <li key={row.date} className="admin-bars__item">
            <span className="admin-bars__bar" style={{ height: `${Math.max(2, (row.count / max) * 100)}%` }}>
              <span className="admin-bars__value">{row.count}</span>
            </span>
            <span className="admin-bars__label">{formatAdminDate(row.date)}</span>
          </li>
        ))}
      </ol>
    </section>
  )
}
