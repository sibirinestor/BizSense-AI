/**
 * Logique pure du tour vocal : formats audio, clé d'idempotence, détection de
 * fin de parole, lecture des erreurs backend et préparation de la synthèse.
 *
 * Ce module n'accède à aucun objet du navigateur : il est testable avec
 * `node --test` et reste la seule source de vérité pour ces règles.
 */

/** Arrêt automatique de l'enregistrement (le backend accepte 300 s). */
export const MAX_TURN_MS = 25_000

/**
 * Fenêtre d'écoute automatique après une question de l'assistant. Si aucune
 * parole n'est détectée, le microphone est refermé et rien n'est envoyé.
 */
export const AUTO_LISTEN_NO_SPEECH_MS = 6_000

/**
 * Marge sous la limite globale de corps HTTP (10 000 000 octets), appliquée
 * avant la route vocale. Un audio proche de cette borne serait refusé en 413
 * par le middleware, sans message métier.
 */
export const MAX_UPLOAD_BYTES = 9_500_000

/** Formats que le backend accepte (`transcription_allowed_mime_types`). */
export const AUDIO_MIME_CANDIDATES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/mp4',
  'audio/ogg;codecs=opus',
]

const EXTENSIONS = {
  'audio/webm': 'webm',
  'audio/mp4': 'm4a',
  'audio/m4a': 'm4a',
  'audio/x-m4a': 'm4a',
  'audio/ogg': 'ogg',
  'audio/wav': 'wav',
  'audio/mpeg': 'mp3',
}

/** `audio/webm;codecs=opus` → `audio/webm`. */
export function normalizeAudioMime(type) {
  const value = String(type || '')
    .split(';')[0]
    .trim()
    .toLowerCase()
  return value || 'audio/webm'
}

export function audioFileExtension(mimeType) {
  return EXTENSIONS[normalizeAudioMime(mimeType)] || 'webm'
}

/**
 * Choisit le premier format supporté par le `MediaRecorder` du navigateur.
 * Retourne `''` si le navigateur n'annonce rien : on le laisse alors décider.
 */
export function pickRecorderMime(isTypeSupported) {
  if (typeof isTypeSupported !== 'function') return ''
  for (const candidate of AUDIO_MIME_CANDIDATES) {
    try {
      if (isTypeSupported(candidate)) return candidate
    } catch {
      /* certains navigateurs lèvent sur un type inconnu */
    }
  }
  return ''
}

/**
 * Clé d'idempotence d'un nouveau tour. Elle respecte le format exigé par le
 * backend (`^[A-Za-z0-9._:-]{8,100}$`) et n'est jamais réutilisée pour un autre
 * audio : un nouveau tour = une nouvelle clé.
 */
export function newTurnKey(cryptoImpl = typeof crypto !== 'undefined' ? crypto : undefined) {
  if (cryptoImpl && typeof cryptoImpl.randomUUID === 'function') {
    try {
      return `voice-${cryptoImpl.randomUUID()}`
    } catch {
      /* repli ci-dessous */
    }
  }
  const random = Math.random().toString(36).slice(2, 12)
  return `voice-${Date.now().toString(36)}-${random}`
}

export const SPEAK_PREFERENCE_KEY = 'bizsense.voice.speak'

/** La lecture vocale est active par défaut ; le choix reste sur l'appareil. */
export function readSpeakPreference(storage) {
  try {
    return storage?.getItem(SPEAK_PREFERENCE_KEY) !== '0'
  } catch {
    return true
  }
}

export function writeSpeakPreference(storage, enabled) {
  try {
    storage?.setItem(SPEAK_PREFERENCE_KEY, enabled ? '1' : '0')
  } catch {
    /* stockage indisponible : le choix vaut pour la session */
  }
}

/** Corps multipart attendu par `POST /api/assistant/voice/turn`. */
export function buildVoiceFormData({ blob, mimeType, durationMs, filename }) {
  const form = new FormData()
  const type = normalizeAudioMime(mimeType || blob?.type)
  const name = filename || `tour-vocal.${audioFileExtension(type)}`
  form.append('audio', blob, name)
  // Durée réellement mesurée pendant l'enregistrement ; jamais une valeur
  // inventée. Omise si la mesure n'est pas disponible.
  if (Number.isFinite(durationMs) && durationMs > 0) {
    form.append('duration_ms', String(Math.round(durationMs)))
  }
  return form
}

/* ------------------------------- Erreurs -------------------------------- */

