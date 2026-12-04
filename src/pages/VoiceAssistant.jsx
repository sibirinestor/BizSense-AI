import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Icon, Logo } from '../components/Icon.jsx'
import { ModeSwitch } from '../components/ModeSwitch.jsx'
import { Modal, Skeleton } from '../components/ui.jsx'
import { assistantApi } from '../lib/api.js'
import { formatFCFA } from '../lib/format.js'
import { readLastClassicPath } from '../lib/interfaceMode.js'
import { useRouter } from '../lib/router.jsx'
import { createSpeechPlayer } from '../lib/speech.js'
import { useStore } from '../lib/store.jsx'
import { useVoiceRecorder } from '../lib/useVoiceRecorder.js'
import {
  MAX_UPLOAD_BYTES,
  buildVoiceFormData,
  describeVoiceError,
  readSpeakPreference,
  writeSpeakPreference,
} from '../lib/voiceSession.js'
import { detectVoiceSupport, voiceUnsupportedLabel } from '../lib/voiceSupport.js'

const CHANNEL_LABELS = {
  whatsapp: 'WhatsApp',
  whatsapp_simulated: 'WhatsApp · simulation',
  web_voice: 'Mode vocal',
}

const CHANNEL_FALLBACK = 'Conversation'

const STATE_LABELS = {
  idle: 'Prêt',
  awaiting_clarification: 'Précision demandée',
  awaiting_sale_clarification: 'Précision demandée',
  awaiting_transaction_confirmation: 'À confirmer',
  awaiting_sale_confirmation: 'À confirmer',
  awaiting_account_declaration: 'À confirmer',
  completed: 'Terminé',
}

const OPERATION_LABELS = {
  cash_sale: 'Vente en espèces',
  mobile_money_sale: 'Vente mobile money',
  credit_sale: 'Vente à crédit',
  expense: 'Dépense',
  stock_purchase: 'Achat de stock',
  supplier_payment: 'Paiement fournisseur',
  customer_repayment: 'Remboursement client',
  personal_withdrawal: 'Retrait personnel',
  internal_transfer: 'Transfert interne',
  owner_contribution: 'Apport propriétaire',
  cash_balance_declaration: 'Déclaration caisse',
  mobile_money_balance_declaration: 'Déclaration mobile money',
}

function channelLabel(channel) {
  return CHANNEL_LABELS[channel] || channel || CHANNEL_FALLBACK
}

