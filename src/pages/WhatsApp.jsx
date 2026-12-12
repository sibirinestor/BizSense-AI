import { useEffect, useRef, useState } from 'react'
import { Icon } from '../components/Icon.jsx'
import ShopPhoto from '../components/ShopPhoto.jsx'
import { VoicePendingCard } from '../components/voice/VoicePendingCard.jsx'
import { useUI } from '../components/modals.jsx'
import { PageHeader } from '../components/ui.jsx'
import { useRouter } from '../lib/router.jsx'
import { assistantApi, newIdempotencyKey, whatsappApi } from '../lib/api.js'
import { useStore } from '../lib/store.jsx'
import { normalizeDraftText, resolveDraftKey, rotateDraft } from '../lib/textDraft.js'
import { formatFCFA, formatNumber } from '../lib/format.js'
import {
  SUPPORT_PHONE,
  SUPPORT_PHONE_DISPLAY,
  WHATSAPP_NUMBER_DISPLAY,
  formatPhoneNumber,
  mailtoLink,
  supportPhoneLink,
  whatsappLink,
} from '../lib/siteConfig.js'

const PROMPTS = [
  {
    title: 'Enregistrer une vente',
    example: '« Vente de 12 500 FCFA de riz, payée en espèces. »',
  },
  {
    title: 'Consulter votre solde',
    example: '« Combien ai-je sur Flooz ? »',
  },
  {
    title: 'Suivre un crédit client',
    example: '« Kofi doit 5 000 FCFA, échéance vendredi. »',
  },
  {
    title: 'Comprendre votre semaine',
    example: '« Comment s’est passée ma boutique cette semaine ? »',
  },
]

