import test from 'node:test'
import assert from 'node:assert/strict'
import { normalizeDraftText, resolveDraftKey, rotateDraft } from '../textDraft.js'

function keyFactory() {
  let n = 0
  return () => `key-${(n += 1)}`
}

test('L6-5 : même brouillon réenvoyé = même clé d’idempotence', () => {
  const makeKey = keyFactory()
  const first = resolveDraftKey(null, 'Vente de 12 500 FCFA de riz', makeKey)
  const retry = resolveDraftKey(first, 'Vente de 12 500 FCFA de riz', makeKey)
  assert.equal(retry.key, first.key)
  assert.equal(retry, first)
})

test('L6-5 : espaces de bord ne créent pas un nouveau brouillon', () => {
  const makeKey = keyFactory()
  const first = resolveDraftKey(null, '  Vente de riz  ', makeKey)
  assert.equal(normalizeDraftText('  Vente de riz  '), 'Vente de riz')
  const retry = resolveDraftKey(first, 'Vente de riz', makeKey)
  assert.equal(retry.key, first.key)
})

test('L6-5 : un texte différent est un nouveau brouillon (nouvelle clé)', () => {
  const makeKey = keyFactory()
  const first = resolveDraftKey(null, 'Vente de riz', makeKey)
  const other = resolveDraftKey(first, 'Dépense de transport', makeKey)
  assert.notEqual(other.key, first.key)
  assert.equal(other.text, 'Dépense de transport')
})

test('L6-5 : après succès, la rotation donne une clé neuve au même texte', () => {
  const makeKey = keyFactory()
  const first = resolveDraftKey(null, 'Vente de riz', makeKey)
  const afterSuccess = resolveDraftKey(rotateDraft(), 'Vente de riz', makeKey)
  assert.equal(rotateDraft(), null)
  assert.notEqual(afterSuccess.key, first.key)
})
