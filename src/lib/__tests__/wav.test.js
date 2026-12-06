import assert from 'node:assert/strict'
import { describe, it } from 'node:test'

import { convertBlobToWav, encodeWav } from '../wav.js'

function fakeAudioBuffer({ sampleRate = 48_000, channels = [new Float32Array(4_800)] } = {}) {
  return {
    sampleRate,
    numberOfChannels: channels.length,
    length: channels[0]?.length || 0,
    duration: (channels[0]?.length || 0) / sampleRate,
    getChannelData: (index) => channels[index],
  }
}

async function readAscii(blob, start, length) {
  const bytes = new Uint8Array(await blob.arrayBuffer())
  return String.fromCharCode(...bytes.slice(start, start + length))
}

describe('encodage WAV', () => {
  it('produit un conteneur RIFF/WAVE mono 16 kHz 16 bits', async () => {
    const blob = encodeWav(fakeAudioBuffer())
    assert.equal(blob.type, 'audio/wav')
    assert.equal(await readAscii(blob, 0, 4), 'RIFF')
    assert.equal(await readAscii(blob, 8, 4), 'WAVE')
    assert.equal(await readAscii(blob, 12, 4), 'fmt ')
    assert.equal(await readAscii(blob, 36, 4), 'data')

    const view = new DataView(await blob.arrayBuffer())
    assert.equal(view.getUint16(20, true), 1) // PCM
    assert.equal(view.getUint16(22, true), 1) // mono
    assert.equal(view.getUint32(24, true), 16_000)
    assert.equal(view.getUint16(34, true), 16)
    assert.equal(view.getUint32(40, true), view.byteLength - 44)
  })

  it('réduit 48 kHz à 16 kHz sans changer la durée', async () => {
    const source = fakeAudioBuffer({ sampleRate: 48_000 })
    const blob = encodeWav(source)
    const view = new DataView(await blob.arrayBuffer())
    const samples = view.getUint32(40, true) / 2
    assert.equal(samples, 1_600)
  })

  it('mélange les canaux en mono', async () => {
    const left = new Float32Array(16).fill(1)
    const right = new Float32Array(16).fill(-1)
    const blob = encodeWav(fakeAudioBuffer({ sampleRate: 16_000, channels: [left, right] }), {
      sampleRate: 16_000,
    })
    const view = new DataView(await blob.arrayBuffer())
    // (1 + -1) / 2 = 0 pour chaque échantillon.
    for (let offset = 44; offset < view.byteLength; offset += 2) {
      assert.equal(view.getInt16(offset, true), 0)
    }
  })

  it('borne les échantillons hors de [-1, 1]', async () => {
    const loud = new Float32Array([2, -2])
    const blob = encodeWav(fakeAudioBuffer({ sampleRate: 16_000, channels: [loud] }), {
      sampleRate: 16_000,
    })
    const view = new DataView(await blob.arrayBuffer())
    assert.equal(view.getInt16(44, true), 0x7fff)
    assert.equal(view.getInt16(46, true), -0x8000)
  })
})

describe('conversion d’un blob audio', () => {
  it('retourne null sans AudioContext', async () => {
    const blob = new Blob([new Uint8Array([1, 2, 3])], { type: 'audio/webm' })
    assert.equal(await convertBlobToWav(blob, {}), null)
  })

  it('retourne null pour un blob vide', async () => {
    const blob = new Blob([], { type: 'audio/webm' })
    assert.equal(await convertBlobToWav(blob, { AudioContext: function () {} }), null)
  })

  it('convertit et expose la durée décodée', async () => {
    const decoded = fakeAudioBuffer()
    function FakeContext() {
      this.decodeAudioData = async () => decoded
      this.close = async () => {}
    }
    const blob = new Blob([new Uint8Array([1, 2, 3])], { type: 'audio/webm' })
    const result = await convertBlobToWav(blob, { AudioContext: FakeContext })
    assert.ok(result)
    assert.equal(result.mimeType, 'audio/wav')
    assert.equal(result.durationMs, 100)
    assert.equal(result.blob.type, 'audio/wav')
  })

  it('retourne null si le décodage échoue', async () => {
    function BrokenContext() {
      this.decodeAudioData = async () => {
        throw new Error('decode')
      }
      this.close = async () => {}
    }
    const blob = new Blob([new Uint8Array([1, 2, 3])], { type: 'audio/webm' })
    assert.equal(await convertBlobToWav(blob, { AudioContext: BrokenContext }), null)
  })
})
