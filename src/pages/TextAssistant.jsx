import { useCallback, useEffect, useRef, useState } from 'react'
import { assistantApi } from '../lib/api.js'
import PendingPreview from '../components/PendingPreview.jsx'
import { Icon } from '../components/Icon.jsx'
import { PageHeader } from '../components/ui.jsx'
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

export default function TextAssistant() {
  const { businessId, business } = useStore()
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
    <div className="page text-assistant-page">
      <PageHeader
        eyebrow="Assistant texte"
        title="Écrivez comme sur WhatsApp."
        subtitle="BizSense prépare l’opération. Rien n’est enregistré sans votre confirmation."
      />

      <section className="ta" aria-label="Assistant texte BizSense AI">
        <header className="ta__head">
          <span className="ta__avatar">
            <Icon name="chat" size={19} />
          </span>
          <div className="ta__identity">
            <strong>BizSense AI</strong>
            <span>{business?.name || 'Votre commerce'} · conversation écrite</span>
          </div>
          <span className="badge badge--lime ta__state">Prêt</span>
        </header>

        <div className="ta__log" role="log" aria-label="Conversation">
          {turns.map((turn, index) => (
            <div key={index} className={`ta__bubble ta__bubble--${turn.role}`}>
              {turn.text}
            </div>
          ))}
          {turns.length === 0 && !busy ? (
            <div className="ta__empty">
              <div className="ta__bubble ta__bubble--assistant">
                Bonjour. Dites-moi ce qui s’est passé au commerce, je prépare l’opération.
              </div>
              <p className="ta__hint">Quelques exemples pour commencer</p>
              <div className="ta__suggestions">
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
            </div>
          ) : null}
          {busy ? (
            <div className="ta__status" aria-live="polite">BizSense analyse…</div>
          ) : null}
          <div ref={endRef} />
        </div>

        {error ? (
          <p className="mode-banner mode-banner--error ta__error" role="alert">{error}</p>
        ) : null}

        {pendingId ? (
          <div className="ta__pending">
            <div className="ta__pending-head">
              <span className="badge badge--outline">À confirmer</span>
              <span className="tiny muted">Vérifiez avant d’enregistrer</span>
            </div>
            {pendingPayload ? (
              <PendingPreview pending={{ payload: pendingPayload }} />
            ) : pendingText ? (
              <span className="ta__pending-text">{pendingText}</span>
            ) : null}
            <div className="ta__pending-actions">
              <button type="button" className="btn btn--primary btn--sm" onClick={confirm} disabled={busy}>
                Confirmer
              </button>
              <button type="button" className="btn btn--ghost btn--sm" onClick={cancel} disabled={busy}>
                Annuler
              </button>
            </div>
          </div>
        ) : null}

        <div className="ta__filters" aria-label="Filtres rapides">
          {FILTER_CHIPS.map((chip) => (
            <button
              key={chip.label}
              type="button"
              className="ta__chip"
              onClick={() => submitText(chip.text)}
              disabled={busy}
            >
              {chip.label}
            </button>
          ))}
        </div>

        <form
          className="ta__composer"
          onSubmit={(event) => {
            event.preventDefault()
            submitText(text)
          }}
        >
          <textarea
            className="textarea ta__input"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                submitText(text)
              }
            }}
            rows={3}
            placeholder="Ex. : j’ai vendu 3 sacs de riz à 12 000 et dépensé 3 000 transport"
            aria-label="Votre message à l’assistant"
          />
          <button type="submit" className="btn btn--primary ta__send" disabled={busy || !text.trim()}>
            {busy ? 'Analyse…' : 'Envoyer'}
            <Icon name="arrowRight" size={14} />
          </button>
        </form>
      </section>
    </div>
  )
}
