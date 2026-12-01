import { formatNumber } from '../../lib/format.js'

const PRESETS = [
  { label: 'Aujourd’hui', value: 1 },
  { label: '7 jours', value: 7 },
  { label: '30 jours', value: 30 },
  { label: '90 jours', value: 90 },
  { label: 'Année', value: 365 },
]

export function AdminPeriodFilter({ days, onChange, label = 'Période' }) {
  const isPreset = PRESETS.some((preset) => preset.value === days)
  return (
    <div className="admin-period" role="group" aria-label={label}>
      {PRESETS.map((preset) => (
        <button
          key={preset.value}
          type="button"
          className={`admin-period__btn${days === preset.value ? ' is-active' : ''}`}
          onClick={() => onChange(preset.value)}
          aria-pressed={days === preset.value}
        >
          {preset.label}
        </button>
      ))}
      <label className="admin-period__custom">
        <span className="sr-only">Nombre de jours personnalisé</span>
        <input
          type="number"
          min="1"
          max="365"
          value={isPreset ? '' : days}
          placeholder="Jours"
          onChange={(event) => {
            const value = Number(event.target.value)
            if (value >= 1 && value <= 365) onChange(value)
          }}
        />
      </label>
    </div>
  )
}

export function formatCount(value) {
  return formatNumber(value || 0)
}
