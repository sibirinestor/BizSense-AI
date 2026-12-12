import assert from 'node:assert/strict'
import { describe, it } from 'node:test'

import {
  AUTO_LISTEN_NO_SPEECH_MS,
  MAX_TURN_MS,
  MAX_UPLOAD_BYTES,
  VAD_DEFAULTS,
  audioFileExtension,
  buildVoiceFormData,
  createVadState,
  describeVoiceError,
  newTurnKey,
  normalizeAudioMime,
  pickFrenchVoice,
  pickRecorderMime,
  prepareSpeechText,
  readSpeakPreference,
  shouldResumeListening,
  stepVad,
  writeSpeakPreference,
} from '../voiceSession.js'

const BACKEND_KEY_PATTERN = /^[A-Za-z0-9._:-]{8,100}$/

function apiError(status, data, extra = {}) {
  return { status, data, message: extra.message || 'Erreur', ...extra }
}

describe('formats audio', () => {
  it('normalise le type MIME des codecs', () => {
    assert.equal(normalizeAudioMime('audio/webm;codecs=opus'), 'audio/webm')
    assert.equal(normalizeAudioMime('AUDIO/MP4'), 'audio/mp4')
    assert.equal(normalizeAudioMime(''), 'audio/webm')
    assert.equal(normalizeAudioMime(undefined), 'audio/webm')
  })

  it('déduit une extension lisible par le backend', () => {
    assert.equal(audioFileExtension('audio/webm;codecs=opus'), 'webm')
    assert.equal(audioFileExtension('audio/mp4'), 'm4a')
    assert.equal(audioFileExtension('inconnu/xyz'), 'webm')
  })

  it('choisit le premier format supporté', () => {
    assert.equal(
      pickRecorderMime((type) => type.startsWith('audio/webm')),
      'audio/webm;codecs=opus',
    )
    assert.equal(pickRecorderMime((type) => type === 'audio/mp4'), 'audio/mp4')
    assert.equal(pickRecorderMime(() => false), '')
    assert.equal(pickRecorderMime(undefined), '')
    assert.equal(
      pickRecorderMime(() => {
        throw new Error('non supporté')
      }),
      '',
    )
  })
})

describe('clé d’idempotence du tour', () => {
  it('respecte le format accepté par le backend', () => {
    for (let i = 0; i < 50; i += 1) {
      assert.match(newTurnKey(), BACKEND_KEY_PATTERN)
    }
  })

  it('est unique pour chaque nouveau tour', () => {
    const keys = new Set(Array.from({ length: 500 }, () => newTurnKey()))
    assert.equal(keys.size, 500)
  })

  it('dispose d’un repli sans crypto.randomUUID', () => {
    const key = newTurnKey({})
    assert.match(key, BACKEND_KEY_PATTERN)
  })
})

describe('corps multipart', () => {
  it('joint l’audio et la durée mesurée', () => {
    const blob = new Blob(['abc'], { type: 'audio/webm;codecs=opus' })
    const form = buildVoiceFormData({ blob, durationMs: 2412.7 })
    const audio = form.get('audio')
    assert.equal(typeof audio.name, 'string')
    assert.equal(audio.size, 3)
    assert.equal(audio.name, 'tour-vocal.webm')
    assert.equal(form.get('duration_ms'), '2413')
    assert.equal(form.get('business_id'), null)
  })

  it('omet la durée quand elle n’est pas mesurée', () => {
    const blob = new Blob(['abc'], { type: 'audio/mp4' })
    for (const durationMs of [undefined, null, NaN, 0, -5]) {
      const form = buildVoiceFormData({ blob, durationMs })
      assert.equal(form.get('duration_ms'), null, String(durationMs))
      assert.equal(form.get('audio').name, 'tour-vocal.m4a')
    }
  })
})

