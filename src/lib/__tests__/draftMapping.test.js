import assert from 'node:assert/strict'
import { describe, it } from 'node:test'

import {
  draftAmount,
  draftCustomer,
  draftDate,
  draftDescription,
  draftPaymentMethod,
  draftQuantity,
  isSaleDraft,
} from '../draftMapping.js'

describe('lecture d’un brouillon de transaction', () => {
  const draft = {
    intent: 'record_transaction',
    target_form: 'transaction_modal',
    operations: [
      {
        amount: 5000,
        description: 'vente de riz',
        category: 'vente',
        payment_method: 'cash',
        occurred_at: '2026-12-05T09:30:00Z',
      },
    ],
  }

  it('reconnaît une opération financière', () => {
    assert.equal(isSaleDraft(draft), false)
    assert.equal(draftAmount(draft), 5000)
    assert.equal(draftDate(draft), '2026-12-05')
    assert.equal(draftDescription(draft), 'vente de riz')
    assert.equal(draftPaymentMethod(draft), 'cash')
    assert.equal(draftQuantity(draft), 1)
  })

  it('ne confond pas un montant absent avec zéro', () => {
    const empty = { operations: [{ amount: null }] }
    assert.equal(draftAmount(empty), 0)
  })
})

describe('lecture d’un brouillon de vente', () => {
  const sale = {
    intent: 'record_sale',
    target_form: 'sale_review',
    sale_date: '2026-12-04T15:00:00Z',
    payment_method: 'mobile_money',
    customer_name: 'Kossi',
    operations: [
      {
        description: 'Riz local',
        quantity: 2,
        unit_price: 2500,
        line_total_hint: null,
      },
    ],
  }

  it('reconnaît une vente', () => {
    assert.equal(isSaleDraft(sale), true)
  })

  it('reconstruit le montant depuis quantité × prix unitaire', () => {
    assert.equal(draftAmount(sale), 5000)
  })

  it('privilégie le total de ligne explicite', () => {
    const withTotal = {
      ...sale,
      operations: [{ quantity: 2, unit_price: 2500, line_total_hint: 4800 }],
    }
    assert.equal(draftAmount(withTotal), 4800)
  })

  it('lit la date de vente hors de l’opération', () => {
    assert.equal(draftDate(sale), '2026-12-04')
  })

  it('lit la description, le client et le moyen de paiement', () => {
    assert.equal(draftDescription(sale), 'Riz local')
    assert.equal(draftCustomer(sale), 'Kossi')
    assert.equal(draftPaymentMethod(sale), 'momo')
    assert.equal(draftQuantity(sale), 2)
  })

  it('accepte la forme `lines` sans opération', () => {
    const linesOnly = {
      intent: 'record_sale',
      sale_date: '2026-12-03',
      lines: [{ description: 'Boissons', quantity: 1, unit_price: 1500 }],
    }
    assert.equal(draftAmount(linesOnly), 1500)
    assert.equal(draftDate(linesOnly), '2026-12-03')
    assert.equal(draftDescription(linesOnly), 'Boissons')
  })

  it('ne produit jamais de date invalide', () => {
    assert.equal(draftDate({ operations: [{ occurred_at: 'pas une date' }] }), '')
    assert.equal(draftDate({}), '')
  })

  it('ignore un moyen de paiement inconnu', () => {
    assert.equal(draftPaymentMethod({ operations: [{ payment_method: 'unknown' }] }), '')
  })
})
