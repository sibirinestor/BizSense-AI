import { AdminBrand } from './AdminBrand.jsx'

export function AdminResultPage({ code, title, description, children }) {
  return (
    <div className="admin-result">
      <header className="admin-result__head">
        <AdminBrand />
      </header>

      <main className="admin-result__card">
        <p className="admin-result__code" aria-hidden="true">
          {code}
        </p>
        <p className="admin-eyebrow">Administration</p>
        <h1>{title}</h1>
        <p className="admin-result__text">{description}</p>
        <div className="admin-result__actions">{children}</div>
      </main>

      <footer className="admin-result__foot">BizSense AI · Administration de la plateforme</footer>
    </div>
  )
}
