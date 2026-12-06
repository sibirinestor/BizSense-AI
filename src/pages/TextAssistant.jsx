import { useState } from 'react'
import { assistantApi } from '../lib/api.js'
import { useUI } from '../components/modals.jsx'
import { useStore } from '../lib/store.jsx'

export default function TextAssistant() {
  const { business } = useStore()
  const { openAddTransaction } = useUI()
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [reply, setReply] = useState('')
  const [error, setError] = useState('')
  const [pendingId, setPendingId] = useState(null)

  async function submit(event) {
    event.preventDefault()
    if (!text.trim() || busy) return
    setBusy(true)
    setError('')
    try {
      const result = await assistantApi.textTurn({ text: text.trim(), business_id: business?.id })
      setReply(result.reply || '')
      setPendingId(result.pending_confirmation_id || null)
      const draft = result.extraction || null
      if (result.pending_kind === 'transaction_preview' && draft?.target_form === 'transaction_modal') {
        openAddTransaction({ type: 'sale', draft, pendingId: result.pending_confirmation_id })
      } else if (
        result.pending_kind === 'sale_preview' &&
        draft?.target_form === 'sale_review' &&
        Array.isArray(draft.operations) &&
        draft.operations.length === 1
      ) {
        // Une vente à une seule ligne se corrige dans le même formulaire :
        // montant, description et moyen de paiement sont préremplis depuis
        // l'aperçu, sans jamais écrire avant confirmation.
        openAddTransaction({ type: 'sale', draft, pendingId: result.pending_confirmation_id })
      }
    } catch (err) {
      setError(err?.message || 'Extraction impossible.')
    } finally {
      setBusy(false)
    }
  }

  async function confirm() {
    if (!pendingId) return
    setBusy(true)
    try {
      await assistantApi.confirmPending(pendingId)
      setPendingId(null)
      setReply('Opération confirmée.')
    } catch (err) {
      setError(err?.message || 'Confirmation impossible.')
    } finally {
      setBusy(false)
    }
  }

  async function cancel() {
    if (!pendingId) return
    setBusy(true)
    try {
      await assistantApi.cancelPending(pendingId)
      setPendingId(null)
      setReply('Brouillon annulé.')
    } catch (err) {
      setError(err?.message || 'Annulation impossible.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page" style={{ maxWidth: 760, margin: '0 auto' }}>
      <h1>Assistant texte</h1>
      <p>Écrivez une ou plusieurs opérations. BizSense préremplit le formulaire, rien n’est enregistré sans confirmation.</p>
      <form onSubmit={submit} style={{ display: 'grid', gap: 12 }}>
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={4}
          placeholder="Ex. : j'ai vendu 3 sacs de riz à 12000 et dépensé 3000 transport"
          style={{ width: '100%' }}
        />
        <button type="submit" disabled={busy || !text.trim()}>
          {busy ? 'Analyse…' : 'Analyser'}
        </button>
      </form>
      {error ? <p role="alert">{error}</p> : null}
      {reply ? <pre style={{ whiteSpace: 'pre-wrap' }}>{reply}</pre> : null}
      {pendingId ? (
        <div style={{ display: 'flex', gap: 8 }}>
          <button type="button" onClick={confirm} disabled={busy}>Confirmer</button>
          <button type="button" onClick={cancel} disabled={busy}>Annuler</button>
        </div>
      ) : null}
    </div>
  )
}
