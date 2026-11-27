import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import { Modal, Segmented } from './ui.jsx'
import { useStore } from '../lib/store.jsx'
import {
  METHOD_LABELS,
  formatDateLong,
  formatFCFA,
  formatNumber,
} from '../lib/format.js'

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
]

const METHOD_OPTIONS = [
  { value: 'cash', label: 'Espèces' },
  { value: 'momo', label: 'Mobile Money' },
  { value: 'tmoney', label: 'TMoney' },
  { value: 'flooz', label: 'Flooz' },
]

const SALE_CATEGORIES = ['Épicerie', 'Boissons', 'Maison', 'Produits frais', 'Autre']
const EXPENSE_CATEGORIES = ['Stock', 'Transport', 'Charges', 'Fournitures', 'Autre']

export function UIProvider({ children }) {
  const [addOpen, setAddOpen] = useState(false)
  const [addType, setAddType] = useState('sale')
  const [repayId, setRepayId] = useState(null)
  const [correctionId, setCorrectionId] = useState(null)

  const value = useMemo(
    () => ({
      openAddTransaction: (options = {}) => {
        setAddType(options.type || 'sale')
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
        onClose={() => setAddOpen(false)}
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

function AddTransactionModal({ open, initialType, onClose }) {
  const { dispatch, notify, isLive, createTransaction, createCreditSale } = useStore()
  const [type, setType] = useState(initialType)
  const [amount, setAmount] = useState('')
  const [description, setDescription] = useState('')
  const [category, setCategory] = useState('Épicerie')
  const [method, setMethod] = useState('cash')
  const [date, setDate] = useState(isLive ? todayISO() : DEMO_DAY)
  const [customer, setCustomer] = useState('')
  const [dueDate, setDueDate] = useState(isLive ? daysFromNow(5) : '2026-11-20')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const [lastInitial, setLastInitial] = useState(initialType)
  if (open && initialType !== lastInitial) {
    setLastInitial(initialType)
    setType(initialType)
  }

  useEffect(() => {
    if (!open) return
    setDate(isLive ? todayISO() : DEMO_DAY)
    setDueDate(isLive ? daysFromNow(5) : '2026-11-20')
    setMethod('cash')
    setError('')
    setSubmitting(false)
  }, [open, isLive])

  const value = Number(amount) || 0
  const categories = type === 'expense' ? EXPENSE_CATEGORIES : SALE_CATEGORIES
  const methods = isLive
    ? METHOD_OPTIONS.filter((option) => option.value === 'cash' || option.value === 'momo')
    : METHOD_OPTIONS

  function reset() {
    setType(initialType)
    setCategory(initialType === 'expense' ? 'Stock' : 'Épicerie')
    setAmount('')
    setDescription('')
    setMethod('cash')
    setDate(isLive ? todayISO() : DEMO_DAY)
    setCustomer('')
    setDueDate(isLive ? daysFromNow(5) : '2026-11-20')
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
    if (value <= 0) {
      setError('Indiquez un montant supérieur à zéro.')
      return
    }
    if (!description.trim()) {
      setError('Ajoutez une courte description pour retrouver cette opération.')
      return
    }
    if (type === 'credit' && !customer.trim()) {
      setError('Indiquez le nom du client pour suivre ce crédit.')
      return
    }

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
        } else {
          await createTransaction({
            transaction_type:
              type === 'sale'
                ? method === 'cash'
                  ? 'cash_sale'
                  : 'mobile_money_sale'
                : 'expense',
            amount: value,
            payment_method: method === 'cash' ? 'cash' : 'mobile_money',
            category: category.trim() || null,
            description: description.trim(),
            occurred_at: new Date(`${date}T12:00:00`).toISOString(),
          })
          notify(
            type === 'sale' ? 'Vente enregistrée' : 'Dépense enregistrée',
            `${formatFCFA(value)} ${type === 'sale' ? 'ajoutés à' : 'retirés de'} votre solde ${(METHOD_LABELS[method] || '').toLowerCase()}.`,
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
      description: description.trim(),
      type,
      method: type === 'credit' ? null : method,
      amount: value,
      status: 'recorded',
      ...(type === 'credit' ? { customer: customer.trim(), dueDate } : {}),
    }

    dispatch({ type: 'add-transaction', payload })

    const labels = {
      sale: ['Vente enregistrée', `${formatFCFA(value)} ajoutés à votre solde.`],
      expense: ['Dépense enregistrée', `${formatFCFA(value)} retirés de votre solde.`],
      credit: ['Crédit client enregistré', `${customer.trim()} · ${formatFCFA(value)} à recouvrer.`],
    }
    notify(...labels[type])
    reset()
    onClose()
  }

  const helper = isLive
    ? type === 'credit'
      ? 'Ce crédit sera suivi jusqu’au paiement. Votre solde ne change pas tout de suite.'
      : `Votre solde ${(METHOD_LABELS[method] || '').toLowerCase()} sera mis à jour de ${formatFCFA(value)}.`
    : type === 'sale'
      ? `Cette vente ajoutera ${formatFCFA(value)} à votre solde ${METHOD_LABELS[method].toLowerCase()}.`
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
      title={type === 'expense' ? 'Une dépense, notée net.' : type === 'credit' ? 'Un crédit, suivi de près.' : 'Une vente, enregistrée.'}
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
              : type === 'expense'
                ? 'Enregistrer la dépense'
                : type === 'credit'
                  ? 'Enregistrer le crédit'
                  : 'Enregistrer la vente'}
            {!submitting && value > 0 ? ` · ${formatFCFA(value)}` : ''}
          </button>
          <p className="modal__hint">
            {isLive
              ? 'L’opération est enregistrée dans votre registre et reste modifiable.'
              : 'L’opération apparaît immédiatement dans votre registre.'}
          </p>
        </>
      }
    >
      <form id="form-transaction" className="form-stack" onSubmit={submit}>
        <Segmented options={TYPE_OPTIONS} value={type} onChange={changeType} ariaLabel="Type d’opération" />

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

        <div className="field">
          <label htmlFor="tx-description">Description</label>
          <input
            id="tx-description"
            className="input"
            value={description}
            onChange={(e) => {
              setDescription(e.target.value)
              setError('')
            }}
            placeholder={type === 'expense' ? 'Ex. : stock au marché' : 'Ex. : vente de riz'}
            maxLength={60}
          />
        </div>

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

        {type === 'credit' ? (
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
