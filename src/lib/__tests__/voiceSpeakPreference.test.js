import test from 'node:test'
import assert from 'node:assert/strict'

import {
  SPEAK_PREFERENCE_KEY,
  readSpeakPreference,
  writeSpeakPreference,
} from '../voiceSession.js'

function memoryStorage(initial = {}) {
  const values = new Map(Object.entries(initial))
  return {
    getItem(key) { return values.has(key) ? values.get(key) : null },
    setItem(key, value) { values.set(key, String(value)) },
    value(key) { return values.get(key) ?? null },
  }
}

test('speak preference persists explicit disabled and enabled states', () => {
  const storage = memoryStorage()

  writeSpeakPreference(storage, false)
  assert.equal(storage.value(SPEAK_PREFERENCE_KEY), '0')
  assert.equal(readSpeakPreference(storage), false)

  writeSpeakPreference(storage, true)
  assert.equal(storage.value(SPEAK_PREFERENCE_KEY), '1')
  assert.equal(readSpeakPreference(storage), true)
})

test('speak preference reads persisted 0 and defaults to enabled only when unset', () => {
  assert.equal(readSpeakPreference(memoryStorage({ [SPEAK_PREFERENCE_KEY]: '0' })), false)
  assert.equal(readSpeakPreference(memoryStorage({ [SPEAK_PREFERENCE_KEY]: '1' })), true)
  assert.equal(readSpeakPreference(memoryStorage()), true)
})
