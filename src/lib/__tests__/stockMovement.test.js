import test from 'node:test'
import assert from 'node:assert/strict'
import {
  buildStockMovementPayload,
  parseStockQuantity,
  stockMovementErrorMessage,
  validateStockMovementInput,
} from '../stockMovement.js'

test('delta perte/casse : movement_type out déduit du kind, motif nettoyé', () => {
  assert.deepEqual(
    buildStockMovementPayload({ kind: 'perte', quantity: '2', reason: '  Volé en rayon  ' }),
    { movement_type: 'out', quantity: 2, reason: 'Volé en rayon' },
  )
  assert.deepEqual(
    buildStockMovementPayload({ kind: 'casse', quantity: 1, reason: 'Sachets percés' }),
    { movement_type: 'out', quantity: 1, reason: 'Sachets percés' },
  )
})

test('delta réception : movement_type in déduit du kind, décimale virgule acceptée', () => {
  assert.deepEqual(
    buildStockMovementPayload({ kind: 'reception', quantity: '3,5', reason: 'Livraison fournisseur' }),
    { movement_type: 'in', quantity: 3.5, reason: 'Livraison fournisseur' },
  )
})

test('delta explicite sans kind : movementType fourni', () => {
  assert.deepEqual(
    buildStockMovementPayload({ movementType: 'out', quantity: 4, reason: 'Casse' }),
    { movement_type: 'out', quantity: 4, reason: 'Casse' },
  )
})

test('comptage : set_quantity_to seul (0 autorisé), jamais quantity/movement_type', () => {
  const payload = buildStockMovementPayload({
    kind: 'inventaire',
    setQuantityTo: '0',
    reason: 'Comptage du samedi',
  })
  assert.deepEqual(payload, { set_quantity_to: 0, reason: 'Comptage du samedi' })
  assert.deepEqual(
    buildStockMovementPayload({ set_quantity_to: 12, reason: 'Comptage' }),
    { set_quantity_to: 12, reason: 'Comptage' },
  )
})

test('parseStockQuantity : espaces, virgule, illisible', () => {
  assert.equal(parseStockQuantity('1 000'), 1000)
  assert.equal(parseStockQuantity(' 2,5 '), 2.5)
  assert.equal(Number.isNaN(parseStockQuantity('abc')), true)
  assert.equal(Number.isNaN(parseStockQuantity('')), true)
  assert.equal(Number.isNaN(parseStockQuantity(true)), true)
})

test('quantité delta invalide : 0, négative, vide, non numérique', () => {
  for (const quantity of [0, '0', -1, '-2', '', 'abc']) {
    assert.throws(
      () => buildStockMovementPayload({ kind: 'perte', quantity, reason: 'Perte' }),
      /quantité/i,
      `quantity=${JSON.stringify(quantity)}`,
    )
  }
})

test('comptage invalide : négatif ou absent', () => {
  assert.throws(
    () => buildStockMovementPayload({ kind: 'inventaire', setQuantityTo: -1, reason: 'Comptage' }),
    /négative/i,
  )
  assert.throws(
    () => buildStockMovementPayload({ kind: 'inventaire', reason: 'Comptage' }),
    /constatée/i,
  )
})

test('motif requis : vide, espaces ou trop long', () => {
  for (const reason of ['', '   ', undefined]) {
    assert.throws(
      () => buildStockMovementPayload({ kind: 'perte', quantity: 1, reason }),
      /motif/i,
    )
  }
  assert.throws(
    () => buildStockMovementPayload({ kind: 'perte', quantity: 1, reason: 'x'.repeat(256) }),
    /255/,
  )
})

test('modes mélangés refusés : delta + comptage, explicite contradictoire', () => {
  assert.throws(
    () =>
      buildStockMovementPayload({
        movementType: 'in',
        quantity: 1,
        setQuantityTo: 12,
        reason: 'Ambigu',
      }),
    /pas les deux/i,
  )
  assert.throws(
    () =>
      buildStockMovementPayload({
        mode: 'count',
        movementType: 'out',
        setQuantityTo: 12,
        reason: 'Ambigu',
      }),
    /pas les deux/i,
  )
  assert.throws(
    () =>
      buildStockMovementPayload({
        kind: 'inventaire',
        quantity: 3,
        reason: 'Mélangé',
      }),
    /pas les deux/i,
  )
  assert.throws(
    () =>
      buildStockMovementPayload({
        kind: 'perte',
        setQuantityTo: 3,
        reason: 'Mélangé',
      }),
    /pas les deux/i,
  )
})

test('type absent ou inconnu refusé en delta', () => {
  assert.throws(
    () => buildStockMovementPayload({ quantity: 1, reason: 'Sans type' }),
    /type/i,
  )
  assert.throws(
    () => buildStockMovementPayload({ kind: 'autre', quantity: 1, reason: 'Inconnu' }),
    /type/i,
  )
  assert.throws(
    () => buildStockMovementPayload({ movementType: 'sideways', quantity: 1, reason: 'Inconnu' }),
    /type/i,
  )
})

test('validateStockMovementInput : null si valide, message FR sinon', () => {
  assert.equal(
    validateStockMovementInput({ kind: 'reception', quantity: 5, reason: 'Réception' }),
    null,
  )
  assert.equal(
    validateStockMovementInput({ kind: 'perte', quantity: 0, reason: 'Perte' }),
    'La quantité doit être supérieure à zéro.',
  )
  assert.match(
    validateStockMovementInput({ kind: 'perte', quantity: 1, reason: ' ' }),
    /motif/i,
  )
})

test('stockMovementErrorMessage : 403/404 traduits, 409/422 détail backend conservé', () => {
  assert.match(
    stockMovementErrorMessage({ status: 403, message: 'Permission denied' }),
    /pas le droit/i,
  )
  assert.match(
    stockMovementErrorMessage({ status: 404, message: 'Product not found' }),
    /introuvable/i,
  )
  assert.equal(
    stockMovementErrorMessage({ status: 409, message: 'Produit inactif : mouvement de stock refusé.' }),
    'Produit inactif : mouvement de stock refusé.',
  )
  assert.equal(
    stockMovementErrorMessage({ status: 422, message: 'Stock insuffisant pour Riz : 2 sac disponible(s).' }),
    'Stock insuffisant pour Riz : 2 sac disponible(s).',
  )
  assert.match(
    stockMovementErrorMessage({ status: 422, message: 'Certaines informations sont invalides.' }),
    /invalides/i,
  )
  assert.match(
    stockMovementErrorMessage({ status: 0, message: 'Impossible de joindre BizSense.' }),
    /joindre/i,
  )
  assert.match(stockMovementErrorMessage(new Error('')), /Impossible/i)
})
