import { AdminBrand } from './AdminBrand.jsx'

export function AdminGate({ title, text, busy = false, tone = 'status', children }) {
  const isError = tone === 'error'

  return (
    <div className="admin-gate">
      <section
        className={`admin-gate__card${isError ? ' admin-gate__card--error' : ''}`}
        role={isError ? 'alert' : 'status'}
        aria-live={isError ? 'assertive' : 'polite'}
        aria-busy={busy || undefined}
      >
        <AdminBrand />
        {busy && <span className="admin-spinner" aria-hidden="true" />}
        <h1>{title}</h1>
        <p>{text}</p>
        {children ? <div className="admin-gate__actions">{children}</div> : null}
      </section>
    </div>
  )
}