function clock() {
  const d = new Date()
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

function ShopPhotoCard() {
  return (
    <section className="card wa-photo-card" aria-labelledby="wa-photo-title">
      <figure className="wa-photo">
        <ShopPhoto
          src="/media/step-enregistrer.jpg"
          width={1000}
          height={1500}
          alt="Commerçante à son étal, un article à la main devant sa table de produits."
          className="wa-photo__img"
        />
      </figure>
      <h2 className="card-title" id="wa-photo-title" style={{ fontSize: 19 }}>
        À l’étal, entre deux clientes.
      </h2>
      <p className="card-sub">
        Une vente se dicte en quelques mots, puis se confirme avant l’enregistrement.
      </p>
    </section>
  )
}

const LIVE_PROMPTS = [
  'Vente de 12 500 FCFA de riz, payée en espèces.',
  'J’ai acheté du stock pour 8 000 FCFA aujourd’hui.',
  'Combien ai-je vendu cette semaine ?',
  'Quel est mon solde ?',
]

function LinkWhatsApp() {
  const { whatsappStatus, notify, refresh } = useStore()
  const [link, setLink] = useState(null)
  const [busy, setBusy] = useState(false)
  const linked = whatsappStatus?.linked_numbers || []

  async function run(action) {
    setBusy(true)
    try {
      await action()
    } catch (err) {
      notify('WhatsApp', err.message || 'Réessayez dans un instant.')
    } finally {
      setBusy(false)
    }
  }

  const generate = () => run(async () => setLink(await whatsappApi.createLinkCode()))
  const check = () =>
    run(async () => {
      await refresh()
      setLink(null)
    })
  const unlink = () =>
    run(async () => {
      await whatsappApi.unlink()
      await refresh()
      notify('Numéro délié', 'Ce numéro n’accède plus à votre commerce.')
    })

  return (
    <section className="card" aria-labelledby="link-title">
      <h2 className="card-title" id="link-title" style={{ fontSize: 19 }}>
        {linked.length ? 'Votre numéro est relié.' : 'Reliez votre numéro WhatsApp.'}
      </h2>
      <p className="card-sub">
        {linked.length
          ? `${linked.join(', ')} · les opérations confirmées sur WhatsApp arrivent dans ce tableau de bord.`
          : 'Reliez votre numéro pour retrouver ici les opérations confirmées sur WhatsApp.'}
      </p>

      {link && (
        <div style={{ marginTop: 14 }} role="status">
          <p className="card-sub">Envoyez ce message depuis votre WhatsApp (valable 10 minutes) :</p>
          <p className="connected__phone" style={{ margin: '8px 0' }}>{link.message}</p>
          {link.wa_link && (
            <a className="btn btn--primary btn--block" href={link.wa_link} target="_blank" rel="noreferrer">
              Ouvrir WhatsApp
              <Icon name="arrowRight" size={13} />
            </a>
          )}
          <button
            type="button"
            className="btn btn--soft btn--block"
            style={{ marginTop: 8 }}
            onClick={check}
            disabled={busy}
          >
            J’ai envoyé le message
          </button>
        </div>
      )}

      {!link && (
        <button
          type="button"
          className={`btn btn--block ${linked.length ? 'btn--soft' : 'btn--primary'}`}
          style={{ marginTop: 14 }}
          onClick={generate}
          disabled={busy}
        >
          {linked.length ? 'Relier un autre numéro' : 'Recevoir mon code'}
        </button>
      )}
      {!link && linked.length > 0 && (
        <button
          type="button"
          className="btn btn--soft btn--block"
          style={{ marginTop: 8 }}
          onClick={unlink}
          disabled={busy}
        >
          Déconnecter ce numéro
        </button>
      )}
    </section>
  )
}

function SupportCard() {
  const supportLink = supportPhoneLink()
  const emailLink = mailtoLink('Demande d’assistance BizSense AI')

  return (
    <section className="card" aria-labelledby="support-title">
      <h2 className="card-title" id="support-title" style={{ fontSize: 19 }}>
        Besoin d’une personne ?
      </h2>
      <p className="card-sub">
        L’assistance humaine est distincte de l’assistant automatique. Elle traite les questions,
        les blocages et les signalements.
      </p>
      {SUPPORT_PHONE ? (
        <a className="btn btn--soft btn--block" style={{ marginTop: 14 }} href={supportLink}>
          Appeler l’assistance · {SUPPORT_PHONE_DISPLAY}
        </a>
      ) : (
        <p className="card-sub" style={{ marginTop: 14 }}>
          Le numéro d’assistance sera publié prochainement. Aucun numéro fictif n’est affiché.
        </p>
      )}
      {emailLink && (
        <a className="btn btn--soft btn--block" style={{ marginTop: 8 }} href={emailLink}>
          Écrire à l’équipe
        </a>
      )}
    </section>
  )
}

function LiveAssistant({ navigate }) {
  const {
    sendAssistantMessage,
    pendingSales,
    notify,
    refresh,
    whatsappStatus,
  } = useStore()
  const { openAddTransaction } = useUI()
  const [messages, setMessages] = useState([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  // L6-5 : brouillon courant ({text,key}) conservé entre l'échec et le
  // réessai pour renvoyer exactement la même clé d'idempotence. Tourné
  // après succès ou dès qu'un autre texte est envoyé.
  const draftRef = useRef(null)
  const [failedText, setFailedText] = useState(null)
  const [pending, setPending] = useState(null)
  const [pendingBusy, setPendingBusy] = useState(false)
  const botNumber =
    formatPhoneNumber(whatsappStatus?.business_number) || WHATSAPP_NUMBER_DISPLAY
  // REG-M33 : le canal réel peut être Cloud, Baileys ou Hybrid ; seul
  // cloud_configured masquait la liaison sur Baileys/Hybrid.
  const messagingConfigured = Boolean(
    whatsappStatus?.messaging_configured ?? whatsappStatus?.cloud_configured,
  )

  async function loadPendingCard(pendingId) {
    try {
      const detail = await assistantApi.pending(pendingId)
      // REG-L1 : après modification/confirmation via la modale, ne pas
      // réafficher un aperçu qui n'est plus en attente.
      if (detail.status && detail.status !== 'pending') {
        setPending(null)
        return
      }
      setPending({
        id: detail.id,
        prompt: detail.confirmation_prompt,
        status: detail.status,
        expiresAt: detail.expires_at,
        payload: detail.payload,
      })
    } catch {
      setPending({
        id: pendingId,
        prompt: 'Une opération attend votre confirmation.',
        status: 'pending',
        expiresAt: null,
        payload: {},
      })
    }
  }

  useEffect(() => {
    const onPendingChanged = (event) => {
      const changedId = event?.detail?.pendingId
      if (changedId) loadPendingCard(changedId)
    }
    window.addEventListener('bizsense:pending-changed', onPendingChanged)
    return () => window.removeEventListener('bizsense:pending-changed', onPendingChanged)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  async function doSend(raw, { isRetry = false } = {}) {
    const body = normalizeDraftText(raw)
    if (!body || busy) return
    const draft = resolveDraftKey(draftRef.current, body, newIdempotencyKey)
    draftRef.current = draft

    setError('')
    setFailedText(null)
    setBusy(true)
    if (!isRetry) {
      setText('')
      setMessages((list) => [
        ...list,
        { id: `u-${Date.now()}`, role: 'user', text: body, at: clock() },
      ])
    }

    try {
      const result = await sendAssistantMessage(body, draft.key)
      draftRef.current = rotateDraft()
      setText('')
      const replies = (result?.outbound_messages || [])
        .map((m) => m.body_text)
        .filter((value) => value && value.trim())

      setMessages((list) => [
        ...list,
        ...replies.map((reply, index) => ({
          id: `a-${Date.now()}-${index}`,
          role: 'assistant',
          text: reply,
          at: clock(),
        })),
      ])
      if (!replies.length) {
        setMessages((list) => [
          ...list,
          {
            id: `a-${Date.now()}-empty`,
            role: 'assistant',
            text: 'Message bien reçu. Aucune réponse n’a été générée.',
            at: clock(),
          },
        ])
      }
      if (result?.pending_confirmation_id) {
        await loadPendingCard(result.pending_confirmation_id)
      } else {
        setPending(null)
      }
    } catch (err) {
      // Réponse perdue ou échec réseau : le texte revient dans le champ et
      // la même clé sera réutilisée au réessai (aucune seconde opération).
      setText(body)
      setFailedText(body)
      setError(err.message || 'Le message n’a pas pu être traité.')
      notify('Message non traité', err.message || 'Réessayez dans un instant.')
    } finally {
      setBusy(false)
    }
  }

  async function send(event) {
    event.preventDefault()
    await doSend(text)
  }

  async function decidePending(action) {
    if (!pending || pendingBusy) return
    setPendingBusy(true)
    setError('')
    try {
      const result =
        action === 'confirm'
          ? await assistantApi.confirmPending(pending.id)
          : await assistantApi.cancelPending(pending.id)
      setPending(null)
      if (result?.message) {
        setMessages((list) => [
          ...list,
          { id: `a-${Date.now()}`, role: 'assistant', text: result.message, at: clock() },
        ])
      }
      notify(
        action === 'confirm' ? 'Opération confirmée' : 'Opération annulée',
        result?.message || 'Vos opérations sont à jour.',
      )
      await refresh()
    } catch (err) {
      setError(err.message || 'L’action n’a pas pu être enregistrée.')
      notify('Action impossible', err.message || 'Réessayez dans un instant.')
    } finally {
      setPendingBusy(false)
    }
  }

  function editText(value) {
    setText(value)
    if (failedText && normalizeDraftText(value) !== failedText) setFailedText(null)
  }

  return (
    <>
      <PageHeader
        eyebrow="Assistant WhatsApp"
        title="Votre boutique, à un message près."
        subtitle="Chaque message suit les mêmes règles que votre registre."
      />

      <div className={`connected${messagingConfigured ? '' : ' connected--warn'}`}>
        <span className="connected__badge">
          <span className={`dot ${messagingConfigured ? 'dot--ok' : 'dot--warn'}`} />
          {messagingConfigured
            ? 'WhatsApp connecté'
            : 'Aperçu · WhatsApp non connecté'}
        </span>
        <div>
          <p className="connected__phone">{botNumber}</p>
          <p className="connected__text">
            {messagingConfigured
              ? 'Canal automatisé BizSense AI · vos messages texte et vocaux sont reçus en toute sécurité et traités automatiquement.'
              : 'Canal automatisé BizSense AI · aperçu. Aucun message WhatsApp réel n’est envoyé ni reçu.'}
          </p>
        </div>
        <span className={`badge ${messagingConfigured ? 'badge--ok' : 'badge--warn'}`}>
          {messagingConfigured ? 'Connecté' : 'Aperçu'}
        </span>
      </div>

      <div className="grid grid--2 mt-gap" style={{ alignItems: 'start' }}>
        <div className="stack-gap">
          {messagingConfigured ? (
            <LinkWhatsApp />
          ) : (
            // Aucune liaison possible tant qu'aucun canal réel (Cloud,
            // Baileys ou Hybrid) n'est configuré : on l'annonce au lieu
            // d'afficher un bouton inopérant.
            <section className="card" aria-labelledby="link-unavailable-title">
              <h2
                className="card-title"
                id="link-unavailable-title"
                style={{ fontSize: 19 }}
              >
                Relier votre WhatsApp.
              </h2>
              <p className="card-sub">
                La liaison WhatsApp sera disponible lorsque le service WhatsApp sera configuré.
              </p>
            </section>
          )}
          <SupportCard />

          <section className="card" aria-labelledby="live-natural-title">
            <h2 className="card-title" id="live-natural-title">
              Dites-le naturellement.
            </h2>
            <p className="card-sub">
              L’assistant comprend une vente, une dépense ou une question sur vos chiffres réels.
            </p>

            <div className="prompt-list">
              {LIVE_PROMPTS.map((prompt, i) => (
                <button
                  type="button"
                  className="prompt prompt--button"
                  key={prompt}
                  onClick={() => editText(prompt)}
                >
                  <span className="prompt__num">{String(i + 1).padStart(2, '0')}</span>
                  <div>
                    <p className="prompt__title">Exemple</p>
                    <p className="prompt__example">« {prompt} »</p>
                  </div>
                </button>
              ))}
            </div>
          </section>

          <section className="card" aria-labelledby="live-limits-title">
            <h2 className="card-title" id="live-limits-title" style={{ fontSize: 19 }}>
              Ce que l’assistant fait pour vous.
            </h2>
            <p className="card-sub">
              Il enregistre vos opérations et répond à vos questions (« combien ai-je vendu ? »,
              « quel est mon solde ? ») avec les chiffres de votre commerce. Il ne force jamais une
              confirmation : les opérations ambiguës restent en attente.
            </p>
          </section>

          <ShopPhotoCard />
        </div>

        <div className="stack-gap">
          <section className="chat" aria-label="Conversation avec l’assistant">
            <div className="chat__head">
              <p className="chat__title">BizSense AI</p>
              <p className="chat__sub">
                Votre conversation avec BizSense
              </p>
            </div>
            <div className="chat__body">
              {messages.length === 0 ? (
                <div className="chat-empty">
                  <p className="chat-empty__title">Écrivez comme à votre assistant.</p>
                  <p className="chat-empty__text">
                    Par exemple : « Vente de 12 500 FCFA de riz, payée en espèces. » La réponse
                    est générée à partir de votre message.
                  </p>
                </div>
              ) : (
                messages.map((message) => (
                  <div
                    key={message.id}
                    className={`bubble${message.role === 'assistant' ? ' bubble--assistant' : ''}`}
                  >
                    {message.text}
                    <span className="bubble__meta">
                      {message.at}
                      {message.role === 'user' && <Icon name="checkDouble" size={11} strokeWidth={2} />}
                    </span>
                  </div>
                ))
              )}

              {pending && (
                <VoicePendingCard
                  pending={pending}
                  busy={pendingBusy}
                  onConfirm={() => decidePending('confirm')}
                  onCancel={() => decidePending('cancel')}
                  onModify={() =>
                    openAddTransaction({ draft: pending.payload, pendingId: pending.id })
                  }
                />
              )}

              {busy && <p className="chat__note">BizSense écrit…</p>}
              {error && (
                <>
                  <p className="chat__error" role="alert">
                    {error}
                  </p>
                  {failedText && (
                    <button
                      type="button"
                      className="btn btn--soft"
                      onClick={() => doSend(failedText, { isRetry: true })}
                      disabled={busy}
                    >
                      Réessayer l’envoi
                    </button>
                  )}
                </>
              )}

              <form className="chat-composer" onSubmit={send}>
                <input
                  className="input"
                  value={text}
                  onChange={(e) => editText(e.target.value)}
                  placeholder="Vente de 12 500 FCFA de riz…"
                  aria-label="Message à l’assistant"
                  disabled={busy}
                />
                <button type="submit" className="btn btn--primary" disabled={busy || !text.trim()}>
                  Envoyer
                </button>
              </form>
              <p className="chat__note">
                Votre conversation est privée et sécurisée.
              </p>
            </div>
          </section>

          {pendingSales.length > 0 && (
            <section className="card">
              <p className="card-title" style={{ fontSize: 18 }}>
                {pendingSales.length} vente(s) en attente de confirmation.
              </p>
              <p className="card-sub">
                Une vente ambiguë ne modifie pas vos soldes tant qu’elle n’est pas confirmée.
              </p>
              <button
                type="button"
                className="btn btn--soft btn--block"
                style={{ marginTop: 14 }}
                onClick={() => navigate('/')}
              >
                Voir dans la Vue d’ensemble
              </button>
            </section>
          )}
        </div>
      </div>
    </>
  )
}

export default function WhatsApp() {
  const { business, dispatch, notify, balances, isLive } = useStore()
  const { navigate } = useRouter()
  const [confirmed, setConfirmed] = useState(false)
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState({ amount: 12500, category: 'Épicerie', method: 'cash' })

  if (isLive) return <LiveAssistant navigate={navigate} />

  const link = whatsappLink(
    'Bonjour BizSense, je souhaite enregistrer une opération pour ' + business.name + '.',
  )

  function confirmSale() {
    dispatch({
      type: 'add-transaction',
      payload: {
        id: `tx-wa-${Date.now()}`,
        date: '2026-11-15',
        time: clock(),
        description: 'Vente · Riz',
        type: 'sale',
        method: draft.method,
        amount: Number(draft.amount) || 0,
        status: 'recorded',
      },
    })
    notify('Vente enregistrée', `${formatFCFA(draft.amount)} ajoutés à votre solde.`)
    setConfirmed(true)
    setEditing(false)
  }

  return (
    <>
      <PageHeader
        eyebrow="Assistant WhatsApp"
        title="Votre boutique, à un message près."
        subtitle="Enregistrez une vente ou consultez votre solde, sans ouvrir l’application."
      />

      <div className="connected">
        <span className="connected__badge">
          <span className="dot dot--warn" />
          Aperçu
        </span>
        <div>
          <p className="connected__phone">{WHATSAPP_NUMBER_DISPLAY}</p>
          <p className="connected__text">
            Canal automatisé BizSense AI · aperçu de l’assistant. Aucun message WhatsApp réel
            n’est envoyé ni reçu.
          </p>
        </div>
        <a className="btn btn--primary" href={link} target="_blank" rel="noreferrer">
          Ouvrir WhatsApp
          <Icon name="arrowRight" size={13} />
        </a>
      </div>

      <div className="grid grid--2 mt-gap" style={{ alignItems: 'start' }}>
        <div className="stack-gap">
          <SupportCard />

          <section className="card" aria-labelledby="natural-title">
            <h2 className="card-title" id="natural-title">
              Dites-le naturellement.
            </h2>
            <p className="card-sub">Quelques mots. Une chose de moins à retenir.</p>

            <div className="prompt-list">
              {PROMPTS.map((p, i) => (
                <div className="prompt" key={p.title}>
                  <span className="prompt__num">{String(i + 1).padStart(2, '0')}</span>
                  <div>
                    <p className="prompt__title">{p.title}</p>
                    <p className="prompt__example">{p.example}</p>
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section className="card card--dark" aria-labelledby="summary-title">
            <span className="insight__badge" style={{ display: 'inline-flex' }}>
              Lundi, en toute simplicité
            </span>
            <h2 className="card-title" id="summary-title" style={{ color: '#fff', marginTop: 16, fontSize: 24 }}>
              Votre résumé hebdomadaire. Livré.
            </h2>
            <p style={{ fontSize: 12, color: 'var(--on-dark-muted)', marginTop: 8 }}>
              Chaque lundi à 08:00, heure locale
            </p>
            <button
              type="button"
              className="btn btn--light btn--block"
              style={{ marginTop: 18 }}
              onClick={() => navigate('/parametres?tab=preferences')}
            >
              Gérer l’envoi du résumé
              <Icon name="arrowRight" size={13} />
            </button>
          </section>
        </div>

        <div className="stack-gap">
          <section className="chat" aria-label="Aperçu de la conversation WhatsApp">
            <div className="chat__head">
              <p className="chat__title">BizSense AI</p>
              <p className="chat__sub">Votre assistant financier · Aperçu de conversation</p>
            </div>
            <div className="chat__body">
              <p className="chat__date">Dimanche 15 novembre</p>

              <div className="bubble">
                Vente de {formatNumber(draft.amount)} FCFA de riz, payée en espèces.
                <span className="bubble__meta">
                  18:24
                  <Icon name="checkDouble" size={11} strokeWidth={2} />
                </span>
              </div>

              <div className="chat-card">
                <p className="chat-card__title">Enregistrons cette vente.</p>

                {editing ? (
                  <div className="chat-card__rows">
                    <label className="field" style={{ gap: 4 }}>
                      <span className="field-label">Montant (FCFA)</span>
                      <input
                        className="input"
                        inputMode="numeric"
                        value={formatNumber(draft.amount)}
                        onChange={(e) =>
                          setDraft((d) => ({ ...d, amount: Number(e.target.value.replace(/[^\d]/g, '')) || 0 }))
                        }
                      />
                    </label>
                    <label className="field" style={{ gap: 4 }}>
                      <span className="field-label">Catégorie</span>
                      <select
                        className="select"
                        value={draft.category}
                        onChange={(e) => setDraft((d) => ({ ...d, category: e.target.value }))}
                      >
                        {['Épicerie', 'Boissons', 'Maison', 'Produits frais'].map((c) => (
                          <option key={c} value={c}>{c}</option>
                        ))}
                      </select>
                    </label>
                    <label className="field" style={{ gap: 4 }}>
                      <span className="field-label">Paiement</span>
                      <select
                        className="select"
                        value={draft.method}
                        onChange={(e) => setDraft((d) => ({ ...d, method: e.target.value }))}
                      >
                        <option value="cash">Espèces</option>
                        <option value="tmoney">T-Money / Mixx by Yas</option>
                        <option value="flooz">Flooz (Moov Money)</option>
                      </select>
                    </label>
                  </div>
                ) : (
                  <div className="chat-card__rows">
                    <div className="chat-card__row">
                      <span>Montant</span>
                      <span>{formatFCFA(draft.amount)}</span>
                    </div>
                    <div className="chat-card__row">
                      <span>Catégorie</span>
                      <span>{draft.category}</span>
                    </div>
                    <div className="chat-card__row">
                      <span>Paiement</span>
                      <span>
                        {draft.method === 'cash'
                          ? 'Espèces'
                          : draft.method === 'tmoney'
                            ? 'T-Money / Mixx by Yas'
                            : 'Flooz (Moov Money)'}
                      </span>
                    </div>
                  </div>
                )}

                {!confirmed && (
                  <div className="chat-card__actions">
                    {editing ? (
                      <>
                        <button type="button" className="btn btn--primary" onClick={() => setEditing(false)}>
                          Valider
                        </button>
                        <button type="button" className="btn btn--soft" onClick={() => setEditing(false)}>
                          Annuler
                        </button>
                      </>
                    ) : (
                      <>
                        <button type="button" className="btn btn--primary" onClick={confirmSale}>
                          Confirmer la vente
                        </button>
                        <button type="button" className="btn btn--soft" onClick={() => setEditing(true)}>
                          Modifier
                        </button>
                      </>
                    )}
                  </div>
                )}
              </div>

              {confirmed && (
                <div className="chat-confirm">
                  <p className="chat-confirm__line">
                    <Icon name="check" size={13} strokeWidth={2.6} />
                    Vente enregistrée. Tout est à jour.
                  </p>
                  <p className="chat-confirm__meta">
                    Solde en espèces : {formatFCFA(balances.cash)}
                  </p>
                </div>
              )}

              <p className="chat__note">Vous confirmez toujours avant l’enregistrement.</p>
            </div>
          </section>

          <section className="card" aria-labelledby="private-title">
            <h2 className="card-title" id="private-title" style={{ fontSize: 19 }}>
              Votre boutique reste la vôtre.
            </h2>
            <p className="card-sub">
              Aucun groupe. Aucun message envoyé à vos clients sans votre accord.
            </p>
          </section>

          <ShopPhotoCard />
        </div>
      </div>
    </>
  )
}
