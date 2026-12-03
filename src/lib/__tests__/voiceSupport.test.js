import assert from 'node:assert/strict'
import { describe, it } from 'node:test'

import {
  VOICE_UNSUPPORTED_REASONS,
  detectVoiceSupport,
  voiceUnsupportedLabel,
} from '../voiceSupport.js'

function scope(overrides = {}) {
  return {
    isSecureContext: true,
    navigator: { mediaDevices: { getUserMedia: () => Promise.resolve() } },
    MediaRecorder: function MediaRecorder() {},
    ...overrides,
  }
}

describe('détection des capacités audio', () => {
  it('reconnaît un navigateur complet en HTTPS', () => {
    assert.deepEqual(detectVoiceSupport(scope()), { supported: true, reason: null })
  })

  it('signale un contexte non sécurisé', () => {
    assert.deepEqual(detectVoiceSupport(scope({ isSecureContext: false })), {
      supported: false,
      reason: VOICE_UNSUPPORTED_REASONS.INSECURE_CONTEXT,
    })
  })

  it('signale l’absence de getUserMedia', () => {
    assert.equal(
      detectVoiceSupport(scope({ navigator: { mediaDevices: {} } })).reason,
      VOICE_UNSUPPORTED_REASONS.NO_MEDIA_DEVICES,
    )
    assert.equal(
      detectVoiceSupport(scope({ navigator: {} })).reason,
      VOICE_UNSUPPORTED_REASONS.NO_MEDIA_DEVICES,
    )
  })

  it('signale l’absence de MediaRecorder', () => {
    assert.equal(
      detectVoiceSupport(scope({ MediaRecorder: undefined })).reason,
      VOICE_UNSUPPORTED_REASONS.NO_RECORDER,
    )
  })

  it('signale l’absence de navigateur', () => {
    assert.equal(detectVoiceSupport(undefined).reason, VOICE_UNSUPPORTED_REASONS.NO_BROWSER)
  })

  it('fournit un message lisible pour chaque motif', () => {
    for (const reason of Object.values(VOICE_UNSUPPORTED_REASONS)) {
      const label = voiceUnsupportedLabel(reason)
      assert.equal(typeof label, 'string')
      assert.ok(label.length > 10, `message trop court pour ${reason}`)
    }
    assert.ok(voiceUnsupportedLabel('inconnu').length > 10)
  })
})
