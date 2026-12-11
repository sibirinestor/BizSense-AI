import assert from 'node:assert/strict'
import { describe, it } from 'node:test'

import { createSpeechPlayer, detectSpeechSupport } from '../speech.js'

function fakeScope({ voices = [{ lang: 'fr-FR', name: 'Amélie' }], failSpeak = false } = {}) {
  const voiceListeners = new Set()
  const calls = {
    cancels: 0,
    spoken: [],
    voicesChangedListeners: voiceListeners,
    emitVoicesChanged() {
      for (const listener of [...voiceListeners]) listener()
    },
  }

  class Utterance {
    constructor(text) {
      this.text = text
      this.lang = ''
      this.voice = null
      this.onstart = null
      this.onend = null
      this.onerror = null
    }
  }

  const synth = {
    getVoices: () => voices,
    cancel: () => {
      calls.cancels += 1
    },
    addEventListener(name, listener) {
      if (name === 'voiceschanged') voiceListeners.add(listener)
    },
    removeEventListener(name, listener) {
      if (name === 'voiceschanged') voiceListeners.delete(listener)
    },
    speak(utterance) {
      if (failSpeak) throw new Error('synthèse indisponible')
      calls.spoken.push(utterance)
    },
  }

  return { scope: { speechSynthesis: synth, SpeechSynthesisUtterance: Utterance }, calls }
}

describe('synthèse vocale du navigateur', () => {
  it('détecte un navigateur sans synthèse', () => {
    assert.equal(detectSpeechSupport(undefined), false)
    assert.equal(detectSpeechSupport({}), false)
    assert.equal(detectSpeechSupport({ speechSynthesis: { speak() {} } }), false)
  })

  it('lit une réponse en français avec la voix française', () => {
    const { scope, calls } = fakeScope()
    const player = createSpeechPlayer(scope)
    assert.equal(player.supported, true)
    assert.equal(player.hasFrenchVoice(), true)

    const events = []
    const started = player.speak('**C’est enregistré** ✅', {
      onStart: () => events.push('start'),
      onEnd: () => events.push('end'),
    })

    assert.equal(started, true)
    assert.equal(calls.spoken.length, 1)
    const utterance = calls.spoken[0]
    assert.equal(utterance.text, 'C’est enregistré')
    assert.equal(utterance.lang, 'fr-FR')
    assert.equal(utterance.voice.name, 'Amélie')

    utterance.onstart()
    utterance.onend()
    assert.deepEqual(events, ['start', 'end'])
  })

  it('interrompt la lecture précédente avant de parler', () => {
    const { scope, calls } = fakeScope()
    const player = createSpeechPlayer(scope)
    player.speak('Première réponse.')
    player.speak('Deuxième réponse.')
    assert.equal(calls.cancels, 2)
    assert.equal(calls.spoken.length, 2)
  })

  it('reste utilisable sans voix française (fallback textuel)', () => {
    const { scope, calls } = fakeScope({ voices: [{ lang: 'en-US', name: 'English' }] })
    const player = createSpeechPlayer(scope)
    assert.equal(player.hasFrenchVoice(), false)
    assert.equal(player.speak('Bonjour'), true)
    assert.equal(calls.spoken[0].voice, null)
    assert.equal(calls.spoken[0].lang, 'fr-FR')
  })

  it('signale la fin même si la synthèse échoue', () => {
    const { scope } = fakeScope({ failSpeak: true })
    const player = createSpeechPlayer(scope)
    let ended = false
    const started = player.speak('Bonjour', { onEnd: () => { ended = true } })
    assert.equal(started, false)
    assert.equal(ended, true)
  })

  it('annule un lancement différé en attente des voix', async () => {
    const { scope, calls } = fakeScope({ voices: [] })
    const player = createSpeechPlayer(scope)
    let ended = 0

    assert.equal(player.speak('Bonjour', { onEnd: () => { ended += 1 } }), true)
    assert.equal(calls.spoken.length, 0)
    assert.equal(calls.voicesChangedListeners.size, 1)

    player.cancel()
    assert.equal(ended, 1)
    assert.equal(calls.voicesChangedListeners.size, 0)

    await new Promise((resolve) => setTimeout(resolve, 450))
    assert.equal(calls.spoken.length, 0)
    assert.equal(ended, 1)

    calls.emitVoicesChanged()
    assert.equal(calls.spoken.length, 0)
  })

  it('remplace un lancement différé par une lecture plus récente', async () => {
    const { scope, calls } = fakeScope({ voices: [] })
    const player = createSpeechPlayer(scope)
    let firstEnded = 0

    assert.equal(player.speak('Ancienne réponse', { onEnd: () => { firstEnded += 1 } }), true)
    assert.equal(player.speak('Nouvelle réponse'), true)
    assert.equal(firstEnded, 1)
    assert.equal(calls.spoken.length, 0)
    assert.equal(calls.voicesChangedListeners.size, 1)

    await new Promise((resolve) => setTimeout(resolve, 450))
    assert.deepEqual(
      calls.spoken.map((utterance) => utterance.text),
      ['Nouvelle réponse'],
    )
    assert.equal(firstEnded, 1)
  })

  it('ne parle pas d’un texte vide', () => {
    const { scope, calls } = fakeScope()
    const player = createSpeechPlayer(scope)
    assert.equal(player.speak('   '), false)
    assert.equal(calls.spoken.length, 0)
  })

  it('ne casse rien quand la synthèse n’existe pas', () => {
    const player = createSpeechPlayer(undefined)
    assert.equal(player.supported, false)
    assert.equal(player.speak('Bonjour'), false)
    assert.equal(player.hasFrenchVoice(), false)
    assert.doesNotThrow(() => player.cancel())
  })
})
