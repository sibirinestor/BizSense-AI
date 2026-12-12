import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { createSpeechPlayer } from './speech.js'
import { readSpeakPreference, writeSpeakPreference } from './voiceSession.js'

function speakStorage() {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    return null
  }
}

/**
 * Lecture vocale des réponses du mode vocal (synthèse du navigateur).
 *
 * Encapsule le choix « voix activée/coupée », la disponibilité réelle des
 * voix de l'appareil et l'annulation propre d'une lecture. Aucun texte n'est
 * envoyé à un service externe : `createSpeechPlayer()` utilise la synthèse
 * locale du navigateur.
 *
 * Le hook ne décide jamais d'envoyer un message : il ne fait que lire un
 * texte déjà affiché. Un échec de synthèse laisse le texte comme vérité.
 */
export function useSpeechPlayback() {
  const player = useMemo(() => createSpeechPlayer(), [])
  const [speakEnabled, setSpeakEnabled] = useState(() =>
    readSpeakPreference(speakStorage()),
  )
  const speakEnabledRef = useRef(speakEnabled)
  const [speaking, setSpeaking] = useState(false)
  const speechRunRef = useRef(0)
  const [voiceCount, setVoiceCount] = useState(() => player.voiceCount())

  useEffect(() => {
    speakEnabledRef.current = speakEnabled
    writeSpeakPreference(speakStorage(), speakEnabled)
  }, [speakEnabled])

  useEffect(() => {
    const off = player.onVoicesChanged(() => setVoiceCount(player.voiceCount()))
    // Chrome charge les voix de façon asynchrone : on revérifie une fois.
    const timer = setTimeout(() => setVoiceCount(player.voiceCount()), 1200)
    return () => {
      off?.()
      clearTimeout(timer)
    }
  }, [player])

  const stopSpeaking = useCallback(() => {
    // Invalide le `onDone` d'une lecture interrompue.
    speechRunRef.current += 1
    player.cancel()
    setSpeaking(false)
  }, [player])

  const speak = useCallback(
    (text, { onDone } = {}) => {
      if (!player.supported || !speakEnabledRef.current) return false
      const runId = speechRunRef.current + 1
      speechRunRef.current = runId
      let started = false
      started = player.speak(text, {
        onStart: () => setSpeaking(true),
        onEnd: () => {
          setSpeaking(false)
          // `onEnd` est aussi appelé quand la synthèse échoue ou est
          // interrompue : on ne relance l'écoute que si cette lecture est
          // toujours la lecture courante.
          if (started && speechRunRef.current === runId) onDone?.()
        },
      })
      return started
    },
    [player],
  )

  const toggleSpeak = useCallback(() => {
    const next = !speakEnabledRef.current
    if (next) player.prime()
    setSpeakEnabled(next)
  }, [player])

  useEffect(() => {
    if (speakEnabled) return
    stopSpeaking()
  }, [speakEnabled, stopSpeaking])

  useEffect(
    () => () => {
      speechRunRef.current += 1
      player.cancel()
    },
    [player],
  )

  return {
    supported: player.supported,
    speakEnabled,
    speaking,
    ttsUnavailable: player.supported && voiceCount === 0,
    speak,
    stopSpeaking,
    toggleSpeak,
    // Premier geste utilisateur : débloque la synthèse sur les navigateurs
    // qui exigent une interaction avant de pouvoir parler.
    prime: player.prime,
  }
}
