import { useState } from 'react'
import { Segmented } from '../ui.jsx'
import { useStore } from '../../lib/store.jsx'
import { METHOD_LABELS, formatFCFA, formatNumber } from '../../lib/format.js'

const DEMO_DAY = '2026-11-15'

const TYPE_OPTIONS = [
  { value: 'sale', label: 'Vente' },
  { value: 'expense', label: 'Dépense' },
  { value: 'credit', label: 'Crédit' },
]

const METHOD_OPTIONS = [
  { value: 'cash', label: 'Espèces' },
  { value: 'tmoney', label: 'T-Money / Mixx by Yas' },
  { value: 'flooz', label: 'Flooz (Moov Money)' },
]

const SALE_CATEGORIES = ['Épicerie', 'Boissons', 'Maison', 'Produits frais', 'Autre']
const EXPENSE_CATEGORIES = ['Stock', 'Transport', 'Charges', 'Fournitures', 'Autre']

function clock() {
  const d = new Date()
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

export function TransactionForm({ initialType = 'sale', onDone }) {
  const { dispatch, notify } = useStore()
  const [type, setType] = useState(initialType)
  const [amount, setAmount] = useState('')
  const [description, setDescription] = useState('')
  const [category, setCategory] = useState(initialType === 'expense' ? 'Stock' : 'Épicerie')
  const [method, setMethod] = useState('cash')
  const [date, setDate] = useState(DEMO_DAY)
  const [customer, setCustomer] = useState('')
  const [dueDate, setDueDate] = useState('2026-11-20')
  const [error, setError] = useState('')

  const value = Number(amount) || 0
  const categories = type === 'expense' ? EXPENSE_CATEGORIES : SALE_CATEGORIES

  function changeType(next) {
    setType(next)
    setCategory(next === 'expense' ? 'Stock' : 'Épicerie')
    setError('')
  }

  function submit(e) {
    e.preventDefault()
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

    dispatch({
      type: 'add-transaction',
      payload: {
        id: `tx-${Date.now()}`,
        date,
        time: clock(),
        description: description.trim(),
        type,
        method: type === 'credit' ? null : method,
        amount: value,
        status: 'recorded',
        ...(type === 'credit' ? { customer: customer.trim(), dueDate } : {}),
      },
    })

    const labels = {
      sale: ['Vente enregistrée', `${formatFCFA(value)} ajoutés à votre solde.`],
      expense: ['Dépense enregistrée', `${formatFCFA(value)} retirés de votre solde.`],
      credit: ['Crédit client enregistré', `${customer.trim()} · ${formatFCFA(value)} à recouvrer.`],
    }
    notify(...labels[type])
    onDone()
  }

  const helper =
    type === 'sale'
      ? `Cette vente ajoutera ${formatFCFA(value)} à votre solde ${METHOD_LABELS[method].toLowerCase()}.`
      : type === 'expense'
        ? `Cette dépense retirera ${formatFCFA(value)} de votre solde ${METHOD_LABELS[method].toLowerCase()}.`
        : 'Ce crédit n’affecte pas votre solde tant qu’il n’est pas remboursé.'

  const submitLabel =
    type === 'expense' ? 'Enregistrer la dépense' : type === 'credit' ? 'Enregistrer le crédit' : 'Enregistrer la vente'

  return (
    <form className="entry-form" onSubmit={submit}>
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

      <div className="form-card">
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
            <Segmented options={METHOD_OPTIONS} value={method} onChange={setMethod} ariaLabel="Moyen de paiement" />
          </div>
        )}

        <div className="field">
          <label htmlFor="tx-date">Date et heure</label>
          <input
            id="tx-date"
            className="input"
            type="date"
            value={date}
            onChange={(e) => setDate(e.target.value)}
          />
        </div>
      </div>

      {error && (
        <p role="alert" style={{ fontSize: 12, color: 'var(--danger-ink)', fontWeight: 600 }}>
          {error}
        </p>
      )}

      <p className="field-hint" style={{ textAlign: 'center' }}>
        {helper}
      </p>

      <button type="submit" className="btn btn--primary btn--lg btn--block">
        {submitLabel}
        {value > 0 ? ` · ${formatFCFA(value)}` : ''}
      </button>

      <p className="modal__hint">L’opération apparaît immédiatement dans votre registre.</p>
    </form>
  )
}
