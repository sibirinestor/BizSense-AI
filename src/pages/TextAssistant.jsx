import { useCallback, useEffect, useRef, useState } from 'react'
import { assistantApi } from '../lib/api.js'
import PendingPreview from '../components/PendingPreview.jsx'
import { useUI } from '../components/modals.jsx'
import { useStore } from '../lib/store.jsx'

const SUGGESTIONS = [
  "Combien ai-je vendu aujourd'hui ?",
  'Quelles sont mes dépenses cette semaine ?',
  'Combien mes clients me doivent-ils ?',
  'Quel produit se vend le mieux ?',
  'Quel est mon solde en caisse ?',
  'Quels produits dois-je renouveler ?',
]

const FILTER_CHIPS = [
  { label: "Aujourd'hui", text: 'Quel est mon bilan du jour ?' },
  { label: 'Hier', text: 'Quel était mon bilan hier ?' },
  { label: 'Cette semaine', text: 'Quel est mon bilan de cette semaine ?' },
  { label: 'Ce mois-ci', text: "Combien ai-je vendu ce mois-ci ?" },
  { label: 'Stock', text: 'Quel est le stock de mes produits ?' },
  { label: 'Qui me doit', text: 'Qui me doit encore ?' },
  { label: 'Rappels', text: 'rappels' },
  { label: 'Langue', text: 'langue' },
]

const bubbleStyle = {
  user: {
    alignSelf: 'flex-end',
    background: '#0B3A30',
    color: '#fff',
    borderRadius: '14px 14px 4px 14px',
  },
  assistant: {
    alignSelf: 'flex-start',
    background: '#EEF3F1',
    color: '#122019',
    borderRadius: '14px 14px 14px 4px',
  },
}

