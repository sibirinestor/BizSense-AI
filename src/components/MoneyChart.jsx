import { formatNumber } from '../lib/format.js'

function niceMax(value) {
  const step = 25000
  return Math.max(step, Math.ceil(value / step) * step)
}

export function MoneyChart({ series, accentIndex = 5 }) {
  const max = niceMax(Math.max(...series.map((d) => Math.max(d.sales, d.expenses)), 1))
  const ticks = [1, 0.75, 0.5, 0.25, 0].map((f) => Math.round(max * f))

  return (
    <div className="chart">
      <div className="chart__axis" aria-hidden="true">
        {ticks.map((t) => (
          <span key={t}>{t === 0 ? '0' : `${formatNumber(t / 1000)}k`}</span>
        ))}
      </div>
      <div className="chart__plot">
        <div className="chart__lines" aria-hidden="true">
          {ticks.map((t) => (
            <span className="chart__line" key={t} />
          ))}
        </div>
        <div className="chart__bars">
          {series.map((d, i) => (
            <div className="chart__col" key={d.iso}>
              <div className="chart__pair">
                <span
                  className={`chart__bar${i === accentIndex ? ' chart__bar--accent' : ''}`}
                  style={{ height: `${Math.max((d.sales / max) * 100, 1)}%` }}
                  title={`Ventes · ${formatNumber(d.sales)} FCFA`}
                />
                <span
                  className="chart__bar chart__bar--expense"
                  style={{ height: `${Math.max((d.expenses / max) * 100, 1)}%` }}
                  title={`Dépenses · ${formatNumber(d.expenses)} FCFA`}
                />
              </div>
            </div>
          ))}
        </div>
        <div className="chart__x">
          {series.map((d, i) => (
            <span key={d.iso} className={i === accentIndex ? 'is-accent' : undefined}>
              {d.letter}
            </span>
          ))}
        </div>
      </div>
    </div>
  )
}
