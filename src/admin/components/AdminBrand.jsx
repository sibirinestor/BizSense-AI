export function AdminBrand({ tone = 'dark', compact = false }) {
  const asset = tone === 'light'
    ? 'bizsense-logo-horizontal-blanc.svg'
    : 'bizsense-logo-horizontal.svg'

  return (
    <span
      className={`admin-brand admin-brand--${tone}${compact ? ' admin-brand--compact' : ''}`}
      aria-label="BizSense AI, administration"
    >
      <img className="admin-brand__logo" src={`/brand/${asset}`} alt="BizSense AI" />
      <span className="admin-brand__divider" aria-hidden="true" />
      <span className="admin-brand__scope" aria-hidden="true">
        Admin
      </span>
    </span>
  )
}
