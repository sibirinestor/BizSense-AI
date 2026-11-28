import { Icon } from '../../components/Icon.jsx'
import { formatNumber } from '../../lib/format.js'

export function AdminStatCard({ label, value, foot, icon, tone = 'ok', note }) {
  const iconName = icon || {
    ok: 'overview',
    warn: 'sparkle',
    danger: 'transactions',
    muted: 'reports',
  }[tone] || 'overview'

  return (
    <section className={`admin-kpi admin-kpi--${tone}`} aria-label={label}>
      <div className="admin-kpi__head">
        <p className="admin-kpi__label">{label}</p>
        <span className={`admin-kpi__icon ${iconName}`} aria-hidden="true">
          <Icon name={iconName} size={22} />
        </span>
      </div>
      <p className="admin-kpi__value">{formatNumber(value)}</p>
      {foot ? <p className="admin-kpi__foot">{foot}</p> : null}
      {note ? <p className="admin-kpi__note">{note}</p> : null}
    </section>
  )
}