describe('lecture des erreurs backend', () => {
  it('explique un tour déjà en cours sans rejouer', () => {
    const info = describeVoiceError(apiError(409, { detail: 'turn_in_progress' }))
    assert.equal(info.code, 'turn_in_progress')
    assert.equal(info.retryable, false)
    assert.equal(info.keyReusable, false)
    assert.match(info.message, /déjà/)
  })

  it('interdit tout rejeu aveugle après une issue inconnue', () => {
    const info = describeVoiceError(apiError(409, { detail: 'turn_outcome_unknown' }))
    assert.equal(info.retryable, false)
    assert.equal(info.keyReusable, false)
    assert.match(info.message, /tableau de bord/)
  })

  it('traduit les refus audio', () => {
    const large = describeVoiceError(apiError(413, { detail: 'audio_too_large' }))
    assert.equal(large.code, 'audio_too_large')
    assert.equal(large.keyReusable, true)

    const format = describeVoiceError(apiError(415, { detail: 'audio_unsupported_format' }))
    assert.equal(format.code, 'audio_unsupported_format')

    const long = describeVoiceError(apiError(422, { detail: 'audio_too_long' }))
    assert.equal(long.code, 'audio_too_long')
  })

  it('conserve la réponse métier d’un échec de transcription', () => {
    const info = describeVoiceError(
      apiError(502, {
        detail: 'transcription_failed',
        message: 'La vente à crédit doit indiquer un client.',
        conversation_id: 'conv-1',
        transcript: null,
      }),
    )
    assert.equal(info.code, 'transcription_failed')
    assert.equal(info.message, 'La vente à crédit doit indiquer un client.')
    assert.equal(info.conversationId, 'conv-1')
    assert.equal(info.keyReusable, false)
    assert.equal(info.retryable, true)
  })

  it('signale la transcription indisponible', () => {
    const info = describeVoiceError(apiError(503, { detail: 'transcription_unavailable' }))
    assert.equal(info.code, 'transcription_unavailable')
    assert.equal(info.status, 503)
    // Contrat retenu : renvoi manuel explicite, mais avec une clé fraîche.
    assert.equal(info.retryable, true)
    assert.equal(info.keyReusable, false)
    assert.match(info.message, /indisponible/)
  })

  it('distingue une coupure réseau, réessayable avec la même clé', () => {
    const info = describeVoiceError({ isNetwork: true })
    assert.equal(info.code, 'network')
    assert.equal(info.retryable, true)
    assert.equal(info.keyReusable, true)
  })

  it('gère la session expirée et le refus d’autorisation', () => {
    assert.equal(describeVoiceError(apiError(401, {})).code, 'unauthenticated')
    assert.equal(describeVoiceError(apiError(403, {})).code, 'forbidden')
  })

  it('retombe sur un message générique pour une erreur inconnue', () => {
    const info = describeVoiceError(apiError(500, null, { message: 'Boom' }))
    assert.equal(info.message, 'Boom')
    assert.equal(info.retryable, true)
  })
})

describe('détection de fin de parole', () => {
  const loud = VAD_DEFAULTS.threshold * 4
  const quiet = 0

  it('ne coupe pas un silence avant la première parole', () => {
    let state = createVadState(0)
    let result = stepVad(state, { level: quiet, at: 1500 })
    assert.equal(result.stop, false)
    result = stepVad(result.state, { level: quiet, at: 2400 })
    assert.equal(result.stop, false)
  })

  it('arrête après la parole suivie d’un silence', () => {
    let state = createVadState(0)
    state = stepVad(state, { level: loud, at: 300 }).state
    state = stepVad(state, { level: loud, at: 600 }).state
    assert.equal(state.spoke, true)
    const result = stepVad(state, { level: quiet, at: 600 + VAD_DEFAULTS.silenceMs + 10 })
    assert.equal(result.stop, true)
    assert.equal(result.reason, 'silence')
  })

  it('ignore un bruit trop bref', () => {
    let state = createVadState(0)
    state = stepVad(state, { level: loud, at: 100 }).state
    assert.equal(state.spoke, false)
    const result = stepVad(state, { level: quiet, at: 2000 })
    assert.equal(result.stop, false)
  })

  it('borne la durée du tour', () => {
    const state = createVadState(0)
    const result = stepVad(state, { level: quiet, at: MAX_TURN_MS })
    assert.equal(result.stop, true)
    assert.equal(result.reason, 'max_duration')
  })

  it('ignore un niveau sous le seuil', () => {
    const state = createVadState(0)
    const result = stepVad(state, { level: VAD_DEFAULTS.threshold / 2, at: 5000 })
    assert.equal(result.state.speechMs, 0)
  })

  it('referme une écoute automatique restée silencieuse', () => {
    const state = createVadState(0)
    const result = stepVad(
      state,
      { level: quiet, at: AUTO_LISTEN_NO_SPEECH_MS + 100 },
      { noSpeechMs: AUTO_LISTEN_NO_SPEECH_MS },
    )
    assert.equal(result.stop, true)
    assert.equal(result.reason, 'no_speech')
  })

  it('ne referme pas une écoute manuelle sans limite de silence', () => {
    const state = createVadState(0)
    const result = stepVad(state, { level: quiet, at: AUTO_LISTEN_NO_SPEECH_MS + 100 })
    assert.equal(result.stop, false)
  })

  it('laisse parler après le début de l’écoute automatique', () => {
    let state = createVadState(0)
    state = stepVad(state, { level: loud, at: 300 }).state
    state = stepVad(state, { level: loud, at: 600 }).state
    const result = stepVad(
      state,
      { level: quiet, at: 600 + VAD_DEFAULTS.silenceMs + 10 },
      { noSpeechMs: AUTO_LISTEN_NO_SPEECH_MS },
    )
    assert.equal(result.stop, true)
    assert.equal(result.reason, 'silence')
  })
})