const ERROR_TABLE = {
  turn_in_progress: {
    message: 'BizSense traite déjà votre message. Patientez un instant avant de reparler.',
    retryable: false,
    keyReusable: false,
  },
  turn_outcome_unknown: {
    message:
      'La réponse précédente est incertaine. Vérifiez le tableau de bord avant de renvoyer ce message : rien ne sera rejoué automatiquement.',
    retryable: false,
    keyReusable: false,
  },
  audio_too_large: {
    message: 'Cet enregistrement est trop volumineux. Parlez moins longtemps et réessayez.',
    retryable: false,
    keyReusable: true,
  },
  audio_unsupported_format: {
    message: 'Ce navigateur produit un format audio que BizSense ne lit pas. Essayez Chrome ou Safari à jour.',
    retryable: false,
    keyReusable: true,
  },
  audio_too_long: {
    message: 'Cet enregistrement est trop long. Reformulez en une phrase courte.',
    retryable: false,
    keyReusable: true,
  },
  audio_empty: {
    message: 'Aucun son n’a été capté. Rapprochez-vous du microphone et reparlez.',
    retryable: true,
    keyReusable: true,
  },
  audio_missing: {
    message: 'L’enregistrement n’a pas pu être envoyé. Réessayez.',
    retryable: true,
    keyReusable: true,
  },
  transcription_failed: {
    message: 'BizSense n’a pas réussi à comprendre cet enregistrement. Reformulez, plus lentement.',
    retryable: true,
    keyReusable: false,
  },
  transcription_unavailable: {
    message: 'La transcription vocale est momentanément indisponible. Vous pouvez utiliser le mode classique en attendant.',
    retryable: true,
    keyReusable: false,
  },
  idempotency_key_invalid: {
    message: 'Cet envoi n’a pas pu être identifié. Recommencez l’enregistrement.',
    retryable: false,
    keyReusable: false,
  },
  voice_turn_failed: {
    message: 'Le message n’a pas pu être traité. Vérifiez le tableau de bord avant de réessayer.',
    retryable: false,
    keyReusable: false,
  },
}

const NETWORK_ERROR = {
  code: 'network',
  status: 0,
  message: 'Impossible de joindre BizSense. Vérifiez votre connexion puis réessayez.',
  retryable: true,
  keyReusable: true,
}

/**
 * Traduit une `ApiError` du client HTTP en message actionnable, en indiquant si
 * un renvoi est sûr et si la même clé d'idempotence peut être réutilisée.
 */
export function describeVoiceError(error) {
  if (!error) return { ...NETWORK_ERROR, message: 'Un problème est survenu. Réessayez.' }
  if (error.isNetwork) return { ...NETWORK_ERROR }

  const status = Number(error.status) || 0
  const data = error.data && typeof error.data === 'object' ? error.data : null
  const code = typeof data?.detail === 'string' ? data.detail : error.code || `http_${status}`
  const entry = ERROR_TABLE[code]

  if (entry) {
    const backendMessage =
      code === 'transcription_failed' && typeof data?.message === 'string' && data.message.trim()
        ? data.message.trim()
        : null
    return {
      code,
      status,
      message: backendMessage || entry.message,
      retryable: entry.retryable,
      keyReusable: entry.keyReusable,
      conversationId: typeof data?.conversation_id === 'string' ? data.conversation_id : null,
      transcript: typeof data?.transcript === 'string' ? data.transcript : null,
    }
  }

  if (status === 401) {
    return {
      code: 'unauthenticated',
      status,
      message: 'Votre session a expiré. Reconnectez-vous pour continuer.',
      retryable: false,
      keyReusable: false,
    }
  }
  if (status === 403) {
    return {
      code: 'forbidden',
      status,
      message: 'Cette action n’est pas autorisée pour votre compte.',
      retryable: false,
      keyReusable: false,
    }
  }
  return {
    code,
    status,
    message: error.message || NETWORK_ERROR.message,
    retryable: status >= 500,
    keyReusable: status >= 500,
  }
}

/* --------------------------- Fin de parole ------------------------------ */

/**
 * Décide si l'assistant doit rouvrir l'écoute après sa réponse.
 *
 * Seule une question de précision rouvre le microphone : la réponse est
 * attendue et le contexte vient d'être posé. Une confirmation financière ne
 * rouvre jamais l'écoute automatiquement — elle exige un geste explicite — et
 * un tour dupliqué ou terminé ne relance rien.
 */
export function shouldResumeListening(turn) {
  if (!turn || turn.duplicate) return false
  if (turn.requiresClarification ?? turn.requires_clarification) return true
  const state = String(turn.state || '')
  return state === 'awaiting_clarification' || state === 'awaiting_sale_clarification'
}

