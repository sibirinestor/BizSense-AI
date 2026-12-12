import test from 'node:test'
import assert from 'node:assert/strict'
import {
  STATUS_LABELS,
  adaptCategory,
  adaptClose,
  adaptFinancialAccount,
  adaptProduct,
  adaptReceivable,
  adaptSale,
  adaptTransaction,
  initials,
  resolveLiveIdentity,
  splitDateTime,
} from '../adapters.js'

test('adapte une vente espèces en transaction de type sale', () => {
  const tx = adaptTransaction({
    id: 'tx-1',
    type: 'cash_sale',
    status: 'confirmed',
    amount: 12500,
    payment_method: 'cash',
    occurred_at: '2026-11-23T09:14:00+00:00',
    description: 'Vente de riz',
    category: 'Ventes',
  })

  assert.equal(tx.id, 'tx-1')
  assert.equal(tx.type, 'sale')
  assert.equal(tx.method, 'cash')
  assert.equal(tx.amount, 12500)
  assert.equal(tx.date, '2026-11-23')
  assert.equal(tx.time, '09:14')
  assert.equal(tx.status, 'recorded')
  assert.equal(tx.backendType, 'cash_sale')
})

test('une vente Mobile Money devient sale + momo', () => {
  const tx = adaptTransaction({
    id: 'tx-2',
    type: 'mobile_money_sale',
    status: 'confirmed',
    amount: 4000,
    payment_method: 'mobile_money',
    occurred_at: '2026-11-23T18:00:00',
    description: null,
    category: 'Ventes',
  })
  assert.equal(tx.type, 'sale')
  assert.equal(tx.method, 'momo')
  assert.equal(tx.description, 'Ventes')
})

test('une vente à crédit n’est pas comptée comme une vente encaissée', () => {
  const tx = adaptTransaction({
    id: 'tx-3',
    type: 'credit_sale',
    status: 'confirmed',
    amount: 5000,
    payment_method: 'unknown',
    occurred_at: '2026-11-22T11:30:00',
    description: 'Crédit Kofi',
  })
  assert.equal(tx.type, 'credit')
  assert.equal(tx.method, null)
})

test('les dépenses et remboursements sont mappés sans invention', () => {
  const expense = adaptTransaction({
    id: 'tx-4',
    type: 'stock_purchase',
    status: 'confirmed',
    amount: 8000,
    payment_method: 'cash',
    occurred_at: '2026-11-21T08:00:00',
    description: 'Stock',
  })
  const repayment = adaptTransaction({
    id: 'tx-5',
    type: 'customer_repayment',
    status: 'confirmed',
    amount: 2000,
    payment_method: 'cash',
    occurred_at: '2026-11-21T09:00:00',
    description: 'Remboursement',
  })
  assert.equal(expense.type, 'expense')
  assert.equal(repayment.type, 'repayment')
})

test('les statuts inconnus restent visibles au lieu d’être masqués', () => {
  assert.equal(STATUS_LABELS.pending, 'En attente')
  const tx = adaptTransaction({
    id: 'tx-6',
    type: 'cash_sale',
    status: 'pending_confirmation',
    amount: 1000,
    payment_method: 'cash',
    occurred_at: '2026-11-21T10:00:00',
  })
  assert.equal(tx.status, 'pending')
})

test('adapte une vente en attente avec ses lignes', () => {
  const sale = adaptSale({
    id: 'sale-1234567890',
    sale_number: 'V-2026-0007',
    status: 'pending_confirmation',
    sale_date: '2026-11-23T10:15:00',
    subtotal: 12000,
    discount_total: 0,
    total_amount: 12000,
    amount_paid: 7000,
    amount_due: 5000,
    currency: 'XOF',
    payment_method: 'cash',
    source_channel: 'whatsapp',
    lines: [
      {
        id: 'line-1',
        description: 'Riz 25 kg',
        quantity: '2.000',
        unit: 'sac',
        unit_price: 6000,
        line_total: 12000,
      },
    ],
  })

  assert.equal(sale.number, 'V-2026-0007')
  assert.equal(sale.status, 'pending_confirmation')
  assert.equal(sale.total, 12000)
  assert.equal(sale.amountDue, 5000)
  assert.equal(sale.date, '2026-11-23')
  assert.equal(sale.lines.length, 1)
  assert.equal(sale.lines[0].quantity, 2)
  assert.equal(sale.lines[0].total, 12000)
})

