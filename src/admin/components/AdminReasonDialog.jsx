import { useEffect, useRef, useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { cleanMerchantReason } from '../lib/adminMerchants.js'

/**
 * Confirmation explicite pour une action de statut. La soumission reste
 * désactivée tant que la case de confirmation et le motif ne sont pas valides.
 */
export function AdminReasonDialog({ open, title, description, consequences, confirmLabel, onCancel, onConfirm }) {
  const [reason, setReason] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)
  const busyRef = useRef(false)
  const reasonRef = useRef(null)
  const onCancelRef = useRef(onCancel)

  useEffect(() => {
    onCancelRef.current = onCancel
  }, [onCancel])

  useEffect(() => {
    if (!open) return undefined
    setReason('')
    setConfirmed(false)
    setSubmitting(false)
    setError(null)
    busyRef.current = false
    reasonRef.current?.focus()

    function onKeyDown(event) {
      if (event.key === 'Escape' && !busyRef.current) onCancelRef.current()
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [open])

  if (!open) return null

  let reasonError = null
  if (reason.trim()) {
    try {
      cleanMerchantReason(reason)
    } catch (validationError) {
      reasonError = validationError.message
    }
  }
  const canSubmit = Boolean(reason.trim()) && !reasonError && confirmed && !submitting

  async function handleSubmit(event) {
    event.preventDefault()
    if (busyRef.current || !canSubmit) return
    busyRef.current = true
    setSubmitting(true)
    setError(null)
    try {
      await onConfirm(cleanMerchantReason(reason))
    } catch (actionError) {
      setError(actionError)
    } finally {
      busyRef.current = false
      setSubmitting(false)
    }
  }

  return (
    <div className="admin-modal" role="presentation">
      <button type="button" className="admin-modal__scrim" aria-label="Fermer la fenêtre" onClick={() => !busyRef.current && onCancel()} />
      <section className="admin-modal__panel" role="dialog" aria-modal="true" aria-labelledby="admin-reason-title">
        <header className="admin-modal__head">
          <h2 id="admin-reason-title">{title}</h2>
          <button type="button" className="admin-modal__close" aria-label="Fermer" onClick={() => !busyRef.current && onCancel()} disabled={submitting}>
            <Icon name="close" size={20} />
          </button>
        </header>

        <p className="admin-modal__description">{description}</p>

        {consequences?.length ? (
          <ul className="admin-modal__consequences">
            {consequences.map((item) => <li key={item}>{item}</li>)}
          </ul>
        ) : null}

        {error ? (
          <div className="admin-alert" role="alert">
            <Icon name="help" size={17} />
            <p>{error.message || 'L’action n’a pas pu être confirmée par le serveur.'}</p>
          </div>
        ) : null}

        <form onSubmit={handleSubmit} className="admin-modal__form">
          <label className="admin-field">
            <span className="admin-field__label">Motif administratif</span>
            <textarea
              ref={reasonRef}
              className="admin-input admin-textarea"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              rows={4}
              maxLength={500}
              disabled={submitting}
              aria-describedby="admin-reason-hint"
              required
            />
            <span id="admin-reason-hint" className="admin-field__hint">
              Au moins 15 caractères significatifs, sans motif factice.
            </span>
          </label>
          {reasonError ? <p className="admin-field__error" role="alert">{reasonError}</p> : null}

          <label className="admin-modal__confirm">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(event) => setConfirmed(event.target.checked)}
              disabled={submitting}
            />
            <span>Je confirme vouloir {confirmLabel.toLowerCase()} ce compte.</span>
          </label>

          <div className="admin-modal__actions">
            <button type="button" className="admin-btn admin-btn--ghost" onClick={onCancel} disabled={submitting}>
              Annuler
            </button>
            <button type="submit" className="admin-btn admin-btn--primary" disabled={!canSubmit}>
              {submitting ? (
                <>
                  <span className="admin-spinner admin-spinner--sm" aria-hidden="true" />
                  Confirmation…
                </>
              ) : (
                confirmLabel
              )}
            </button>
          </div>
        </form>
      </section>
    </div>
  )
}
