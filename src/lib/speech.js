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
  let pendingLaunch = null

  function clearPendingLaunch() {
    if (!pendingLaunch) return
    const pending = pendingLaunch
    pendingLaunch = null
    pending.cancelled = true
    if (pending.timer) clearTimeout(pending.timer)
    try {
      synth.removeEventListener?.('voiceschanged', pending.launch)
    } catch {
      /* ignore */
    }
    try {
      pending.finishOnce()
    } catch {
      /* un handler de fin ne doit pas empêcher l'annulation de la synthèse */
    }
  }

  function frenchVoice() {
    if (!synth || typeof synth.getVoices !== 'function') return null
    try {
      return pickFrenchVoice(synth.getVoices())
    } catch {
      return null
    }
  }

  function voiceCount() {
    if (!synth || typeof synth.getVoices !== 'function') return 0
    try {
      return synth.getVoices()?.length || 0
    } catch {
      return 0
    }
  }

  return {
    supported,
    /** `false` = appareil sans voix française : le texte reste affiché. */
    hasFrenchVoice() {
      return Boolean(frenchVoice())
    },
    /** Nombre de voix exposées ; 0 tant que le navigateur n'a rien chargé. */
    voiceCount,
    /** Prévient quand la liste des voix arrive (asynchrone sur Chrome). */
    onVoicesChanged(handler) {
      if (!synth || typeof synth.addEventListener !== 'function') return () => {}
      const listener = () => handler()
      synth.addEventListener('voiceschanged', listener)
      return () => synth.removeEventListener('voiceschanged', listener)
    },
    /**
     * Débloque la synthèse sur le premier geste utilisateur. Certains
     * navigateurs mobiles refusent `speak` tant qu'aucune interaction n'a eu
     * lieu ; une utterance silencieuse sert de clé.
     */
    prime() {
      if (!supported) return false
      try {
        const utterance = new Utterance(' ')
        utterance.volume = 0
        synth.resume?.()
        synth.speak(utterance)
        return true
      } catch {
        return false
      }
    },
    speak(text, handlers = {}) {
      if (!supported) return false
      const body = prepareSpeechText(text)
      if (!body) return false
      clearPendingLaunch()
      try {
        synth.cancel()
      } catch {
        /* certains navigateurs lèvent si rien n'est en cours */
      }
      try {
        synth.resume?.()
      } catch {
        /* ignore */
      }

      let started = false
      let settled = false
      const finishOnce = () => {
        if (settled) return
        settled = true
        handlers.onEnd?.()
      }

      const speakNow = () => {
        try {
          const utterance = new Utterance(body)
          utterance.lang = 'fr-FR'
          utterance.rate = 1
          utterance.pitch = 1
          const voice = frenchVoice()
          if (voice) utterance.voice = voice
          utterance.onstart = () => {
            started = true
            handlers.onStart?.()
          }
          utterance.onend = () => finishOnce()
          utterance.onerror = () => finishOnce()
          synth.speak(utterance)
          // Sans voix installée, certains navigateurs n'appellent jamais
          // onstart/onend : on rend la main pour ne pas bloquer l'écoute.
          setTimeout(() => {
            if (!started) finishOnce()
          }, 1500)
          return true
        } catch {
          finishOnce()
          return false
        }
      }

      // Sur Chrome, `getVoices()` est vide jusqu'à l'événement `voiceschanged`.
      // On laisse une courte fenêtre au navigateur avant de parler.
      if (voiceCount() > 0 || typeof synth.addEventListener !== 'function') {
        return speakNow()
      }
      const scheduled = {
        cancelled: false,
        launched: false,
        timer: null,
        finishOnce,
        launch: null,
      }
      const launch = () => {
        if (pendingLaunch !== scheduled || scheduled.cancelled || scheduled.launched) return
        scheduled.launched = true
        pendingLaunch = null
        if (scheduled.timer) clearTimeout(scheduled.timer)
        try {
          synth.removeEventListener?.('voiceschanged', launch)
        } catch {
          /* ignore */
        }
        speakNow()
      }
      scheduled.launch = launch
      pendingLaunch = scheduled
      try {
        synth.addEventListener('voiceschanged', launch)
      } catch {
        /* ignore */
      }
      scheduled.timer = setTimeout(launch, 400)
      return true
    },
    cancel() {
      if (!supported) return
      clearPendingLaunch()
      try {
        synth.cancel()
      } catch {
        /* ignore */
      }
    },
  }
}