test('adapte produit et catégorie avec leurs champs backend', () => {
  const product = adaptProduct({
    id: 'p-1',
    name: 'Huile 1 L',
    category_id: 'c-1',
    unit: 'litre',
    purchase_price: 900,
    sale_price: 1200,
    track_stock: false,
    quantity: 0,
    is_active: true,
    updated_at: '2026-11-23T08:00:00',
  })
  assert.deepEqual(product, {
    id: 'p-1',
    name: 'Huile 1 L',
    categoryId: 'c-1',
    unit: 'litre',
    purchasePrice: 900,
    salePrice: 1200,
    imageUrl: null,
    trackStock: false,
    quantity: 0,
    purchaseUnit: null,
    saleUnit: null,
    unitsPerPackage: null,
    isActive: true,
    updatedAt: '2026-11-23T08:00:00',
  })

  assert.deepEqual(adaptCategory({ id: 'c-1', name: 'Épicerie', is_active: true }), {
    id: 'c-1',
    name: 'Épicerie',
    isActive: true,
  })
})

test('REG-H6 : un produit suivi garde trackStock et quantity (édition sans perte)', () => {
  const product = adaptProduct({
    id: 'p-suivi',
    name: 'Riz local 25 kg',
    category_id: 'c-1',
    unit: 'sac',
    purchase_price: 32000,
    sale_price: 36000,
    image_url: null,
    track_stock: true,
    quantity: 14,
    purchase_unit: 'carton',
    sale_unit: 'bouteille',
    units_per_package: '12.000',
    is_active: true,
    updated_at: '2026-11-23T08:00:00',
  })
  assert.equal(product.purchaseUnit, 'carton')
  assert.equal(product.saleUnit, 'bouteille')
  assert.equal(product.unitsPerPackage, '12.000')
  assert.equal(product.trackStock, true)
  assert.equal(product.quantity, 14)
  // Le formulaire d'édition dérive track_stock de trackStock : jamais false à tort.
  assert.equal(Boolean(product.trackStock), true)
})

test('adapte une créance réelle avec son reste dû backend', () => {
  const receivable = adaptReceivable({
    id: 'r-1',
    customer_id: 'c-1',
    customer_name: 'Ama Mensah',
    sale_id: 's-1',
    original_amount: 10000,
    outstanding_amount: 4000,
    currency: 'XOF',
    due_date: '2026-11-30T00:00:00',
    status: 'partially_paid',
    is_overdue: false,
    is_open: true,
    is_inconsistent: false,
    created_at: '2026-11-20T09:00:00',
    updated_at: '2026-11-22T10:00:00',
  })

  assert.equal(receivable.saleId, 's-1')
  assert.equal(receivable.balance, 4000)
  assert.equal(receivable.originalAmount, 10000)
  assert.equal(receivable.paidAmount, 6000)
  assert.equal(receivable.dueDate, '2026-11-30')
  assert.equal(receivable.status, 'upcoming')
  assert.equal(receivable.backendStatus, 'partially_paid')
  assert.equal(receivable.isOpen, true)
})

test('une créance en retard ou sans échéance reste lisible', () => {
  const overdue = adaptReceivable({
    id: 'r-2',
    customer_id: 'c-2',
    customer_name: 'Kofi',
    original_amount: 5000,
    outstanding_amount: 5000,
    due_date: '2026-11-10T00:00:00',
    is_overdue: true,
    created_at: '2026-11-01T08:00:00',
  })
  const noDueDate = adaptReceivable({
    id: 'r-3',
    customer_id: 'c-3',
    customer_name: 'Sans échéance',
    original_amount: 2000,
    outstanding_amount: 0,
    due_date: null,
    is_overdue: false,
    created_at: '2026-11-02T08:00:00',
  })

  assert.equal(overdue.status, 'overdue')
  assert.equal(overdue.isOverdue, true)
  assert.equal(noDueDate.dueDate, null)
  assert.equal(noDueDate.status, 'settled')
})

test('les drapeaux backend is_open/is_inconsistent sont consommés sans recalcul', () => {
  const base = {
    id: 'r-9',
    customer_id: 'c-9',
    customer_name: 'Incohérent',
    sale_id: 's-9',
    original_amount: 3000,
    due_date: null,
    created_at: '2026-11-20T09:00:00',
    updated_at: '2026-11-22T10:00:00',
  }
  const inconsistent = adaptReceivable({
    ...base,
    outstanding_amount: 3000,
    status: 'settled',
    is_overdue: false,
    is_open: false,
    is_inconsistent: true,
  })
  assert.equal(inconsistent.backendStatus, 'settled')
  assert.equal(inconsistent.isOpen, false)
  assert.equal(inconsistent.balance, 3000)

  const legacy = adaptReceivable({
    ...base,
    id: 'r-10',
    outstanding_amount: 2500,
    status: 'partial',
    is_overdue: false,
    is_open: true,
    is_inconsistent: false,
  })
  assert.equal(legacy.backendStatus, 'partial')
  assert.equal(legacy.isOpen, true)

  const withoutFlag = adaptReceivable({
    ...base,
    id: 'r-11',
    outstanding_amount: 1000,
    status: 'open',
    is_overdue: false,
  })
  assert.equal(withoutFlag.isOpen, null)
})

