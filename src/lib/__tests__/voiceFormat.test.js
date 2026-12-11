import assert from 'node:assert/strict'
import { describe, it } from 'node:test'

import {
  channelLabel,
  firstNameOf,
  formatClock,
  formatStamp,
  linesOf,
  operationsOf,
} from '../voiceFormat.js'

describe('libellés du mode vocal', () => {
  it('traduit les canaux connus et garde un repli lisible', () => {
    assert.equal(channelLabel('web_voice'), 'Mode vocal')
    assert.equal(channelLabel('whatsapp'), 'WhatsApp')
    assert.equal(channelLabel('whatsapp_simulated'), 'WhatsApp · simulation')
    assert.equal(channelLabel('inconnu'), 'inconnu')
    assert.equal(channelLabel(''), 'Conversation')
    assert.equal(channelLabel(null), 'Conversation')
  })

  it('extrait le premier prénom sans modifier les noms vides', () => {
    assert.equal(firstNameOf('Ama Kossi'), 'Ama')
    assert.equal(firstNameOf('  Ama  '), 'Ama')
    assert.equal(firstNameOf(''), null)
    assert.equal(firstNameOf(undefined), null)
  })
})

describe('formats du mode vocal', () => {
  it('formate une durée en minutes et secondes', () => {
    assert.equal(formatClock(0), '0:00')
    assert.equal(formatClock(24_900), '0:25')
    assert.equal(formatClock(125_000), '2:05')
    assert.equal(formatClock(-500), '0:00')
  })

  it('formate un horodatage valide et ignore les dates invalides', () => {
    const formatted = formatStamp('2026-12-11T14:05:00Z')
    assert.match(formatted, /11/)
    assert.match(formatted, /déc/)
    assert.equal(formatStamp('pas-une-date'), '')
    assert.equal(formatStamp(''), '')
    assert.equal(formatStamp(null), '')
  })
})

describe('aperçus en attente', () => {
  it('retourne uniquement les tableaux d’opérations et de lignes', () => {
    const pending = {
      payload: {
        operations: [{ type: 'expense' }],
        lines: [{ product_id: 1, quantity: 2 }],
      },
    }
    assert.deepEqual(operationsOf(pending), [{ type: 'expense' }])
    assert.deepEqual(linesOf(pending), [{ product_id: 1, quantity: 2 }])
    assert.deepEqual(operationsOf({ payload: { operations: null } }), [])
    assert.deepEqual(linesOf({}), [])
    assert.deepEqual(linesOf(null), [])
  })
})
