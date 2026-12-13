import { Icon } from '../Icon.jsx'
import PendingPreview from '../PendingPreview.jsx'
import { formatStamp, linesOf, operationsOf } from '../../lib/voiceFormat.js'

/**
 * Aperçu d'une opération en attente de confirmation.
 *
 * Aucune écriture n'est faite ici : les boutons délèguent aux routes de
 * `pending-confirmations`, seules autorisées à appliquer l'opération.
 */
export function VoicePendingCard({ pending, busy, onConfirm, onCancel, onModify }) {
  const operations = operationsOf(pending)
  const lines = linesOf(pending)

  return (
    <section className="card voice-pending" aria-labelledby="voice-pending-title">
      <div className="card-head voice-pending__head">
        <h2 className="card-title" id="voice-pending-title">
          À confirmer
        </h2>
        <span className="badge badge--outline">
          {lines.length
            ? 'Vente'
            : `${operations.length} opération${operations.length > 1 ? 's' : ''}`}
        </span>
      </div>
      {pending.prompt && !lines.length && !operations.length ? (
        <p className="voice-pending__prompt">{pending.prompt}</p>
      ) : null}
      <PendingPreview pending={pending} />
      <p className="voice-pending__expiry">
        Rien n’est enregistré tant que vous n’avez pas confirmé.
        {pending.expiresAt ? ` Valable jusqu’à ${formatStamp(pending.expiresAt)}.` : ''}
      </p>
      <div className="voice-pending__actions">
        <button type="button" className="btn btn--primary" onClick={onConfirm} disabled={busy}>
          <Icon name="check" size={16} />
          {busy ? 'Enregistrement…' : 'Confirmer'}
        </button>
        {onModify ? (
          <button
            type="button"
            className="btn btn--ghost"
            onClick={onModify}
            disabled={busy}
            aria-label="Modifier l’aperçu avant confirmation"
          >
            Modifier
          </button>
        ) : null}
        <button type="button" className="btn btn--ghost" onClick={onCancel} disabled={busy}>
          <Icon name="close" size={16} />
          Annuler
        </button>
      </div>
    </section>
  )
}
