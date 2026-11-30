import { useEffect, useRef, useState } from 'react'
import { Icon } from '../../components/Icon.jsx'

/**
 * Dialogue de confirmation pour une action administrative sensible.
 * Le bouton reste désactivé tant que `canConfirm` est faux.
 */
export function AdminActionDialog({
  open,
  title,
  description,
  confirmLabel = 'Confirmer',
  canConfirm = true,
  pending = false,
  error = null,
  onCancel,
  onConfirm,
  children,
}) {
  const [submitting, setSubmitting] = useState(false)
  const cancelRef = useRef(onCancel)
  const confirmRef = useRef(onConfirm)

  useEffect(() => { cancelRef.current = onCancel }, [onCancel])
  useEffect(() => { confirmRef.current = onConfirm }, [onConfirm])

  useEffect(() => {
    if (!open) return undefined
    const onKeyDown = (event) => {
      if (event.key === 'Escape' && !submitting && !pending) cancelRef.current()
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [open, submitting, pending])

  if (!open) return null

  const busy = submitting || pending

  async function handleSubmit(event) {
    event.preventDefault()
    if (busy || !canConfirm) return
    setSubmitting(true)
    try {
      await confirmRef.current()
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="admin-modal" role="presentation">
      <button
        type="button"
        className="admin-modal__scrim"
        aria-label="Fermer la fenêtre"
        onClick={() => !busy && cancelRef.current()}
      />
      <section className="admin-modal__panel" role="dialog" aria-modal="true" aria-labelledby="admin-action-title">
        <header className="admin-modal__head">
          <h2 id="admin-action-title">{title}</h2>
          <button
            type="button"
            className="admin-modal__close"
            aria-label="Fermer"
            onClick={() => cancelRef.current()}
            disabled={busy}
          >
            <Icon name="close" size={20} />
          </button>
        </header>
        {description ? <p className="admin-modal__description">{description}</p> : null}
        {error ? (
          <div className="admin-alert" role="alert">
            <Icon name="help" size={17} />
            <p>{error}</p>
          </div>
        ) : null}
        <form onSubmit={handleSubmit} className="admin-modal__form">
          {children}
          <div className="admin-modal__actions">
            <button type="button" className="admin-btn admin-btn--ghost" onClick={() => cancelRef.current()} disabled={busy}>
              Annuler
            </button>
            <button type="submit" className="admin-btn admin-btn--primary" disabled={!canConfirm || busy}>
              {busy ? (
                <>
                  <span className="admin-spinner admin-spinner--sm" aria-hidden="true" />
                  Traitement…
                </>
              ) : confirmLabel}
            </button>
          </div>
        </form>
      </section>
    </div>
  )
}
