/**
 * Conversion d'un enregistrement navigateur en WAV PCM mono 16 kHz.
 *
 * Les blobs `MediaRecorder` (WebM/Opus, MP4/AAC) sont mal décodés par certains
 * services de transcription : métadonnées de durée absentes, conteneur peu
 * supporté, silence interprété comme « … ». Un WAV PCM est universel, sa durée
 * est connue et il est accepté par tous les fournisseurs STT.
 *
 * La conversion est optionnelle : en cas d'échec, l'appelant conserve le blob
 * d'origine.
 */

const TARGET_SAMPLE_RATE = 16_000

function writeAscii(view, offset, text) {
  for (let i = 0; i < text.length; i += 1) view.setUint8(offset + i, text.charCodeAt(i))
}

/**
 * Encode un `AudioBuffer` en WAV PCM 16 bits mono.
 * @param {AudioBuffer} audioBuffer
 * @param {{ sampleRate?: number }} [options]
 * @returns {Blob}
 */
export function encodeWav(audioBuffer, { sampleRate = TARGET_SAMPLE_RATE } = {}) {
  const channels = Math.max(1, audioBuffer.numberOfChannels || 1)
  const inputRate = audioBuffer.sampleRate || sampleRate
  const inputLength = audioBuffer.length || 0
  const rate = Math.max(8_000, Math.min(48_000, Math.round(sampleRate)))
  const ratio = inputRate / rate
  const outputLength = Math.max(1, Math.floor(inputLength / ratio))

  const channelData = []
  for (let c = 0; c < channels; c += 1) channelData.push(audioBuffer.getChannelData(c))

  const pcm = new DataView(new ArrayBuffer(44 + outputLength * 2))
  writeAscii(pcm, 0, 'RIFF')
  pcm.setUint32(4, 36 + outputLength * 2, true)
  writeAscii(pcm, 8, 'WAVE')
  writeAscii(pcm, 12, 'fmt ')
  pcm.setUint32(16, 16, true)
  pcm.setUint16(20, 1, true) // PCM
  pcm.setUint16(22, 1, true) // mono
  pcm.setUint32(24, rate, true)
  pcm.setUint32(28, rate * 2, true) // octets par seconde
  pcm.setUint16(32, 2, true) // alignement d'un bloc
  pcm.setUint16(34, 16, true) // bits par échantillon
  writeAscii(pcm, 36, 'data')
  pcm.setUint32(40, outputLength * 2, true)

  let offset = 44
  for (let i = 0; i < outputLength; i += 1) {
    const position = i * ratio
    const index = Math.floor(position)
    const fraction = position - index
    let sample = 0
    for (let c = 0; c < channels; c += 1) {
      const data = channelData[c]
      const current = data[index] ?? 0
      const next = data[index + 1] ?? current
      sample += current + (next - current) * fraction
    }
    sample /= channels
    const clamped = Math.max(-1, Math.min(1, sample))
    pcm.setInt16(offset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true)
    offset += 2
  }

  return new Blob([pcm.buffer], { type: 'audio/wav' })
}

/**
 * Décode un blob audio puis le ré-encode en WAV.
 * @returns {Promise<{ blob: Blob, durationMs: number, mimeType: string } | null>}
 */
export async function convertBlobToWav(
  blob,
  scope = typeof window !== 'undefined' ? window : undefined,
) {
  if (!blob || !blob.size || typeof blob.arrayBuffer !== 'function') return null
  const AudioCtor = scope?.AudioContext || scope?.webkitAudioContext
  if (typeof AudioCtor !== 'function') return null

  let context
  try {
    context = new AudioCtor()
  } catch {
    return null
  }

  try {
    const source = await blob.arrayBuffer()
    // `decodeAudioData` peut détacher le buffer : on lui donne une copie.
    const audioBuffer = await context.decodeAudioData(source.slice(0))
    if (!audioBuffer || !audioBuffer.length) return null
    return {
      blob: encodeWav(audioBuffer),
      durationMs: Math.round((audioBuffer.duration || 0) * 1000),
      mimeType: 'audio/wav',
    }
  } catch {
    return null
  } finally {
    try {
      await context.close?.()
    } catch {
      /* contexte déjà fermé */
    }
  }
}
