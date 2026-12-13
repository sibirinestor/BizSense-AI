import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import { Modal, Segmented } from './ui.jsx'
import { useStore } from '../lib/store.jsx'
import { assistantApi } from '../lib/api.js'
import {
  METHOD_LABELS,
  formatDateLong,
  formatFCFA,
  formatNumber,
} from '../lib/format.js'
import { MOBILE_MONEY_SHORT } from '../lib/mobileMoney.js'
import {
  draftAmount,
  draftCustomer,
  draftDate,
  draftDescription,
  draftPaymentMethod,
  draftQuantity,
  isSaleDraft,
} from '../lib/draftMapping.js'

const UIContext = createContext(null)

const DEMO_DAY = '2026-11-15'
const todayISO = () => new Date().toISOString().slice(0, 10)

function daysFromNow(days) {
  const date = new Date()
  date.setDate(date.getDate() + days)
  return date.toISOString().slice(0, 10)
}

function clock() {
  const d = new Date()
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

const TYPE_OPTIONS = [
  { value: 'sale', label: 'Vente' },
  { value: 'expense', label: 'Dépense' },
  { value: 'credit', label: 'Crédit' },
  { value: 'withdrawal', label: 'Retrait personnel' },
  { value: 'contribution', label: 'Apport propriétaire' },
  { value: 'transfer', label: 'Transfert interne' },
]

const METHOD_OPTIONS = [
  { value: 'cash', label: 'Espèces' },
  { value: 'momo', label: MOBILE_MONEY_SHORT },
  { value: 'tmoney', label: 'T-Money / Mixx by Yas' },
  { value: 'flooz', label: 'Flooz (Moov Money)' },
]

const SALE_CATEGORIES = ['Épicerie', 'Boissons', 'Maison', 'Produits frais', 'Autre']
const EXPENSE_CATEGORIES = [
  'Stock',
  'Transport',
  'Charges',
  'Fournitures',
  'Frais Mobile Money',
  'Autre',
]
const TRANSFER_DIRECTIONS = [
  { value: 'cash_to_momo', label: 'Caisse → Mobile Money' },
  { value: 'momo_to_cash', label: 'Mobile Money → Caisse' },
]

export function UIProvider({ children }) {
  const [addOpen, setAddOpen] = useState(false)
  const [addType, setAddType] = useState('sale')
  const [addDraft, setAddDraft] = useState(null)
  const [addPendingId, setAddPendingId] = useState(null)
  const [repayId, setRepayId] = useState(null)
  const [correctionId, setCorrectionId] = useState(null)

  const value = useMemo(
    () => ({
      openAddTransaction: (options = {}) => {
        setAddType(options.type || 'sale')
        setAddDraft(options.draft || null)
        setAddPendingId(options.pendingId || options.draft?.pending_confirmation_id || null)
        setAddOpen(true)
      },
      openRepayment: (creditId) => setRepayId(creditId),
      openCorrection: (transactionId) => setCorrectionId(transactionId),
    }),
    [],
  )

  return (
    <UIContext.Provider value={value}>
      {children}
      <AddTransactionModal
        open={addOpen}
        initialType={addType}
        initialDraft={addDraft}
        initialPendingId={addPendingId}
        onClose={() => {
          // REG-L1 : prévenir la page porteuse de l'aperçu pour recharger
          // son état réel (modifié, confirmé ou annulé) au lieu d'un aperçu périmé.
          const changedPendingId = addPendingId
          setAddDraft(null)
          setAddPendingId(null)
          setAddOpen(false)
          if (changedPendingId && typeof window !== 'undefined') {
            window.dispatchEvent(
              new CustomEvent('bizsense:pending-changed', {
                detail: { pendingId: changedPendingId },
              }),
            )
          }
        }}
      />
      <RepaymentModal creditId={repayId} onClose={() => setRepayId(null)} />
      <CorrectionModal
        transactionId={correctionId}
        onClose={() => setCorrectionId(null)}
      />
    </UIContext.Provider>
  )
}

export function useUI() {
  const ctx = useContext(UIContext)
  if (!ctx) throw new Error('useUI doit être utilisé dans UIProvider')
  return ctx
}

/* ------------------------------------------------------------------ */
/* Ajouter une transaction                                            */
/* ------------------------------------------------------------------ */

function AddTransactionModal({ open, initialType, initialDraft, initialPendingId, onClose }) {
  const { dispatch, notify, isLive, createTransaction, createCreditSale, refresh } = useStore()
  const [type, setType] = useState(initialType)
  const [amount, setAmount] = useState('')
  const [description, setDescription] = useState('')
  const [category, setCategory] = useState('Épicerie')
  const [method, setMethod] = useState('cash')
  const [date, setDate] = useState(isLive ? todayISO() : DEMO_DAY)
  const [customer, setCustomer] = useState('')
  const [dueDate, setDueDate] = useState(isLive ? daysFromNow(5) : '2026-11-20')
  const [transferDirection, setTransferDirection] = useState('cash_to_momo')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const [lastInitial, setLastInitial] = useState(initialType)
  const [lastDraft, setLastDraft] = useState(null)
  const [draftPendingId, setDraftPendingId] = useState(null)
  if (open && initialType !== lastInitial) {
    setLastInitial(initialType)
    setType(initialType)
  }
  if (open && initialDraft && initialDraft !== lastDraft) {
    setLastDraft(initialDraft)
    setDraftPendingId(initialPendingId || initialDraft.pending_confirmation_id || null)
    const op = Array.isArray(initialDraft.operations) ? initialDraft.operations[0] : null
    if (isSaleDraft(initialDraft)) {
      setType('sale')
    } else if (op) {
      if (op.transaction_type === 'expense') setType('expense')
      else if (op.transaction_type === 'internal_transfer') setType('transfer')
      else if (op.transaction_type === 'personal_withdrawal') setType('withdrawal')
      else if (op.transaction_type === 'owner_contribution') setType('contribution')
      else if (op.transaction_type === 'credit_sale') setType('credit')
      else setType('sale')
    }
    const nextAmount = draftAmount(initialDraft)
    setAmount(nextAmount > 0 ? String(nextAmount) : '')
    const nextDescription = draftDescription(initialDraft)
    if (nextDescription) setDescription(nextDescription)
    if (op?.category) setCategory(String(op.category))
    const nextCustomer = draftCustomer(initialDraft)
    if (nextCustomer) setCustomer(nextCustomer)
    const nextMethod = draftPaymentMethod(initialDraft)
    if (nextMethod) setMethod(nextMethod)
    const nextDate = draftDate(initialDraft)
    if (nextDate) setDate(nextDate)
    if (op?.source_account && op?.destination_account) {
      setTransferDirection(op.source_account === 'cash' ? 'cash_to_momo' : 'momo_to_cash')
    }
  }
  if (!open && lastDraft) {
    setLastDraft(null)
    setDraftPendingId(null)
  }

  useEffect(() => {
    if (!open) return
    setError('')
    setSubmitting(false)
    if (initialDraft) {
      // Le brouillon vient de fournir montant, date et moyen de paiement :
      // les réinitialiser ici écrasait la date et vidait le montant.
      setDraftPendingId(
        (prev) => prev || initialPendingId || initialDraft.pending_confirmation_id || null,
      )
      return
    }
    setDate(isLive ? todayISO() : DEMO_DAY)
    setDueDate(isLive ? daysFromNow(5) : '2026-11-20')
    setMethod('cash')
    setDraftPendingId(initialPendingId || null)
  }, [open, isLive, initialPendingId, initialDraft])

  const value = Number(amount) || 0
  // Un brouillon de vente se met à jour puis se confirme : le bouton ne doit pas
  // promettre un enregistrement immédiat.
  const saleDraftMode = Boolean(draftPendingId && isSaleDraft(initialDraft))
  const categories = type === 'expense' ? EXPENSE_CATEGORIES : SALE_CATEGORIES
  const methods = isLive
    ? METHOD_OPTIONS.filter((option) => option.value === 'cash' || option.value === 'momo')
    : METHOD_OPTIONS
  const transferOptions = TRANSFER_DIRECTIONS
  const sourceAccount = transferDirection === 'cash_to_momo' ? 'cash' : 'mobile_money'
  const destinationAccount = transferDirection === 'cash_to_momo' ? 'mobile_money' : 'cash'
  const sourceLabel = transferDirection === 'cash_to_momo' ? 'la caisse' : 'le Mobile Money'
  const destinationLabel = transferDirection === 'cash_to_momo' ? 'le Mobile Money' : 'la caisse'

  function reset() {
    setType(initialType)
    setCategory(initialType === 'expense' ? 'Stock' : 'Épicerie')
    setAmount('')
    setDescription('')
    setMethod('cash')
    setDate(isLive ? todayISO() : DEMO_DAY)
    setCustomer('')
    setDueDate(isLive ? daysFromNow(5) : '2026-11-20')
    setTransferDirection('cash_to_momo')
    setError('')
    setSubmitting(false)
  }

  function changeType(next) {
    setType(next)
    setCategory(next === 'expense' ? 'Stock' : 'Épicerie')
    setError('')
  }

  async function submit(e) {
    e.preventDefault()
    if (submitting) return
    if (draftPendingId) {
      if (value <= 0) {
        setError('Indiquez un montant supérieur à zéro.')
        return
      }
      if (type !== 'transfer' && !description.trim()) {
        setError('Ajoutez une courte description pour retrouver cette opération.')
        return
      }
      if (type === 'credit' && !customer.trim()) {
        setError('Indiquez le nom du client pour suivre ce crédit.')
        return
      }
      if (isSaleDraft(initialDraft)) {
        // Un aperçu de vente se corrige par ses lignes, pas par une opération
        // financière : le montant saisi est le total de la ligne.
        const quantity = draftQuantity(initialDraft)
        setSubmitting(true)
        setError('')
        try {
          await assistantApi.patchPending(draftPendingId, {
            operations: [
              {
                operation_index: 1,
                payment_method: method === 'cash' ? 'cash' : 'mobile_money',
                customer_name: customer.trim() || null,
                lines: [
                  {
                    line_index: 1,
                    description: description.trim(),
                    quantity,
                    line_total_hint: value,
                  },
                ],
              },
            ],
          })
          // Le formulaire est l'étape de vérification : la confirmation suit
          // immédiatement, sans laisser la vente à moitié enregistrée.
          const decision = await assistantApi.confirmPending(draftPendingId)
          if (decision?.ok) {
            await refresh?.()
            notify(
              'Vente enregistrée',
              decision.message || `${formatFCFA(value)} ajoutés à votre solde.`,
            )
            reset()
            onClose()
          } else {
            const message = decision?.message || 'La vente n’a pas pu être enregistrée.'
            setError(message)
            notify('Vente à vérifier', message)
          }
        } catch (err) {
          setError(err?.message || 'L’aperçu de vente n’a pas pu être mis à jour.')
        } finally {
          setSubmitting(false)
        }
        return
      }
      const transferDescription =
        description.trim() ||
        `Transfert ${transferDirection === 'cash_to_momo' ? 'Caisse → Mobile Money' : 'Mobile Money → Caisse'}`
      const transactionType =
        type === 'sale'
          ? method === 'cash'
            ? 'cash_sale'
            : 'mobile_money_sale'
          : type === 'credit'
            ? 'credit_sale'
            : type === 'contribution'
              ? 'owner_contribution'
              : type === 'withdrawal'
                ? 'personal_withdrawal'
                : type === 'transfer'
                  ? 'internal_transfer'
                  : 'expense'
      const paymentMethod =
        type === 'transfer'
          ? sourceAccount === 'cash'
            ? 'cash'
            : 'mobile_money'
          : method === 'cash'
            ? 'cash'
            : 'mobile_money'
      setSubmitting(true)
      setError('')
      try {
        await assistantApi.patchPending(draftPendingId, {
          operations: [
            {
              operation_index: 1,
              transaction_type: transactionType,
              amount: value,
              description: description.trim() || transferDescription,
              category: type === 'transfer' || type === 'withdrawal' ? null : category.trim() || null,
              payment_method: paymentMethod,
              occurred_at: new Date(`${date}T12:00:00`).toISOString(),
              customer_name: type === 'credit' ? customer.trim() : null,
              source_account: type === 'transfer' ? sourceAccount : null,
              destination_account: type === 'transfer' ? destinationAccount : null,
            },
          ],
        })
        notify('Brouillon mis à jour', 'Les modifications ont été enregistrées dans l’aperçu. Confirmez pour enregistrer.')
        reset()
        onClose()
      } catch (err) {
        setError(err?.message || 'Le brouillon n’a pas pu être mis à jour.')
      } finally {
        setSubmitting(false)
      }
      return
    }
    if (value <= 0) {
      setError('Indiquez un montant supérieur à zéro.')
      return
    }
    if (type !== 'transfer' && !description.trim()) {
      setError('Ajoutez une courte description pour retrouver cette opération.')
      return
    }
    if (type === 'credit' && !customer.trim()) {
      setError('Indiquez le nom du client pour suivre ce crédit.')
      return
    }
    const transferDescription =
      description.trim() ||
      `Transfert ${transferDirection === 'cash_to_momo' ? 'Caisse → Mobile Money' : 'Mobile Money → Caisse'}`

    if (isLive) {
      setSubmitting(true)
      setError('')
      try {
        if (type === 'credit') {
          await createCreditSale({
            customerName: customer.trim(),
            amount: value,
            dueDate,
            description: description.trim(),
          })
          notify(
            'Crédit client enregistré',
            `${customer.trim()} · ${formatFCFA(value)} à recouvrer.`,
          )
        } else if (type === 'transfer') {
          await createTransaction({
            transaction_type: 'internal_transfer',
            amount: value,
            payment_method: sourceAccount === 'cash' ? 'cash' : 'mobile_money',
            source_account: sourceAccount,
            destination_account: destinationAccount,
            description: transferDescription,
            occurred_at: new Date(`${date}T12:00:00`).toISOString(),
          })
          notify(
            'Transfert enregistré',
            `${formatFCFA(value)} déplacés de ${sourceLabel} vers ${destinationLabel}. Votre trésorerie totale est inchangée.`,
          )
        } else {
          await createTransaction({
            transaction_type:
              type === 'sale'
                ? method === 'cash'
                  ? 'cash_sale'
                  : 'mobile_money_sale'
                : type === 'contribution'
                  ? 'owner_contribution'
                  : type === 'withdrawal'
                    ? 'personal_withdrawal'
                    : 'expense',
            amount: value,
            payment_method: method === 'cash' ? 'cash' : 'mobile_money',
            category: type === 'withdrawal' ? null : category.trim() || null,
            description: description.trim(),
            occurred_at: new Date(`${date}T12:00:00`).toISOString(),
          })
          notify(
            type === 'sale'
              ? 'Vente enregistrée'
              : type === 'contribution'
                ? 'Apport enregistré'
                : type === 'withdrawal'
                  ? 'Retrait personnel enregistré'
                  : 'Dépense enregistrée',
            `${formatFCFA(value)} ${type === 'sale' || type === 'contribution' ? 'ajoutés à' : 'retirés de'} votre solde ${(METHOD_LABELS[method] || '').toLowerCase()}.`,
          )
        }
        reset()
        onClose()
      } catch (err) {
        setError(err.message || 'L’opération n’a pas pu être enregistrée.')
      } finally {
        setSubmitting(false)
      }
      return
    }

    const payload = {
      id: `tx-${Date.now()}`,
      date,
      time: clock(),
      description: type === 'transfer' ? transferDescription : description.trim(),
      type,
      method: type === 'credit' ? null : type === 'transfer' ? sourceAccount : method,
      amount: value,
      status: 'recorded',
      ...(type === 'credit' ? { customer: customer.trim(), dueDate } : {}),
      ...(type === 'transfer'
        ? { transferFrom: sourceAccount, transferTo: destinationAccount }
        : {}),
    }

    dispatch({ type: 'add-transaction', payload })

    const labels = {
      sale: ['Vente enregistrée', `${formatFCFA(value)} ajoutés à votre solde.`],
      expense: ['Dépense enregistrée', `${formatFCFA(value)} retirés de votre solde.`],
      credit: ['Crédit client enregistré', `${customer.trim()} · ${formatFCFA(value)} à recouvrer.`],
      contribution: ['Apport enregistré', `${formatFCFA(value)} ajoutés à votre trésorerie.`],
      withdrawal: [
        'Retrait personnel enregistré',
        `${formatFCFA(value)} retirés de votre solde ${(METHOD_LABELS[method] || '').toLowerCase()}, hors dépenses du commerce.`,
      ],
      transfer: [
        'Transfert enregistré',
        `${formatFCFA(value)} déplacés de ${sourceLabel} vers ${destinationLabel}.`,
      ],
    }
    notify(...labels[type])
    reset()
    onClose()
  }

  const helper = saleDraftMode
    ? `La vente sera enregistrée pour ${formatFCFA(value)}. Vérifiez le moyen de paiement avant de confirmer.`
    : isLive
    ? type === 'transfer'
      ? `${formatFCFA(value)} seront retirés de ${sourceLabel} et ajoutés à ${destinationLabel}. Le total de votre trésorerie ne change pas.`
      : type === 'credit'
        ? 'Ce crédit sera suivi jusqu’au paiement. Votre solde ne change pas tout de suite.'
        : `Votre solde ${(METHOD_LABELS[method] || '').toLowerCase()} sera mis à jour de ${formatFCFA(value)}.`
    : type === 'transfer'
      ? `${formatFCFA(value)} passeront de ${sourceLabel} à ${destinationLabel}, sans changer votre trésorerie totale.`
      : type === 'sale'
      ? `Cette vente ajoutera ${formatFCFA(value)} à votre solde ${METHOD_LABELS[method].toLowerCase()}.`
      : type === 'contribution'
        ? `Cet apport ajoutera ${formatFCFA(value)} à votre trésorerie sans être compté comme une vente.`
        : type === 'withdrawal'
        ? `Ce retrait personnel retirera ${formatFCFA(value)} de votre solde ${METHOD_LABELS[method].toLowerCase()}, sans être compté comme une dépense du commerce.`
        : type === 'expense'
        ? `Cette dépense retirera ${formatFCFA(value)} de votre solde ${METHOD_LABELS[method].toLowerCase()}.`
        : 'Ce crédit n’affecte pas votre solde tant qu’il n’est pas remboursé.'

  return (
    <Modal
      open={open}
      onClose={() => {
        reset()
        onClose()
      }}
      title={
        isSaleDraft(initialDraft)
          ? 'Une vente, à confirmer.'
          : type === 'expense'
            ? 'Une dépense, notée net.'
            : type === 'credit'
              ? 'Un crédit, suivi de près.'
              : type === 'transfer'
                ? 'Un transfert, sans perte.'
                : type === 'withdrawal'
                  ? 'Un retrait personnel, distinct des dépenses.'
                  : 'Une vente, enregistrée.'
      }
      subtitle="Quelques détails maintenant. Une vision plus claire ensuite."
      footer={
        <>
          <button
            type="submit"
            form="form-transaction"
            className="btn btn--primary btn--lg btn--block"
            disabled={submitting}
          >
            {submitting
              ? 'Enregistrement…'
              : saleDraftMode
                ? 'Enregistrer la vente'
                : type === 'expense'
                  ? 'Enregistrer la dépense'
                  : type === 'credit'
                    ? 'Enregistrer le crédit'
                    : type === 'transfer'
                      ? 'Enregistrer le transfert'
                      : type === 'withdrawal'
                        ? 'Enregistrer le retrait'
                        : 'Enregistrer la vente'}
            {!submitting && value > 0 ? ` · ${formatFCFA(value)}` : ''}
          </button>
          <p className="modal__hint">
            {saleDraftMode
              ? 'La vente est enregistrée dans votre registre dès cette confirmation.'
              : isLive
                ? 'L’opération est enregistrée dans votre registre et reste modifiable.'
                : 'L’opération apparaît immédiatement dans votre registre.'}
          </p>
        </>
      }
    >
      <form id="form-transaction" className="form-stack" onSubmit={submit}>
        {isSaleDraft(initialDraft) ? null : (
          <Segmented options={TYPE_OPTIONS} value={type} onChange={changeType} ariaLabel="Type d’opération" />
        )}

        <div className="amount-hero">
          <div style={{ flex: 1 }}>
            <p className="amount-hero__label">Montant</p>
            <div className="amount-hero__field">
              <input
                className="amount-hero__input"
                inputMode="numeric"
                value={amount ? formatNumber(Number(amount)) : ''}
                onChange={(e) => {
                  setAmount(e.target.value.replace(/[^\d]/g, '').slice(0, 9))
                  setError('')
                }}
                placeholder="0"
                aria-label="Montant en FCFA"
              />
              <span className="amount-hero__unit">FCFA</span>
            </div>
          </div>
        </div>

        {type === 'transfer' && (
          <div className="field">
            <span className="field-label">Sens du transfert</span>
            <Segmented
              options={transferOptions}
              value={transferDirection}
              onChange={setTransferDirection}
              ariaLabel="Sens du transfert"
            />
          </div>
        )}

        <div className="field">
          <label htmlFor="tx-description">Description{type === 'transfer' ? ' (facultatif)' : ''}</label>
          <input
            id="tx-description"
            className="input"
            value={description}
            onChange={(e) => {
              setDescription(e.target.value)
              setError('')
            }}
            placeholder={
              type === 'expense'
                ? 'Ex. : stock au marché'
                : type === 'transfer'
                  ? 'Ex. : alimentation du Mobile Money'
                  : 'Ex. : vente de riz'
            }
            maxLength={60}
          />
        </div>

        {type !== 'transfer' && type !== 'withdrawal' && (
          <div className="field">
            <label htmlFor="tx-category">Catégorie</label>
            <select
              id="tx-category"
              className="select"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              {categories.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
        )}

        {type === 'transfer' ? null : type === 'credit' ? (
          <>
            <div className="field">
              <label htmlFor="tx-customer">Client</label>
              <input
                id="tx-customer"
                className="input"
                value={customer}
                onChange={(e) => {
                  setCustomer(e.target.value)
                  setError('')
                }}
                placeholder="Nom du client"
              />
            </div>
            <div className="field">
              <label htmlFor="tx-due">Échéance</label>
              <input
                id="tx-due"
                className="input"
                type="date"
                value={dueDate}
                onChange={(e) => setDueDate(e.target.value)}
              />
            </div>
          </>
        ) : (
          <div className="field">
            <span className="field-label">Moyen de paiement</span>
            <Segmented options={methods} value={method} onChange={setMethod} ariaLabel="Moyen de paiement" />
          </div>
        )}

        {saleDraftMode ? (
          <p className="field-hint">
            Date de la vente : {formatDateLong(`${date}T12:00:00`)}. La date d’un
            aperçu de vente ne se modifie pas ici.
          </p>
        ) : (
          <div className="field">
            <label htmlFor="tx-date">Date</label>
            <input
              id="tx-date"
              className="input"
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
            />
          </div>
        )}

        {error && (
          <p role="alert" style={{ fontSize: 12, color: 'var(--danger-ink)', fontWeight: 600 }}>
            {error}
          </p>
        )}

        <p className="field-hint" style={{ textAlign: 'center' }}>
          {helper}
        </p>
      </form>
    </Modal>
  )
}

/* ------------------------------------------------------------------ */
/* Corriger une opération confirmée                                   */
/* ------------------------------------------------------------------ */

function CorrectionModal({ transactionId, onClose }) {
  const { transactions, correctTransaction, cancelTransaction, notify } = useStore()
  const tx = transactions.find((item) => item.id === transactionId)
  const [amount, setAmount] = useState('')
  const [category, setCategory] = useState('')
  const [description, setDescription] = useState('')
  const [reason, setReason] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [touchedFor, setTouchedFor] = useState(null)

  if (tx && touchedFor !== tx.id) {
    setTouchedFor(tx.id)
    setAmount(String(tx.amount))
    setCategory(tx.category || '')
    setDescription(tx.description || '')
    setReason('')
    setError('')
    setSubmitting(false)
  }

  if (!tx) return null
  const value = Number(amount) || 0
  const invalid = value <= 0 || reason.trim().length < 3 || submitting

  async function submit(event) {
    event.preventDefault()
    if (invalid) return
    setSubmitting(true)
    setError('')
    try {
      await correctTransaction(tx.id, {
        amount: value,
        category: category.trim(),
        description: description.trim(),
        reason: reason.trim(),
      })
      notify('Opération corrigée', 'Le solde et l’historique ont été mis à jour.')
      setTouchedFor(null)
      onClose()
    } catch (err) {
      setError(err.message || 'La correction n’a pas pu être enregistrée.')
    } finally {
      setSubmitting(false)
    }
  }

  async function cancelOperation() {
    if (reason.trim().length < 3 || cancelling) return
    setCancelling(true)
    setError('')
    try {
      await cancelTransaction(tx.id, { reason: reason.trim() })
      notify(
        'Opération annulée',
        'L’opération reste dans l’historique et les soldes ont été recalculés.',
      )
      setTouchedFor(null)
      onClose()
    } catch (err) {
      setError(err.message || 'L’annulation n’a pas pu être enregistrée.')
    } finally {
      setCancelling(false)
    }
  }

  return (
    <Modal
      open
      onClose={() => {
        setTouchedFor(null)
        onClose()
      }}
      title="Corriger une opération."
      subtitle="La modification est conservée dans l’historique ; l’opération n’est jamais supprimée."
      footer={
        <>
          <button
            type="submit"
            form="form-correction"
            className="btn btn--primary btn--lg btn--block"
            disabled={invalid}
          >
            {submitting ? 'Correction…' : 'Enregistrer la correction'}
          </button>
          <p className="modal__hint">L’historique conserve la version précédente.</p>
        </>
      }
    >
      <form id="form-correction" className="form-stack" onSubmit={submit}>
        <div className="summary-box">
          <p className="summary-box__label">Opération d’origine</p>
          <p className="summary-box__value num">{formatFCFA(tx.amount)}</p>
          <p className="field-hint">{tx.description}</p>
        </div>

        <div className="field">
          <label htmlFor="corr-amount">Montant corrigé (FCFA)</label>
          <input
            id="corr-amount"
            className="input"
            inputMode="numeric"
            value={amount ? formatNumber(Number(amount)) : ''}
            onChange={(e) => setAmount(e.target.value.replace(/[^\d]/g, '').slice(0, 9))}
          />
        </div>

        <div className="field">
          <label htmlFor="corr-category">Catégorie</label>
          <input
            id="corr-category"
            className="input"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            maxLength={120}
          />
        </div>

        <div className="field">
          <label htmlFor="corr-description">Description</label>
          <input
            id="corr-description"
            className="input"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            maxLength={200}
          />
        </div>

        <div className="field">
          <label htmlFor="corr-reason">Motif de la correction</label>
          <input
            id="corr-reason"
            className="input"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Ex. : montant saisi deux fois trop élevé"
            maxLength={500}
          />
        </div>

        {error && (
          <p role="alert" style={{ fontSize: 12, color: 'var(--danger-ink)', fontWeight: 600 }}>
            {error}
          </p>
        )}

        <p className="field-hint">
          Les opérations liées à une vente ou à un crédit se modifient depuis leur page.
        </p>

        <button
          type="button"
          className="btn btn--soft btn--block"
          onClick={cancelOperation}
          disabled={reason.trim().length < 3 || cancelling || submitting}
        >
          {cancelling ? 'Annulation…' : 'Annuler complètement cette opération'}
        </button>
        <p className="field-hint" style={{ textAlign: 'center' }}>
          L’opération reste dans l’historique et les soldes sont recalculés.
        </p>
      </form>
    </Modal>
  )
}

/* ------------------------------------------------------------------ */
/* Enregistrer un remboursement                                       */
/* ------------------------------------------------------------------ */

function RepaymentModal({ creditId, onClose }) {
  const { credits, dispatch, notify, isLive, repayReceivable } = useStore()
  const credit = credits.find((c) => c.id === creditId)
  const defaultDate = isLive ? todayISO() : DEMO_DAY

  const [amount, setAmount] = useState('')
  const [method, setMethod] = useState('cash')
  const [date, setDate] = useState(defaultDate)
  const [touchedFor, setTouchedFor] = useState(null)
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  if (credit && touchedFor !== credit.id) {
    setTouchedFor(credit.id)
    setAmount(String(credit.balance))
    setMethod('cash')
    setDate(isLive ? todayISO() : DEMO_DAY)
    setError('')
    setSubmitting(false)
  }

  if (!credit) return null

  const value = Math.min(Number(amount) || 0, credit.balance)
  const remaining = Math.max(0, credit.balance - value)
  const invalid = value <= 0 || submitting
  const methods = isLive
    ? METHOD_OPTIONS.filter((m) => m.value === 'cash' || m.value === 'momo')
    : METHOD_OPTIONS

  async function submit(e) {
    e.preventDefault()
    if (invalid) return

    if (isLive) {
      setSubmitting(true)
      setError('')
      try {
        await repayReceivable(credit.id, {
          amount: value,
          payment_method: method === 'cash' ? 'cash' : 'mobile_money',
          occurred_at: new Date(`${date}T12:00:00`).toISOString(),
        })
        notify('Remboursement enregistré', `${credit.name} · ${formatFCFA(value)} encaissés.`)
        setTouchedFor(null)
        onClose()
      } catch (err) {
        setError(err.message || 'Le remboursement n’a pas pu être enregistré.')
      } finally {
        setSubmitting(false)
      }
      return
    }

    dispatch({
      type: 'record-repayment',
      payload: { creditId: credit.id, amount: value, method, date, time: clock() },
    })
    notify('Remboursement enregistré', `${credit.name} · ${formatFCFA(value)} encaissés.`)
    setTouchedFor(null)
    onClose()
  }

  return (
    <Modal
      open
      onClose={() => {
        setTouchedFor(null)
        onClose()
      }}
      title="Chaque remboursement compte."
      subtitle="Une trace claire, et une relation préservée."
      footer={
        <>
          <button type="submit" form="form-repayment" className="btn btn--primary btn--lg btn--block" disabled={invalid}>
            {submitting
              ? 'Enregistrement…'
              : `Enregistrer le remboursement${value > 0 ? ` · ${formatFCFA(value)}` : ''}`}
          </button>
          <p className="modal__hint">Aucun rappel ne sera envoyé au client.</p>
        </>
      }
    >
      <form id="form-repayment" className="form-stack" onSubmit={submit}>
        <div className="customer-hero">
          <p className="customer-hero__name">{credit.name}</p>
          <p className="customer-hero__value num">{formatFCFA(credit.balance)}</p>
          <p className="customer-hero__meta">
            Solde dû · échéance {credit.dueDate ? `du ${formatDateLong(credit.dueDate)}` : 'non définie'}
          </p>
        </div>

        <div className="field">
          <label htmlFor="repay-amount">Montant reçu (FCFA)</label>
          <input
            id="repay-amount"
            className="input"
            inputMode="numeric"
            value={amount ? formatNumber(Number(amount)) : ''}
            onChange={(e) => {
              const digits = e.target.value.replace(/[^\d]/g, '').slice(0, 9)
              setAmount(String(Math.min(Number(digits) || 0, credit.balance)))
            }}
          />
        </div>

        <div className="field">
          <span className="field-label">Moyen de paiement</span>
          <Segmented options={methods} value={method} onChange={setMethod} ariaLabel="Moyen de paiement" />
        </div>

        <div className="field">
          <label htmlFor="repay-date">Date</label>
          <input
            id="repay-date"
            className="input"
            type="date"
            value={date}
            onChange={(e) => setDate(e.target.value)}
          />
        </div>

        <div className="summary-box">
          <p className="summary-box__label">Solde après ce remboursement</p>
          <p className="summary-box__value num">{formatFCFA(remaining)}</p>
        </div>

        {error && (
          <p role="alert" style={{ fontSize: 12, color: 'var(--danger-ink)', fontWeight: 600 }}>
            {error}
          </p>
        )}

        <p className="field-hint" style={{ textAlign: 'center' }}>
          Seul le montant reçu sera ajouté à votre solde.
        </p>
      </form>
    </Modal>
  )
}
