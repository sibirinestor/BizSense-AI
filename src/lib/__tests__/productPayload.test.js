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

test('conditionnement : trio envoyé seulement si le formulaire le porte', () => {
  const sansTrio = buildProductPayload(FORM, { isNew: false })
  assert.equal('purchase_unit' in sansTrio, false)

  const avecTrio = buildProductPayload(
    { ...FORM, purchase_unit: ' carton ', sale_unit: 'bouteille', units_per_package: '12' },
    { isNew: false },
  )
  assert.equal(avecTrio.purchase_unit, 'carton')
  assert.equal(avecTrio.sale_unit, 'bouteille')
  assert.equal(avecTrio.units_per_package, 12)

  const vide = buildProductPayload(
    { ...FORM, purchase_unit: '', sale_unit: '', units_per_package: '' },
    { isNew: false },
  )
  assert.equal(vide.purchase_unit, null)
  assert.equal(vide.units_per_package, null)
})

test('stripQuantityForUpdate retire les quantités sans muter l’original', () => {
  const original = { name: 'Riz', quantity: 5, initial_quantity: 2, track_stock: true }
  const stripped = stripQuantityForUpdate(original)
  assert.deepEqual(stripped, { name: 'Riz', track_stock: true })
  assert.equal(original.quantity, 5)
})
