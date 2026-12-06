/**
 * Enregistrement d'un tour vocal, sur action explicite uniquement.
 *
 * Cycle : `idle → requesting → recording → idle`. Le microphone est ouvert au
 * clic, libéré dès l'arrêt (manuel, fin de parole ou durée maximale), et jamais
 * conservé en arrière-plan : composant démonté ou onglet masqué = capture
 * annulée. L'audio brut ne quitte la mémoire que sous forme de Blob envoyé au
 * backend ; rien n'est stocké.
 *
 * `start({ auto: true })` arme une écoute de suivi après une question de
 * l'assistant : elle se referme après `AUTO_LISTEN_NO_SPEECH_MS` si aucune
 * parole n'est détectée et n'envoie alors aucun audio.
 */

import { useCallback, useEffect, useRef, useState } from 'react'

import {
  AUTO_LISTEN_NO_SPEECH_MS,
  MAX_TURN_MS,
  createVadState,
  newTurnKey,
  pickRecorderMime,
  stepVad,
} from './voiceSession.js'
import { convertBlobToWav } from './wav.js'

export const MIC_ERROR_MESSAGES = {
  denied:
    'L’accès au microphone a été refusé. Autorisez-le dans les réglages du navigateur, puis réessayez.',
  missing: 'Aucun microphone n’a été détecté sur cet appareil.',
  busy: 'Le microphone est déjà utilisé par une autre application.',
  insecure:
    'Le microphone est bloqué : la page doit être servie en HTTPS (ou sur localhost).',
  failed: 'Le microphone n’a pas pu être activé. Vérifiez les autorisations du navigateur.',
}

export function microphoneErrorMessage(error) {
  const name = String(error?.name || '')
  if (name === 'NotAllowedError' || name === 'PermissionDeniedError') return MIC_ERROR_MESSAGES.denied
  if (name === 'NotFoundError' || name === 'DevicesNotFoundError') return MIC_ERROR_MESSAGES.missing
  if (name === 'NotReadableError' || name === 'TrackStartError') return MIC_ERROR_MESSAGES.busy
  if (name === 'SecurityError') return MIC_ERROR_MESSAGES.insecure
  return MIC_ERROR_MESSAGES.failed
}

function release(session) {
  if (!session) return
  session.closed = true
  if (session.timer) clearInterval(session.timer)
  if (session.maxTimer) clearTimeout(session.maxTimer)
  session.timer = null
  session.maxTimer = null
  try {
    session.stream?.getTracks?.().forEach((track) => track.stop())
  } catch {
    /* flux déjà fermé */
  }
  try {
    session.audioContext?.close?.()
  } catch {
    /* contexte déjà fermé */
  }
  session.analyser = null
  session.buffer = null
}

