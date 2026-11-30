import test from 'node:test'
import assert from 'node:assert/strict'
import { applyDemoClose } from '../demoClose.js'

test('une clôture démo conserve les soldes théoriques et l écart', () => {
  const theoretical = { cash: 100000, tmoney: 40000, flooz: 10000 }
  const state = {
    balances: { ...theoretical },
    user: { name: 'Ama Mensah' },
    lastClose: null,
  }
  const declared = { cash: 95000, tmoney: 35000, flooz: 10000 }

  const next = applyDemoClose(
    state,
    {
      balances: declared,
      date: '2026-11-15',
      time: '18:30',
      difference: -10000,
      note: 'Espèces manquantes',
    },
    '18:31',
  )

  assert.deepEqual(next.balances, theoretical)
  assert.equal(next.lastClose.difference, -10000)
  assert.equal(next.lastClose.balanced, false)
  assert.deepEqual(next.lastClose.declared, declared)
  assert.equal(next.lastClose.cash, 95000)
  assert.equal(next.lastClose.mobile, 45000)
  assert.equal(state.balances.cash, 100000)
})

test('un écart nul reste marqué comme tel sans écraser les soldes', () => {
  const state = {
    balances: { cash: 1000, tmoney: 0, flooz: 0 },
    user: { name: 'Ama' },
  }
  const next = applyDemoClose(
    state,
    {
      balances: { cash: 1000, tmoney: 0, flooz: 0 },
      date: '2026-11-15',
      time: '12:00',
      difference: 0,
      note: '',
    },
  )
  assert.equal(next.lastClose.balanced, true)
  assert.equal(next.balances.cash, 1000)
})
