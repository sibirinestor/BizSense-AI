import { Icon } from './Icon.jsx'
import { EmptyState } from './ui.jsx'
import { useStore } from '../lib/store.jsx'

export function ArchivedBanner({ onBack }) {
  return (
    <div
      className="card"
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: 14,
        padding: '14px 18px',
        marginBottom: 20,
        background: 'var(--cream)',
      }}
    >
      <span className="empty__icon" style={{ width: 34, height: 34, marginBottom: 0, background: 'var(--cream-deep)', color: 'var(--warn-ink)' }}>
        <Icon name="calendar" size={16} />
      </span>
      <div style={{ flex: 1, minWidth: 200 }}>
        <p style={{ fontSize: 12.5, fontWeight: 700 }}>Semaine archivée</p>
        <p style={{ fontSize: 11.5, color: 'var(--warn-ink)', marginTop: 1 }}>
          Les totaux sont conservés. Le détail des opérations n’est plus disponible.
        </p>
      </div>
      <button type="button" className="btn btn--soft btn--sm" onClick={onBack}>
        Semaine en cours
      </button>
    </div>
  )
}

export function ArchivedState({ title = 'Détail non conservé', text }) {
  const { dispatch, week } = useStore()
  return (
    <div className="card">
      <EmptyState
        icon="calendar"
        title={title}
        text={
          text ||
          `Le détail des opérations de la ${week.label.toLowerCase()} n’est plus disponible. Les totaux restent consultables dans les rapports.`
        }
        action={
          <button
            type="button"
            className="btn btn--primary"
            onClick={() => dispatch({ type: 'set-week', payload: '2026-11-09' })}
          >
            Revenir à la semaine en cours
          </button>
        }
      />
    </div>
  )
}
