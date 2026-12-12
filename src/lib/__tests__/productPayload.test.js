import test from 'node:test'
import assert from 'node:assert/strict'
import { buildProductPayload, stripQuantityForUpdate } from '../productPayload.js'

const FORM = {
  name: ' Riz local ',
  category_id: '',
  unit: 'sac',
  purchase_price: '18 000',
  sale_price: '20000',
  image_url: '',
  track_stock: true,
  quantity: '3,5',
}

test('création produit : initial_quantity autorisé, jamais quantity', () => {
  const payload = buildProductPayload(FORM, { isNew: true })
  assert.equal(payload.name, 'Riz local')
  assert.equal(payload.purchase_price, 18000)
  assert.equal(payload.sale_price, 20000)
  assert.equal(payload.initial_quantity, 3.5)
  assert.equal('quantity' in payload, false)
  assert.equal(payload.track_stock, true)
})

test('modification produit : ni quantity ni initial_quantity, track_stock conservé', () => {
  const payload = buildProductPayload(FORM, { isNew: false })
  assert.equal('quantity' in payload, false)
  assert.equal('initial_quantity' in payload, false)
  assert.equal(payload.track_stock, true)
  assert.equal(payload.name, 'Riz local')
})

test('stripQuantityForUpdate retire les quantités sans muter l’original', () => {
  const original = { name: 'Riz', quantity: 5, initial_quantity: 2, track_stock: true }
  const stripped = stripQuantityForUpdate(original)
  assert.deepEqual(stripped, { name: 'Riz', track_stock: true })
  assert.equal(original.quantity, 5)
})