export default function TextAssistant() {
  const { businessId } = useStore()
  const { openAddTransaction } = useUI()
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [turns, setTurns] = useState([])
  const [error, setError] = useState('')
  const [pendingId, setPendingId] = useState(null)
  const [pendingText, setPendingText] = useState('')
  const [pendingPayload, setPendingPayload] = useState(null)
  const endRef = useRef(null)

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'end' })
  }, [turns, busy])

  // Restaure le fil et un éventuel aperçu en attente au montage : le backend
  // conserve la conversation web_text du commerce, la page ne repart pas de
  // zéro après un rechargement.
  useEffect(() => {
    let cancelled = false
    async function restore() {
      try {
        const conversations = await assistantApi.conversations(businessId || undefined)
        const list = Array.isArray(conversations) ? conversations : conversations?.items || []
        const mine = list.find((c) => c.channel === 'web_text') || null
        if (mine && !cancelled) {
          const detail = await assistantApi.conversation(businessId || undefined, mine.id)
          const messages = Array.isArray(detail?.messages) ? detail.messages : []
          if (!cancelled) {
            setTurns(
              messages
                .map((m) => ({
                  role: m.direction === 'INBOUND' ? 'user' : 'assistant',
                  text: (m.transcription_text || m.body_text || '').trim(),
                }))
                .filter((turn) => turn.text),
            )
          }
        }
      } catch {
        // Historique illisible : la page reste utilisable en conversation neuve.
      }
      try {
        const pendings = await assistantApi.pendingList(businessId || undefined)
        const items = Array.isArray(pendings) ? pendings : pendings?.items || []
        const first = items[0]
        if (first && !cancelled) {
          setPendingId(first.id)
          setPendingText(first.prompt || first.text || first.message || 'Opération en attente de confirmation.')
          setPendingPayload(first.payload || null)
        }
      } catch {
        // Aucun aperçu restauré : rien à confirmer pour le moment.
      }
    }
    restore()
    return () => {
      cancelled = true
    }
  }, [businessId])

  const submitText = useCallback(
    async (value) => {
      const clean = (value ?? '').trim()
      if (!clean || busy) return
      setBusy(true)
      setError('')
      setText('')
      setTurns((prev) => [...prev, { role: 'user', text: clean }])
      try {
        const result = await assistantApi.textTurn({ text: clean, business_id: businessId || undefined })
        setTurns((prev) => [...prev, { role: 'assistant', text: result.reply || '' }])
        setPendingId(result.pending_confirmation_id || null)
        setPendingText(
          result.pending_confirmation_id
            ? result.reply || 'Opération en attente de confirmation.'
            : '',
        )
        if (result.pending_confirmation_id) {
          try {
            const detail = await assistantApi.pending(result.pending_confirmation_id)
            setPendingPayload(detail?.payload || null)
          } catch {
            setPendingPayload(null)
          }
        } else {
          setPendingPayload(null)
        }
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
    },
    [busy, businessId, openAddTransaction],
  )

  async function confirm() {
    if (!pendingId || busy) return
    setBusy(true)
    setError('')
    try {
      const result = await assistantApi.confirmPending(pendingId)
      if (result && result.ok === false) {
        setError(result.message || 'La confirmation a été refusée. Vérifie l’aperçu puis réessaie.')
        return
      }
      setPendingId(null)
      setPendingText('')
      setPendingPayload(null)
      setTurns((prev) => [
        ...prev,
        { role: 'assistant', text: result?.message || 'Opération confirmée.' },
      ])
    } catch (err) {
      setError(err?.message || 'Confirmation impossible.')
    } finally {
      setBusy(false)
    }
  }

  async function cancel() {
    if (!pendingId || busy) return
    setBusy(true)
    setError('')
    try {
      const result = await assistantApi.cancelPending(pendingId)
      if (result && result.ok === false) {
        setError(result.message || 'L’annulation a été refusée.')
        return
      }
      setPendingId(null)
      setPendingText('')
      setPendingPayload(null)
      setTurns((prev) => [
        ...prev,
        { role: 'assistant', text: result?.message || 'Brouillon annulé.' },
      ])
    } catch (err) {
      setError(err?.message || 'Annulation impossible.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page" style={{ maxWidth: 760, margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 12 }}>
      <h1>Assistant texte</h1>
      <p>Écris normalement, comme sur WhatsApp. BizSense prépare l’opération, rien n’est enregistré sans ta confirmation.</p>

      <div role="log" aria-label="Conversation" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {turns.map((turn, index) => (
          <div
            key={index}
            style={{
              ...bubbleStyle[turn.role],
              padding: '10px 12px',
              maxWidth: '88%',
              whiteSpace: 'pre-wrap',
            }}
          >
            {turn.text}
          </div>
        ))}
        {turns.length === 0 && !busy ? (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            {SUGGESTIONS.map((suggestion) => (
              <button
                key={suggestion}
                type="button"
                className="btn btn--ghost btn--sm"
                onClick={() => submitText(suggestion)}
                disabled={busy}
              >
                {suggestion}
              </button>
            ))}
          </div>
        ) : null}
        {busy ? <div aria-live="polite" style={{ alignSelf: 'flex-start', opacity: 0.7 }}>Analyse…</div> : null}
        <div ref={endRef} />
      </div>

      {error ? <p role="alert">{error}</p> : null}

      {pendingId ? (
        <div style={{ display: 'grid', gap: 8, border: '1px solid #d8e2de', borderRadius: 12, padding: 12 }}>
          <strong>À confirmer</strong>
          {pendingPayload ? (
            <PendingPreview pending={{ payload: pendingPayload }} />
          ) : pendingText ? (
            <span style={{ whiteSpace: 'pre-wrap' }}>{pendingText}</span>
          ) : null}
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="btn btn--primary btn--sm" onClick={confirm} disabled={busy}>Confirmer</button>
            <button type="button" className="btn btn--ghost btn--sm" onClick={cancel} disabled={busy}>Annuler</button>
          </div>
        </div>
      ) : null}

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }} aria-label="Filtres rapides">
        {FILTER_CHIPS.map((chip) => (
          <button
            key={chip.label}
            type="button"
            className="btn btn--ghost btn--sm"
            onClick={() => submitText(chip.text)}
            disabled={busy}
          >
            {chip.label}
          </button>
        ))}
      </div>

      <form
        onSubmit={(event) => {
          event.preventDefault()
          submitText(text)
        }}
        style={{ display: 'grid', gap: 12, position: 'sticky', bottom: 0, background: 'inherit', paddingTop: 8, paddingBottom: 8 }}
      >
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              submitText(text)
            }
          }}
          rows={3}
          placeholder="Ex. : j'ai vendu 3 sacs de riz à 12000 et dépensé 3000 transport"
          aria-label="Ton message à l’assistant"
          style={{ width: '100%' }}
        />
        <button type="submit" className="btn btn--primary" disabled={busy || !text.trim()}>
          {busy ? 'Analyse…' : 'Envoyer'}
        </button>
      </form>
    </div>
  )
}