function formatStamp(iso) {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleString('fr-FR', {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function formatClock(ms) {
  const total = Math.max(0, Math.round(ms / 1000))
  const minutes = Math.floor(total / 60)
  const seconds = String(total % 60).padStart(2, '0')
  return `${minutes}:${seconds}`
}

function firstNameOf(name) {
  const value = String(name || '').trim()
  if (!value) return null
  return value.split(/\s+/)[0]
}

function operationsOf(pending) {
  const operations = pending?.payload?.operations
  return Array.isArray(operations) ? operations : []
}

/** Un aperçu de vente porte des lignes produit, pas des opérations financières. */
function linesOf(pending) {
  const lines = pending?.payload?.lines
  return Array.isArray(lines) ? lines : []
}

function HistoryList({ items, onOpen }) {
  if (!items?.length) {
    return <p className="voice-history-card__empty">Aucune conversation enregistrée.</p>
  }
  return items.map((item) => (
    <button
      type="button"
      key={item.id}
      className="voice-history__item"
      onClick={() => onOpen(item.id)}
    >
      <span className="voice-history__item-icon" aria-hidden="true">
        <Icon name="chat" size={16} />
      </span>
      <div>
        <strong>{channelLabel(item.channel)}</strong>
        <span>{formatStamp(item.created_at || item.updated_at)}</span>
      </div>
      <Icon name="arrowRight" size={15} />
    </button>
  ))
}

/**
 * Mode vocal.
 *
 * L'enregistrement démarre uniquement sur un clic, s'arrête au silence, à
 * l'arrêt manuel ou après 25 s, puis le Blob est envoyé en multipart à
 * `POST /api/assistant/voice/turn`. Aucune écriture métier n'est faite ici :
 * les confirmations passent par les routes de `pending-confirmations`, qui
 * réutilisent le service de confirmation du backend.
 */
export default function VoiceAssistant() {
  const { user, business, refresh } = useStore()
  const { navigate, params } = useRouter()
  const firstName = firstNameOf(user?.name) || firstNameOf(business?.name)
  const displayName = user?.name || business?.name || 'Ama'
  const businessId = business?.id
  const openId = params?.open

  const [turns, setTurns] = useState([])
  const flowRef = useRef(null)
  // On colle le fil en bas seulement si l'utilisateur y était déjà : remonter
  // pour relire un échange ne doit pas être annulé par l'arrivée d'un message.
  const stickToBottomRef = useRef(true)
  const [historyDialog, setHistoryDialog] = useState(null)
  const [historyDialogError, setHistoryDialogError] = useState(null)
  const [historyDialogOpen, setHistoryDialogOpen] = useState(false)
  const [showHistory, setShowHistory] = useState(false)
  const audioUrlsRef = useRef([])
  const [pending, setPending] = useState(null)
  const [busy, setBusy] = useState(false)
  const busyRef = useRef(false)
  useEffect(() => {
    busyRef.current = busy
  }, [busy])

  const [error, setError] = useState(null)
  const [retry, setRetry] = useState(null)
  const [history, setHistory] = useState({ status: 'idle', items: [] })
  const [speakEnabled, setSpeakEnabled] = useState(() => readSpeakPreference())
  const speakEnabledRef = useRef(speakEnabled)
  useEffect(() => {
    speakEnabledRef.current = speakEnabled
    writeSpeakPreference(speakEnabled)
  }, [speakEnabled])

  const [speaking, setSpeaking] = useState(false)
  const [voiceWarning, setVoiceWarning] = useState(null)
  const [support] = useState(() => detectVoiceSupport())
  const player = useMemo(() => createSpeechPlayer(), [])
  const recorder = useVoiceRecorder({ onAudio: (audio) => sendTurn(audio) })
  const { isRecording, isRequesting, elapsedMs, level } = recorder

  const toggleSpeak = useCallback(() => {
    setSpeakEnabled((value) => !value)
  }, [])

  const speak = useCallback(
    (text) => {
      if (!player.supported || !speakEnabledRef.current) return false
      const started = player.speak(text, {
        onStart: () => setSpeaking(true),
        onEnd: () => setSpeaking(false),
      })
      return started
    },
    [player],
  )

  const stopSpeaking = useCallback(() => {
    player.stop()
    setSpeaking(false)
  }, [player])

  const onChatScroll = useCallback(() => {
    const node = flowRef.current
    if (!node) return
    const distance = node.scrollHeight - node.scrollTop - node.clientHeight
    stickToBottomRef.current = distance < 80
  }, [])

  const lastSaved = business?.updated_at || '—'

  const leaveVoiceMode = () => navigate(readLastClassicPath())

  const loadPending = useCallback(async (pendingId) => {
    try {
      const detail = await assistantApi.pending(pendingId)
      setPending({
        id: detail.id,
        prompt: detail.confirmation_prompt,
        status: detail.status,
        expiresAt: detail.expires_at,
        payload: detail.payload,
      })
    } catch {
      setPending(null)
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    assistantApi
      .pendingList(businessId)
      .then((items) => {
        if (cancelled) return
        const latest = Array.isArray(items) ? items[0] : null
        if (!latest) return
        setPending((prev) =>
          prev || {
            id: latest.id,
            prompt: latest.confirmation_prompt,
            status: latest.status,
            expiresAt: latest.expires_at,
            payload: latest.payload,
          },
        )
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [businessId])

  const loadHistory = useCallback(async () => {
    setHistory((prev) => ({ ...prev, status: 'loading' }))
    try {
      const items = await assistantApi.conversations(businessId)
      setHistory({ status: 'ready', items: Array.isArray(items) ? items : [] })
    } catch {
      setHistory({ status: 'error', items: [] })
    }
  }, [businessId])

  useEffect(() => {
    loadHistory()
  }, [loadHistory])

  const openConversation = useCallback(
    async (conversationId) => {
      setHistoryDialogError(null)
      try {
        const conversation = await assistantApi.conversation(businessId, conversationId)
        setHistoryDialog(conversation)
        setHistoryDialogOpen(true)
      } catch {
        setHistoryDialog(null)
        setHistoryDialogError('Impossible de charger cette conversation.')
        setHistoryDialogOpen(true)
      }
    },
    [businessId],
  )

  const decide = async (action) => {
    if (!pending || busy || busyRef.current) return
    busyRef.current = true
    setBusy(true)
    setError(null)
    try {
      const result =
        action === 'confirm'
          ? await assistantApi.confirmPending(pending.id)
          : await assistantApi.cancelPending(pending.id)
      setDecision({ ok: Boolean(result?.ok), message: result?.message || '' })
      if (result?.status && result.status !== 'pending') {
        setPending(null)
      } else {
        try {
          await loadPending(pending.id)
        } catch {
          setPending(null)
        }
      }
      await refresh?.()
      loadHistory()
      if (result?.message) speak(result.message)
    } catch (decisionError) {
      setError(describeVoiceError(decisionError))
    } finally {
      busyRef.current = false
      setBusy(false)
    }
  }

  const [decision, setDecision] = useState(null)

  useEffect(() => {
    const node = flowRef.current
    if (!node || !stickToBottomRef.current) return
    node.scrollTop = node.scrollHeight
  }, [turns.length, pending?.id, error, decision, busy, showHistory])

  useEffect(() => {
    if (!showHistory) stickToBottomRef.current = true
  }, [showHistory])

  const sendTurn = useCallback(
    async ({ blob, durationMs, key }) => {
      if (busyRef.current) return
      if (blob.size > MAX_UPLOAD_BYTES) {
        setError(describeVoiceError({ status: 413, data: { detail: 'audio_too_large' } }))
        return
      }
      busyRef.current = true
      setBusy(true)
      setError(null)
      setRetry(null)
      try {
        const form = buildVoiceFormData({ blob, durationMs })
        const data = await assistantApi.voiceTurn(form, key)
        const inboundMessageId = data.inbound_message_id || key
        const isDuplicate = turns.some((turn) => turn.inboundMessageId === inboundMessageId)
        let pendingIdToLoad = null
        let shouldClearPending = false
        if (isDuplicate) {
          setDecision({
            ok: true,
            message: 'Ce message avait déjà été traité : aucune nouvelle opération n’a été créée.',
          })
          pendingIdToLoad = data.pending_confirmation_id || null
        } else {
          const audioUrl = URL.createObjectURL(blob)
          audioUrlsRef.current.push(audioUrl)
          setTurns((prev) => [
            ...prev,
            {
              id: inboundMessageId,
              inboundMessageId,
              transcript: data.transcript || '',
              reply: data.reply || '',
              messages: Array.isArray(data.messages) ? data.messages : [],
              state: data.state,
              pendingId: data.pending_confirmation_id || null,
              duplicate: Boolean(data.duplicate || data.idempotent_replay),
              at: new Date().toISOString(),
              audioUrl,
            },
          ])
          if (data.pending_confirmation_id) {
            pendingIdToLoad = data.pending_confirmation_id
          } else {
            shouldClearPending = true
          }
          setDecision(null)
        }
        await refresh?.()
        loadHistory()
        if (data.reply) speak(data.reply)
        busyRef.current = false
        setBusy(false)
        if (pendingIdToLoad) {
          await loadPending(pendingIdToLoad)
        } else if (shouldClearPending) {
          setPending(null)
        }
      } catch (sendError) {
        const info = describeVoiceError(sendError)
        setError(info)
        if (info.keyReusable) setRetry({ blob, durationMs, key })
        busyRef.current = false
        setBusy(false)
      }
    },
    [loadHistory, loadPending, refresh, speak, turns],
  )

  const onMicrophone = useCallback(() => {
    if (isRecording) {
      recorder.stop()
      return
    }
    if (busy || isRequesting) return
    recorder.start()
  }, [busy, isRequesting, recorder, isRecording])

  useEffect(() => {
    if (recorder.error) {
      setError({ code: 'microphone', message: recorder.error, retryable: false })
    }
  }, [recorder.error])

  useEffect(() => {
    return () => {
      audioUrlsRef.current.forEach((url) => URL.revokeObjectURL(url))
    }
  }, [])

  const pendingOperations = operationsOf(pending)
  const pendingLines = linesOf(pending)

  const phaseLabel = (() => {
    if (isRequesting) return { main: 'Autorisation du microphone', detail: 'acceptez la demande du navigateur' }
    if (isRecording) {
      return {
        main: `Enregistrement · ${formatClock(elapsedMs)}`,
        detail: 'marquez une pause pour terminer',
      }
    }
    if (busy) return { main: 'Traitement du message', detail: 'BizSense analyse votre demande' }
    if (speaking) return { main: 'Réponse en cours', detail: 'vous pouvez interrompre la lecture' }
    if (error) return { main: 'Action interrompue', detail: 'lisez le message ci-dessous' }
    return { main: 'Prêt à écouter', detail: 'Parlez naturellement de votre commerce' }
  })()

  const orbHint = (() => {
    if (!support.supported) return voiceUnsupportedLabel(support.reason)
    if (isRecording) return 'Touchez le bouton pour terminer.'
    if (busy) return 'BizSense prépare une réponse.'
    if (isRequesting) return 'Autorisez l’accès au microphone dans la boîte de dialogue du navigateur.'
    return 'Aucun son n’est capturé hors enregistrement.'
  })()

  const recorderStart = recorder.start
  const recorderStop = recorder.stop

  return (
    <div className="voice">
      <header className="voice__bar">
        <div className="voice__brand">
          <Logo />
        </div>

        <ModeSwitch value="voice" className="voice__switch" />

        <div className="voice__session">
          <span className="voice__business" title={business.name}>
            {displayName}
          </span>
          <span className="voice__sync">
            <span className="dot dot--ok" />
            {lastSaved === '—' ? 'Synchronisation…' : `À jour · ${lastSaved}`}
          </span>
        </div>

        <button
          type="button"
          className="btn btn--soft voice__exit voice__speak"
          onClick={toggleSpeak}
          aria-pressed={speakEnabled}
          title={speakEnabled ? 'Couper la lecture vocale' : 'Réactiver la lecture vocale'}
        >
          <Icon name={speakEnabled ? 'volume' : 'volumeOff'} size={15} />
          <span className="voice__exit-label">
            {speakEnabled ? 'Voix activée' : 'Voix coupée'}
          </span>
        </button>

        <button
          type="button"
          className="btn btn--soft voice__exit"
          onClick={leaveVoiceMode}
          aria-label="Quitter le mode vocal"
        >
          <Icon name="logout" size={15} />
          <span className="voice__exit-label">Quitter</span>
        </button>
      </header>

      <main className="voice__main">
        <section className={`voice__intro${showHistory ? ' is-hidden' : ''}`}>
          <div className="voice__intro-text">
            <p className="voice__eyebrow">ESPACE {firstName ? firstName.toUpperCase() : 'AMA'} / MODE VOCAL</p>
            <h1 className="voice__title" id="voice-title">
              Conversation vocale
            </h1>
            <p className="voice__sub">Dictez une vente, un encaissement ou une dépense.</p>
          </div>
          <button
            type="button"
            className="voice__history"
            onClick={() => {
              loadHistory()
              setShowHistory(true)
            }}
            aria-label="Historique des conversations"
          >
            <Icon name="history" size={15} />
          </button>
        </section>

        {showHistory ? (
          <section className="voice-history-view">
            <header className="voice-history-view__head">
              <div>
                <p className="voice__eyebrow">ESPACE {firstName ? firstName.toUpperCase() : 'AMA'} / MODE VOCAL</p>
                <h1 className="voice__title">Historique</h1>
                <p className="voice__sub">Retrouvez vos conversations enregistrées.</p>
              </div>
              <button type="button" className="voice__back" onClick={() => setShowHistory(false)}>
                <Icon name="arrowRight" size={15} style={{ transform: 'rotate(180deg)' }} />
                Retour
              </button>
            </header>
            <section className="voice-history-card voice-history-card--full">
              <div className="voice-history-card__head">
                <div>
                  <span className="voice-history-card__icon" aria-hidden="true">
                    <Icon name="calendar" size={18} />
                  </span>
                  <h2>Conversations enregistrées</h2>
                </div>
                <p>Pour {displayName}.</p>
              </div>
              <HistoryList items={history.items} onOpen={openConversation} />
            </section>
          </section>
        ) : (
          <div className="voice__layout">
            <section className="voice-room" aria-labelledby="voice-title">
              <header className="voice-room__head">
                <div className="voice-room__session">
                  <span className="voice-room__session-icon" aria-hidden="true">
                    <Icon name="mic" size={20} />
                  </span>
                  <div>
                    <strong>Session vocale</strong>
                    <span>BizSense AI</span>
                  </div>
                </div>
                <span
                  className={`voice-status${support.supported ? ' is-ready' : ' is-off'}${
                    isRecording ? ' is-live' : ''
                  }`}
                  role="status"
                  aria-live="polite"
                  aria-label={`${phaseLabel.main}. ${phaseLabel.detail}`}
                >
                  <span className="dot" />
                  <span className="voice-status__main">{phaseLabel.main}</span>
                  <span className="voice-status__detail">{phaseLabel.detail}</span>
                </span>
              </header>

              <div
                className="voice-room__chat"
                ref={flowRef}
                onScroll={onChatScroll}
                role="log"
                aria-live="polite"
                aria-label="Conversation vocale"
              >
                <div className="voice-room__divider">
                  <span>AUJOURD’HUI</span>
                </div>

                {turns.length === 0 && !busy ? (
                  <>
                    <div className="voice-bubble voice-bubble--assistant">
                      <span className="voice-bubble__avatar" aria-hidden="true">b.</span>
                      <div className="voice-bubble__body">
                        <span className="voice-bubble__author">BizSense AI</span>
                        <p>Bonjour {firstName || 'Ama'}. Que souhaitez-vous enregistrer ?</p>
                      </div>
                    </div>
                    <div className="voice-example">
                      <span className="voice-example__label">
                        <Icon name="chat" size={15} />
                        À DIRE, PAR EXEMPLE
                      </span>
                      <p>« J’ai payé 5 000 FCFA de transport en espèces. »</p>
                    </div>
                  </>
                ) : null}

                {turns.map((turn) => {
                  const assistantMessages = Array.isArray(turn.messages)
                    ? turn.messages.filter((message) => message.direction === 'outbound' && message.body_text)
                    : []
                  return (
                    <div className="voice-turn" key={turn.id}>
                      {turn.transcript ? (
                        <p className="voice-turn__user" aria-label="Votre message transcrit">
                          <span className="voice-turn__user-label">Vous · Transcription vocale</span>
                          {turn.transcript}
                        </p>
                      ) : (
                        <p className="voice-turn__user voice-turn__user--empty" role="status">
                          Transcription indisponible
                        </p>
                    )}
                    {turn.audioUrl ? (
                      <div className="voice-turn__audio">
                        <audio controls preload="none" src={turn.audioUrl} aria-label="Réécouter votre enregistrement" />
                      </div>
                    ) : null}
                    {assistantMessages.length ? (
                      assistantMessages.map((message) => (
                        <div className="voice-turn__assistant" key={message.id}>
                          <span className="voice-bubble__avatar" aria-hidden="true">b.</span>
                          <div className="voice-bubble__body">
                            <span className="voice-bubble__author">BizSense AI</span>
                            <p>{message.body_text}</p>
                            <div className="voice-turn__meta">
                              <span>{formatStamp(message.created_at || turn.at)}</span>
                              {player.supported ? (
                                <button
                                  type="button"
                                  className="voice-turn__replay"
                                  onClick={() => speak(message.body_text)}
                                  aria-label="Écouter à nouveau cette réponse"
                                >
                                  <Icon name="volume" size={13} />
                                  Écouter
                                </button>
                              ) : null}
                            </div>
                          </div>
                        </div>
                      ))
                    ) : turn.reply ? (
                      <div className="voice-turn__assistant">
                        <span className="voice-bubble__avatar" aria-hidden="true">b.</span>
                        <div className="voice-bubble__body">
                          <span className="voice-bubble__author">BizSense AI</span>
                          <p>{turn.reply}</p>
                        </div>
                      </div>
                    ) : null}
                  </div>
                )
              })}

              {pending ? (
                <section className="card voice-pending" aria-labelledby="voice-pending-title">
                  <div className="card-head voice-pending__head">
                    <h2 className="card-title" id="voice-pending-title">
                      À confirmer
                    </h2>
                    <span className="badge badge--outline">Aperçu</span>
                  </div>
                  {pending.prompt ? (
                    <p className="voice-pending__prompt">{pending.prompt}</p>
                  ) : null}
                  {pendingOperations.length ? (
                    <ul className="voice-pending__ops">
                      {pendingOperations.map((operation) => (
                        <li key={operation.id || operation.client_id}>
                          <span className="voice-pending__type">
                            {operation.type === 'income'
                              ? 'Encaissement'
                              : operation.type === 'expense'
                                ? 'Dépense'
                                : operation.type}
                          </span>
                          <strong className="voice-pending__amount">
                            {formatFCFA(operation.amount)}
                          </strong>
                          {operation.description ? (
                            <span className="voice-pending__desc">{operation.description}</span>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  {pendingLines.length ? (
                    <ul className="voice-pending__ops">
                      {pendingLines.map((line, index) => (
                        <li key={`${line.description || 'ligne'}-${index}`}>
                          <span className="voice-pending__type">
                            {line.description || 'Produit'}
                          </span>
                          <strong className="voice-pending__amount">
                            {line.price_ambiguous || line.unit_price == null
                              ? 'À préciser'
                              : formatFCFA(
                                  Number(line.quantity || 1) * Number(line.unit_price),
                                )}
                          </strong>
                          {line.quantity ? (
                            <span className="voice-pending__desc">
                              {line.quantity} {line.unit || ''}
                              {line.unit_price ? ` × ${formatFCFA(line.unit_price)}` : ''}
                            </span>
                          ) : null}
                          {line.catalog_status === 'free' ? (
                            <span className="voice-pending__flag">
                              Produit libre · stock non suivi
                            </span>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  <p className="voice-pending__expiry">
                    Rien n’est enregistré tant que vous n’avez pas confirmé.
                    {pending.expiresAt ? ` Valable jusqu’à ${formatStamp(pending.expiresAt)}.` : ''}
                  </p>
                  <div className="voice-pending__actions">
                    <button
                      type="button"
                      className="btn btn--primary"
                      onClick={() => decide('confirm')}
                      disabled={busy}
                    >
                      <Icon name="check" size={16} />
                      {busy ? 'Enregistrement…' : 'Confirmer'}
                    </button>
                    <button
                      type="button"
                      className="btn btn--ghost"
                      onClick={() => decide('cancel')}
                      disabled={busy}
                    >
                      <Icon name="close" size={16} />
                      Annuler
                    </button>
                  </div>
                </section>
              ) : null}

              {error ? (
                <div className="voice-alert voice-alert--error" role="alert">
                  <p>{error.message || String(error)}</p>
                  {retry ? (
                    <button
                      type="button"
                      className="btn btn--ghost btn--sm"
                      onClick={() => {
                        setRetry(null)
                        sendTurn(retry)
                      }}
                      disabled={busy}
                    >
                      Renvoyer ce message
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="btn btn--ghost btn--sm"
                      onClick={() => setError(null)}
                    >
                      Fermer
                    </button>
                  )}
                </div>
              ) : null}

              {decision ? (
                <div
                  className={`voice-alert voice-alert--decision${
                    decision.ok ? ' is-ok' : ' is-warn'
                  }`}
                  role="status"
                >
                  {decision.message}
                </div>
              ) : null}
            </div>

            <footer className="voice-room__composer">
              <button
                type="button"
                className={`voice-orb${isRecording ? ' is-live' : ''}${busy ? ' is-busy' : ''}`}
                onClick={isRecording ? recorderStop : onMicrophone}
                disabled={!support.supported || busy || isRequesting}
                aria-label={isRecording ? 'Arrêter l’enregistrement' : 'Commencer l’enregistrement'}
                aria-disabled={!support.supported || busy || isRequesting}
              >
                <Icon name={isRecording ? 'stop' : 'mic'} size={18} />
              </button>
              <div className="voice-room__hint">
                <strong>
                  {isRecording
                    ? 'Arrêter'
                    : busy
                      ? 'Traitement…'
                      : 'Parler'}
                </strong>
                <span>{orbHint}</span>
              </div>
              <div
                className={`voice-wave${isRecording ? ' is-live' : ''}${
                  isRecording && level >= 0.015 ? ' is-speaking' : ''
                }`}
                aria-hidden="true"
              >
                {Array.from({ length: 12 }).map((_, index) => (
                  <span
                    key={index}
                    style={
                      isRecording
                        ? {
                            height: `${Math.max(
                              4,
                              Math.round(4 + level * 22 + (index % 4) * 2),
                            )}px`,
                          }
                        : undefined
                    }
                  />
                ))}
              </div>
            </footer>
          </section>

          <aside className="voice-side">
            <section className="voice-history-card">
              <div className="voice-history-card__head">
                <div>
                  <span className="voice-history-card__icon" aria-hidden="true">
                    <Icon name="calendar" size={18} />
                  </span>
                  <h2>Historique</h2>
                </div>
                <p>Les conversations enregistrées pour {displayName}.</p>
              </div>
              <HistoryList items={history.items} onOpen={openConversation} />
              <button
                type="button"
                className="voice-history-card__link"
                onClick={loadHistory}
                disabled={history.status === 'loading'}
              >
                Voir l’historique
                <Icon name="arrowRight" size={15} />
              </button>
            </section>

            <section className="voice-rule-card">
              <span className="voice-rule-card__icon" aria-hidden="true">
                <Icon name="shield" size={18} />
              </span>
              <div>
                <strong>Vous gardez la main</strong>
                <p>Rien n’est enregistré sans votre confirmation.</p>
              </div>
            </section>
          </aside>
          </div>
        )}
      </main>

      <Modal
        open={historyDialogOpen}
        onClose={() => setHistoryDialogOpen(false)}
        title="Conversation"
        subtitle="Historique"
      >
        {historyDialogError ? (
          <p className="voice-alert voice-alert--error" role="alert">
            {historyDialogError}
          </p>
        ) : Array.isArray(historyDialog?.messages) ? (
          historyDialog.messages.map((message, index) => (
            <p key={message.id || index}>{message.body_text || message.text || ''}</p>
          ))
        ) : historyDialog ? (
          <p className="voice-history-card__empty">Aucun message dans cette conversation.</p>
        ) : null}
      </Modal>
    </div>
  )
}