describe('reprise d’écoute après une réponse', () => {
  it('reprend après une demande de précision', () => {
    assert.equal(shouldResumeListening({ state: 'awaiting_clarification' }), true)
    assert.equal(shouldResumeListening({ requires_clarification: true }), true)
    assert.equal(shouldResumeListening({ requiresClarification: true }), true)
    assert.equal(shouldResumeListening({ state: 'awaiting_sale_clarification' }), true)
  })

  it('ne reprend jamais après une confirmation financière', () => {
    assert.equal(shouldResumeListening({ state: 'awaiting_transaction_confirmation' }), false)
    assert.equal(shouldResumeListening({ state: 'awaiting_sale_confirmation' }), false)
    assert.equal(shouldResumeListening({ requires_confirmation: true }), false)
  })

  it('ne reprend pas un tour terminé, dupliqué ou absent', () => {
    assert.equal(shouldResumeListening({ state: 'idle' }), false)
    assert.equal(shouldResumeListening({ state: 'completed' }), false)
    assert.equal(shouldResumeListening({ state: 'awaiting_clarification', duplicate: true }), false)
    assert.equal(shouldResumeListening(null), false)
    assert.equal(shouldResumeListening(undefined), false)
  })
})

describe('synthèse vocale', () => {
  it('préfère une voix française', () => {
    const voices = [
      { lang: 'en-US', name: 'English' },
      { lang: 'fr-CA', name: 'Québec' },
      { lang: 'fr-FR', name: 'Amélie' },
    ]
    assert.equal(pickFrenchVoice(voices).name, 'Amélie')
    assert.equal(pickFrenchVoice([{ lang: 'en-US' }]), null)
    assert.equal(pickFrenchVoice(null), null)
    assert.equal(pickFrenchVoice([{ lang: 'de-DE' }, { lang: 'fr-BE' }]).lang, 'fr-BE')
  })

  it('nettoie le texte lu sans altérer le sens', () => {
    assert.equal(prepareSpeechText('**C’est enregistré** ✅'), 'C’est enregistré')
    assert.equal(prepareSpeechText('   '), '')
    assert.equal(prepareSpeechText(null), '')
    assert.equal(prepareSpeechText('Ligne 1\n\nLigne 2'), 'Ligne 1 Ligne 2')
  })

  it('borne une réponse trop longue', () => {
    const text = `${'Phrase courte. '.repeat(200)}`
    const spoken = prepareSpeechText(text, { maxLength: 120 })
    assert.ok(spoken.length <= 121, spoken.length)
    assert.ok(spoken.endsWith('…'))
  })

  it('lit intégralement un aperçu de confirmation courant', () => {
    const text = 'Confirme la vente de 15 000 FCFA en espèces. '.repeat(20).trim()
    assert.ok(text.length > 700 && text.length < 1200, text.length)
    assert.equal(prepareSpeechText(text), text)
  })

  it('mémorise la préférence de lecture par appareil', () => {
    const storage = new Map()
    const fake = {
      getItem: (key) => (storage.has(key) ? storage.get(key) : null),
      setItem: (key, value) => storage.set(key, value),
    }
    assert.equal(readSpeakPreference(fake), true)
    writeSpeakPreference(fake, false)
    assert.equal(readSpeakPreference(fake), false)
    writeSpeakPreference(fake, true)
    assert.equal(readSpeakPreference(fake), true)
    assert.equal(readSpeakPreference(null), true)
  })

  it('expose une marge sous la limite de corps HTTP', () => {
    assert.ok(MAX_UPLOAD_BYTES < 10_000_000)
  })
})