test('adapte les comptes financiers et les clôtures sans recalcul', () => {
  const account = adaptFinancialAccount({
    id: 'a-1',
    name: 'Caisse espèces',
    account_type: 'cash',
    provider: null,
    currency: 'XOF',
    opening_balance: 0,
    current_balance: 245000,
    theoretical_balance: 240000,
    difference: 5000,
  })
  assert.deepEqual(account, {
    id: 'a-1',
    name: 'Caisse espèces',
    accountType: 'cash',
    provider: null,
    currency: 'XOF',
    openingBalance: 0,
    currentBalance: 245000,
    theoreticalBalance: 240000,
    difference: 5000,
  })

  const close = adaptClose({
    id: 'cl-1',
    account_id: 'a-1',
    account_name: 'Caisse espèces',
    account_type: 'cash',
    close_date: '2026-11-23',
    theoretical_balance: 240000,
    declared_balance: 245000,
    difference: 5000,
    status: 'closed',
    note: null,
    closed_at: '2026-11-23T18:00:00',
  })
  assert.equal(close.date, '2026-11-23')
  assert.equal(close.declaredBalance, 245000)
  assert.equal(close.difference, 5000)
  assert.equal(close.note, '')
})

test('L6-7 : phone_number backend est mappé vers phone, repli neutre sinon', () => {
  const base = {
    id: 'r-phone',
    customer_id: 'c-phone',
    customer_name: 'Ama',
    original_amount: 5000,
    outstanding_amount: 5000,
    created_at: '2026-11-20T09:00:00Z',
  }
  assert.equal(adaptReceivable({ ...base, phone_number: '+22890000000' }).phone, '+22890000000')
  assert.equal(adaptReceivable({ ...base, customer_phone_number: '91000000' }).phone, '91000000')
  assert.equal(adaptReceivable({ ...base }).phone, '·')
  assert.equal(adaptReceivable({ ...base, phone_number: '' }).phone, '·')
})

test('L6-9 : identité réelle — commerce et rôle lus sur le payload backend', () => {
  const owner = resolveLiveIdentity({
    user: { id: 'u-1', display_name: 'Ama Mensah', email: 'ama@shop.example', role: 'merchant_owner' },
    business: { id: 'b-1', name: 'Boutique Ama', owner_user_id: 'u-1' },
    businessId: 'b-1',
  })
  assert.equal(owner.businessName, 'Boutique Ama')
  assert.equal(owner.userName, 'Ama Mensah')
  assert.equal(owner.greetingName, 'Ama')
  assert.equal(owner.roleLabel, 'Propriétaire')
})

test('L6-9 : un collaborateur n’est jamais étiqueté Propriétaire', () => {
  const collaborator = resolveLiveIdentity({
    user: { id: 'u-2', display_name: 'Kofi', role: 'merchant_owner' },
    business: { id: 'b-1', name: 'Boutique Ama', owner_user_id: 'u-1' },
    memberships: [{ business_id: 'b-1', role: 'collaborator' }],
    businessId: 'b-1',
  })
  assert.equal(collaborator.roleLabel, 'Collaborateur')

  const member = resolveLiveIdentity({
    user: { id: 'u-3', email: 'kofi@shop.example', role: 'merchant_owner' },
    business: { id: 'b-1', name: 'Boutique Ama', owner_user_id: 'u-1' },
    memberships: [{ business_id: 'b-1', role: 'viewer' }],
    businessId: 'b-1',
  })
  assert.equal(member.roleLabel, 'Lecture seule')
})

test('L6-9 : sans payload commerce, replis neutres — jamais le préfixe e-mail', () => {
  const identity = resolveLiveIdentity({
    user: { id: 'u-4', email: 'someone@shop.example', display_name: null, role: 'merchant_owner' },
  })
  assert.equal(identity.businessName, 'Mon commerce')
  assert.equal(identity.userName, 'Mon commerce')
  // REG-M35 : pas de display_name -> pas de prénom de salutation (« Mon. » interdit)
  assert.equal(identity.greetingName, null)
  assert.equal(identity.roleLabel, 'Membre')
})

test('splitDateTime et initials restent tolérants', () => {
  assert.deepEqual(splitDateTime('2026-11-23T07:05:00'), { date: '2026-11-23', time: '07:05' })
  assert.deepEqual(splitDateTime(undefined), { date: '', time: '' })
  assert.equal(initials('Ama Mensah'), 'AM')
  assert.equal(initials(''), 'BI')
})
