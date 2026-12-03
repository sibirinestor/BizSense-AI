import assert from 'node:assert/strict'
import { describe, it } from 'node:test'

import { MIC_ERROR_MESSAGES, microphoneErrorMessage } from '../useVoiceRecorder.js'

describe('permissions du microphone', () => {
  it('explique un refus de permission', () => {
    for (const name of ['NotAllowedError', 'PermissionDeniedError']) {
      assert.equal(microphoneErrorMessage({ name }), MIC_ERROR_MESSAGES.denied)
    }
  })

  it('explique un appareil absent', () => {
    for (const name of ['NotFoundError', 'DevicesNotFoundError']) {
      assert.equal(microphoneErrorMessage({ name }), MIC_ERROR_MESSAGES.missing)
    }
  })

  it('explique un microphone occupé', () => {
    for (const name of ['NotReadableError', 'TrackStartError']) {
      assert.equal(microphoneErrorMessage({ name }), MIC_ERROR_MESSAGES.busy)
    }
  })

  it('explique un contexte non sécurisé', () => {
    assert.equal(microphoneErrorMessage({ name: 'SecurityError' }), MIC_ERROR_MESSAGES.insecure)
  })

  it('retombe sur un message générique', () => {
    assert.equal(microphoneErrorMessage(undefined), MIC_ERROR_MESSAGES.failed)
    assert.equal(microphoneErrorMessage({ name: 'Autre' }), MIC_ERROR_MESSAGES.failed)
    assert.ok(MIC_ERROR_MESSAGES.denied.length > 20)
  })
})
