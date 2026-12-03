/**
 * Lecture des réponses de BizSense avec la synthèse vocale du navigateur.
 *
 * Aucune voix n'est téléchargée : on utilise `speechSynthesis`. La synthèse ne
 * déclenche jamais d'enregistrement — le microphone n'est ouvert que sur action
 * explicite et la lecture est interrompue avant chaque nouvelle capture.
 * Les dépendances navigateur sont injectées pour rester testable sous Node.
 */

import { pickFrenchVoice, prepareSpeechText } from './voiceSession.js'

export function detectSpeechSupport(scope = typeof window !== 'undefined' ? window : undefined) {
  const synth = scope?.speechSynthesis
  return Boolean(
    synth && typeof synth.speak === 'function' && typeof scope?.SpeechSynthesisUtterance === 'function',
  )
}

export function createSpeechPlayer(scope = typeof window !== 'undefined' ? window : undefined) {
  const synth = scope?.speechSynthesis
  const Utterance = scope?.SpeechSynthesisUtterance
  const supported = detectSpeechSupport(scope)

  function frenchVoice() {
    if (!synth || typeof synth.getVoices !== 'function') return null
    try {
      return pickFrenchVoice(synth.getVoices())
    } catch {
      return null
    }
  }

  return {
    supported,
    /** `false` = appareil sans voix française : le texte reste affiché. */
    hasFrenchVoice() {
      return Boolean(frenchVoice())
    },
    /** Nombre de voix exposées ; 0 tant que le navigateur n'a rien chargé. */
    voiceCount() {
      if (!synth || typeof synth.getVoices !== 'function') return 0
      try {
        return synth.getVoices()?.length || 0
      } catch {
        return 0
      }
    },
    /** Prévient quand la liste des voix arrive (asynchrone sur Chrome). */
    onVoicesChanged(handler) {
      if (!synth || typeof synth.addEventListener !== 'function') return () => {}
      const listener = () => handler()
      synth.addEventListener('voiceschanged', listener)
      return () => synth.removeEventListener('voiceschanged', listener)
    },
    speak(text, handlers = {}) {
      if (!supported) return false
      const body = prepareSpeechText(text)
      if (!body) return false
      try {
        synth.cancel()
      } catch {
        /* certains navigateurs lèvent si rien n'est en cours */
      }
      try {
        const utterance = new Utterance(body)
        utterance.lang = 'fr-FR'
        utterance.rate = 1
        utterance.pitch = 1
        const voice = frenchVoice()
        if (voice) utterance.voice = voice
        utterance.onstart = () => handlers.onStart?.()
        utterance.onend = () => handlers.onEnd?.()
        utterance.onerror = () => handlers.onEnd?.()
        synth.speak(utterance)
        return true
      } catch {
        handlers.onEnd?.()
        return false
      }
    },
    cancel() {
      if (!supported) return
      try {
        synth.cancel()
      } catch {
        /* ignore */
      }
    },
  }
}