export const VAD_DEFAULTS = {
  /** Amplitude RMS minimale considérée comme de la parole.
   *
   * Un seuil trop haut (0,015) laissait passer une voix calme ou un micro
   * éloigné pour du silence : l'écoute automatique se refermait sans rien
   * envoyer et l'utilisateur croyait que « rien n'avait été enregistré ».
   * 0,008 reste au-dessus du bruit de fond d'une pièce calme. */
  threshold: 0.008,
  /** Silence continu qui clôt le tour, une fois la parole détectée. */
  silenceMs: 1200,
  /** Parole cumulée nécessaire pour considérer que l'utilisateur a parlé. */
  minSpeechMs: 180,
  maxMs: MAX_TURN_MS,
  /** Délai sans aucune parole avant de refermer une écoute automatique (0 = désactivé). */
  noSpeechMs: 0,
}

export function createVadState(now = 0) {
  return { startedAt: now, lastVoiceAt: now, lastStepAt: now, speechMs: 0, spoke: false }
}

/**
 * Avance la détection de fin de parole sur un niveau RMS mesuré.
 * Ne déclenche l'arrêt qu'après une vraie prise de parole, pour ne pas couper
 * l'utilisateur qui réfléchit avant de parler.
 */
export function stepVad(state, { level, at }, options = {}) {
  const opts = { ...VAD_DEFAULTS, ...options }
  const delta = Math.max(0, at - (state.lastStepAt ?? state.startedAt))
  const speaking = Number(level) >= opts.threshold
  const speechMs = speaking ? state.speechMs + delta : state.speechMs
  const spoke = state.spoke || speechMs >= opts.minSpeechMs
  const lastVoiceAt = speaking ? at : state.lastVoiceAt
  const next = { ...state, speechMs, spoke, lastVoiceAt, lastStepAt: at }
  const elapsed = at - state.startedAt

  if (elapsed >= opts.maxMs) return { state: next, stop: true, reason: 'max_duration' }
  if (!spoke && opts.noSpeechMs > 0 && elapsed >= opts.noSpeechMs) {
    return { state: next, stop: true, reason: 'no_speech' }
  }
  if (spoke && at - lastVoiceAt >= opts.silenceMs) {
    return { state: next, stop: true, reason: 'silence' }
  }
  return { state: next, stop: false, reason: null }
}

/* ------------------------- Synthèse vocale ------------------------------ */

/**
 * Choisit une voix française : `fr-FR` d'abord, puis toute variante `fr`.
 * Retourne `null` si l'appareil n'en propose aucune.
 */
const FRENCH_VOICE_PREFERENCE = [
  'fr-cm', // Cameroun
  'fr-sn', // Sénégal
  'fr-ci', // Côte d’Ivoire
  'fr-bj', // Bénin
  'fr-ml', // Mali
  'fr-bf', // Burkina Faso
  'fr-gn', // Guinée
  'fr-tg', // Togo
  'fr-fr',
  'fr-be',
  'fr-ch',
  'fr-ca',
]

export function pickFrenchVoice(voices) {
  if (!Array.isArray(voices)) return null
  const french = voices.filter((voice) =>
    String(voice?.lang || '')
      .toLowerCase()
      .startsWith('fr'),
  )
  if (!french.length) return null
  // Variantes africaines d’abord quand l’appareil les expose (accent ciblé),
  // puis fr-FR et les autres francophones, puis le français générique.
  const score = (voice) => {
    const lang = String(voice.lang).toLowerCase().replace('_', '-')
    const preferred = FRENCH_VOICE_PREFERENCE.indexOf(lang)
    if (preferred >= 0) return preferred
    return lang.length > 2 ? 100 : 101
  }
  return [...french].sort((a, b) => score(a) - score(b))[0]
}

/**
 * Prépare une réponse pour la synthèse : sans emoji ni balisage, et bornée pour
 * ne pas lire un pavé. Le texte affiché à l'écran reste, lui, intégral.
 */
export function prepareSpeechText(text, { maxLength = 1200 } = {}) {
  const raw = String(text || '')
  if (!raw.trim()) return ''
  const cleaned = raw
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/[*_`#>]+/g, ' ')
    .replace(/[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{FE0F}\u{200D}]/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim()
  if (!cleaned) return ''
  if (cleaned.length <= maxLength) return cleaned

  const truncated = cleaned.slice(0, maxLength)
  const cut = Math.max(truncated.lastIndexOf('. '), truncated.lastIndexOf('! '), truncated.lastIndexOf('? '))
  const body = cut > maxLength * 0.5 ? truncated.slice(0, cut + 1) : truncated
  return `${body.trim()}…`
}