export function useVoiceRecorder({ onAudio } = {}) {
  const [phase, setPhase] = useState('idle')
  const [elapsedMs, setElapsedMs] = useState(0)
  const [error, setError] = useState(null)
  const [level, setLevel] = useState(0)

  const sessionRef = useRef(null)
  const onAudioRef = useRef(onAudio)
  const mountedRef = useRef(true)
  onAudioRef.current = onAudio

  const finish = useCallback(async (session) => {
    if (!session || session.closed) return
    const durationMs = Math.max(0, Date.now() - session.startedAtWall)
    const rawBlob = new Blob(session.chunks, { type: session.mimeType || 'audio/webm' })
    // Une écoute automatique qui n'a capté aucune parole ne produit pas de tour :
    // le microphone se referme sans envoyer un audio silencieux au backend.
    // En revanche, un arrêt volontaire est toujours envoyé, même si la voix est
    // restée sous le seuil de détection.
    const silentAutoListen =
      session.auto &&
      !session.userStopped &&
      Boolean(session.analyser) &&
      !session.vad?.spoke
    const discard = session.discard || silentAutoListen
    const hasAudio = rawBlob.size > 0
    release(session)
    if (sessionRef.current === session) sessionRef.current = null
    if (!mountedRef.current) return
    setPhase('idle')
    setElapsedMs(0)
    setLevel(0)
    if (discard) return
    if (!hasAudio) {
      setError(MIC_ERROR_MESSAGES.failed)
      return
    }
    // Un WAV PCM est décodé de façon fiable par tous les fournisseurs STT,
    // contrairement à un WebM sans métadonnée de durée. Si le navigateur ne
    // sait pas décoder, on envoie le blob d'origine.
    const converted = await convertBlobToWav(rawBlob)
    if (!mountedRef.current) return
    const blob = converted?.blob || rawBlob
    onAudioRef.current?.({
      blob,
      durationMs: converted?.durationMs || durationMs,
      key: session.key,
      mimeType: blob.type || session.mimeType,
    })
  }, [])

  const abort = useCallback(() => {
    const session = sessionRef.current
    if (!session) return
    session.discard = true
    try {
      if (session.recorder && session.recorder.state !== 'inactive') session.recorder.stop()
    } catch {
      /* déjà arrêté */
    }
    release(session)
    sessionRef.current = null
    if (mountedRef.current) {
      setPhase('idle')
      setElapsedMs(0)
      setLevel(0)
    }
  }, [])

  // Onglet masqué pendant un enregistrement : arrêter et jeter le flux
  // plutôt que de laisser le microphone captif en arrière-plan.
  useEffect(() => {
    const onVisibilityChange = () => {
      if (document.hidden) abort()
    }
    document.addEventListener('visibilitychange', onVisibilityChange)
    return () => document.removeEventListener('visibilitychange', onVisibilityChange)
  }, [abort])

  const stop = useCallback(() => {
    const session = sessionRef.current
    if (!session || !session.recorder) return
    // Un arrêt déclenché par l'utilisateur (ou la durée maximale) doit toujours
    // produire un tour : on ne confond pas cela avec une écoute automatique
    // restée silencieuse.
    session.userStopped = true
    try {
      // Force l'émission du dernier morceau audio avant l'arrêt : certains
      // navigateurs ne le livrent qu'à ce moment, ce qui produisait un Blob
      // vide ou tronqué.
      if (typeof session.recorder.requestData === 'function' && session.recorder.state === 'recording') {
        session.recorder.requestData()
      }
    } catch {
      /* requestData non supporté : onstop livrera le reste */
    }
    try {
      if (session.recorder.state !== 'inactive') session.recorder.stop()
    } catch {
      /* ignore */
    }
  }, [])

  const start = useCallback(async (options = {}) => {
    if (sessionRef.current) return false
    const auto = Boolean(options?.auto)
    const scope = typeof window !== 'undefined' ? window : undefined
    if (!scope?.navigator?.mediaDevices?.getUserMedia || typeof scope.MediaRecorder !== 'function') {
      setError('L’enregistrement audio n’est pas disponible dans ce navigateur.')
      return false
    }

    setError(null)
    setElapsedMs(0)
    setLevel(0)
    setPhase('requesting')

    let stream
    try {
      stream = await scope.navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      })
    } catch (micError) {
      if (mountedRef.current) {
        setError(microphoneErrorMessage(micError))
        setPhase('idle')
      }
      return false
    }

    if (!mountedRef.current) {
      stream.getTracks().forEach((track) => track.stop())
      return false
    }

    const mimeType = pickRecorderMime(scope.MediaRecorder.isTypeSupported)
    let recorder
    try {
      recorder = new scope.MediaRecorder(
        stream,
        // 64 kbit/s suffit pour la parole et améliore nettement la transcription
        // par rapport à 32 kbit/s, sans approcher la limite d'envoi.
        mimeType ? { mimeType, audioBitsPerSecond: 64000 } : { audioBitsPerSecond: 64000 },
      )
    } catch {
      try {
        recorder = new scope.MediaRecorder(stream, mimeType ? { mimeType } : undefined)
      } catch {
        stream.getTracks().forEach((track) => track.stop())
        if (mountedRef.current) {
          setError(MIC_ERROR_MESSAGES.failed)
          setPhase('idle')
        }
        return false
      }
    }

    const session = {
      stream,
      recorder,
      chunks: [],
      auto,
      key: newTurnKey(),
      mimeType: recorder.mimeType || mimeType || '',
      startedAtWall: Date.now(),
      discard: false,
      userStopped: false,
      closed: false,
      timer: null,
      maxTimer: null,
      audioContext: null,
      analyser: null,
      buffer: null,
      vad: createVadState(0),
    }
    sessionRef.current = session

    recorder.ondataavailable = (event) => {
      if (event.data && event.data.size > 0) session.chunks.push(event.data)
    }
    recorder.onstop = () => finish(session)
    recorder.onerror = () => {
      session.discard = true
      abort()
    }

    try {
      recorder.start(250)
    } catch {
      release(session)
      sessionRef.current = null
      stream.getTracks().forEach((track) => track.stop())
      if (mountedRef.current) {
        setError(MIC_ERROR_MESSAGES.failed)
        setPhase('idle')
      }
      return false
    }

    const AudioCtor = scope.AudioContext || scope.webkitAudioContext
    const startedAt = typeof performance !== 'undefined' ? performance.now() : Date.now()
    session.vad = createVadState(startedAt)

    if (AudioCtor) {
      try {
        const audioContext = new AudioCtor()
        const source = audioContext.createMediaStreamSource(stream)
        const analyser = audioContext.createAnalyser()
        analyser.fftSize = 1024
        source.connect(analyser)
        session.audioContext = audioContext
        session.analyser = analyser
        session.buffer = new Float32Array(analyser.fftSize)
        if (audioContext.state === 'suspended') audioContext.resume?.().catch(() => {})
      } catch {
        session.audioContext = null
        session.analyser = null
        session.buffer = null
      }
    }

    // Le chronomètre tourne même sans analyseur : sinon l'interface restait
    // bloquée sur « 0:00 » alors que l'enregistrement était bien en cours.
    session.timer = setInterval(() => {
      if (session.closed) return
      const at = typeof performance !== 'undefined' ? performance.now() : Date.now()
      if (mountedRef.current) {
        setElapsedMs(Math.min(MAX_TURN_MS, at - session.vad.startedAt))
      }
      if (!session.analyser) return
      session.analyser.getFloatTimeDomainData(session.buffer)
      let sum = 0
      for (let i = 0; i < session.buffer.length; i += 1) {
        sum += session.buffer[i] * session.buffer[i]
      }
      const level = Math.sqrt(sum / session.buffer.length)
      const result = stepVad(
        session.vad,
        { level, at },
        { noSpeechMs: session.auto ? AUTO_LISTEN_NO_SPEECH_MS : 0 },
      )
      session.vad = result.state
      if (mountedRef.current) setLevel(level)
      if (result.stop) stop()
    }, 100)

    if (!session.analyser) {
      // Sans analyseur, seule la durée maximale protège d'un enregistrement infini.
      session.maxTimer = setTimeout(() => stop(), MAX_TURN_MS)
    }

    if (mountedRef.current) setPhase('recording')
    return true
  }, [abort, finish, stop])

  const clearError = useCallback(() => setError(null), [])

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      const session = sessionRef.current
      if (session) {
        session.discard = true
        try {
          if (session.recorder && session.recorder.state !== 'inactive') session.recorder.stop()
        } catch {
          /* ignore */
        }
        release(session)
        sessionRef.current = null
      }
    }
  }, [])

  return {
    phase,
    elapsedMs,
    error,
    isRecording: phase === 'recording',
    isRequesting: phase === 'requesting',
    level,
    start,
    stop,
    cancel: abort,
    clearError,
  }
}
