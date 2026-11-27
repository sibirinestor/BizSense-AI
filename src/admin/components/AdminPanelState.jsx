import { Icon } from '../../components/Icon.jsx'

export function AdminPanelState({ title, message, tone = 'muted', actionLabel, onAction }) {
  const iconName = tone === 'danger' ? 'transactions' : tone === 'warn' ? 'sparkle' : 'reports'
  return (
    <section className={`admin-panel admin-panel--state admin-panel--${tone}`} aria-label={title}>
      <header className="admin-panel__head">
        <h2>{title}</h2>
      </header>
      <p className="admin-empty">{message}</p>
      {actionLabel ? (
        <button type="button" className="admin-btn admin-btn--ghost" onClick={onAction}>
          <Icon name={iconName} size={15} />
          {actionLabel}
        </button>
      ) : null}
    </section>
  )
}
