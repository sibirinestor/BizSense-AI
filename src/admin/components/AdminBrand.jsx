export function AdminBrand({ tone = 'dark', compact = false }) {
  return (
    <span
      className={`admin-brand admin-brand--${tone}${compact ? ' admin-brand--compact' : ''}`}
      aria-label="BizSense AI, administration"
    >
      <span className="admin-brand__mark" aria-hidden="true">
        b.
      </span>
      <span className="admin-brand__word" aria-hidden="true">
        bizsense
      </span>
      <span className="admin-brand__ai" aria-hidden="true">
        AI
      </span>
      <span className="admin-brand__divider" aria-hidden="true" />
      <span className="admin-brand__scope" aria-hidden="true">
        Admin
      </span>
    </span>
  )
}
