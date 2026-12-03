import assert from 'node:assert/strict'
import { afterEach, beforeEach, describe, it } from 'node:test'

import {
  INTERFACE_MODE_STORAGE_KEY,
  LAST_CLASSIC_PATH_STORAGE_KEY,
  MODE_CLASSIC,
  MODE_VOICE,
  VOICE_PATH,
  defaultEntryPath,
  isVoicePath,
  modeForPath,
  readLastClassicPath,
  readPreferredMode,
  writeLastClassicPath,
  writePreferredMode,
} from '../interfaceMode.js'

function memoryStorage() {
  const data = new Map()
  return {
    data,
    getItem: (key) => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => data.set(key, String(value)),
    removeItem: (key) => data.delete(key),
  }
}

describe('mode d’interface', () => {
  beforeEach(() => {
    globalThis.localStorage = memoryStorage()
  })

  afterEach(() => {
    delete globalThis.localStorage
  })

  it('associe le mode vocal à la seule route /assistant', () => {
    assert.equal(modeForPath(VOICE_PATH), MODE_VOICE)
    assert.equal(isVoicePath(VOICE_PATH), true)
    for (const path of ['/', '/transactions', '/parametres', '/credits']) {
      assert.equal(modeForPath(path), MODE_CLASSIC)
      assert.equal(isVoicePath(path), false)
    }
  })

  it('revient au mode classique par défaut', () => {
    assert.equal(readPreferredMode(), MODE_CLASSIC)
    assert.equal(defaultEntryPath(), '/')
  })

  it('mémorise le mode vocal puis le mode classique', () => {
    writePreferredMode(MODE_VOICE)
    assert.equal(globalThis.localStorage.getItem(INTERFACE_MODE_STORAGE_KEY), MODE_VOICE)
    assert.equal(readPreferredMode(), MODE_VOICE)
    assert.equal(defaultEntryPath(), VOICE_PATH)

    writePreferredMode(MODE_CLASSIC)
    assert.equal(readPreferredMode(), MODE_CLASSIC)
    assert.equal(defaultEntryPath(), '/')
  })

  it('ignore une valeur inconnue enregistrée par un autre onglet', () => {
    globalThis.localStorage.setItem(INTERFACE_MODE_STORAGE_KEY, 'hologramme')
    assert.equal(readPreferredMode(), MODE_CLASSIC)
    writePreferredMode('hologramme')
    assert.equal(readPreferredMode(), MODE_CLASSIC)
  })

  it('mémorise la dernière route classique', () => {
    assert.equal(readLastClassicPath(), '/')
    writeLastClassicPath('/credits')
    assert.equal(readLastClassicPath(), '/credits')
    assert.equal(
      globalThis.localStorage.getItem(LAST_CLASSIC_PATH_STORAGE_KEY),
      '/credits',
    )
  })

  it('ne mémorise jamais la route vocale comme route classique', () => {
    writeLastClassicPath('/rapports')
    writeLastClassicPath(VOICE_PATH)
    assert.equal(readLastClassicPath(), '/rapports')

    globalThis.localStorage.setItem(LAST_CLASSIC_PATH_STORAGE_KEY, VOICE_PATH)
    assert.equal(readLastClassicPath(), '/')
  })

  it('refuse une route externe dans la dernière route classique', () => {
    writeLastClassicPath('https://exemple.test/piege')
    assert.equal(readLastClassicPath(), '/')
  })

  it('reste utilisable quand le stockage lève une erreur', () => {
    globalThis.localStorage = {
      getItem() {
        throw new Error('stockage indisponible')
      },
      setItem() {
        throw new Error('stockage indisponible')
      },
    }
    assert.equal(readPreferredMode(), MODE_CLASSIC)
    assert.equal(readLastClassicPath(), '/')
    assert.doesNotThrow(() => writePreferredMode(MODE_VOICE))
    assert.doesNotThrow(() => writeLastClassicPath('/transactions'))
  })
})
