/**
 * Détection honnête des capacités audio du navigateur.
 *
 * Cette fonction ne demande aucune permission et n'enregistre rien : elle
 * vérifie seulement que les API nécessaires existent. La capture audio
 * elle-même arrive à une étape ultérieure du mode vocal.
 */

export const VOICE_UNSUPPORTED_REASONS = {
  NO_BROWSER: 'no-browser',
  INSECURE_CONTEXT: 'insecure-context',
  NO_MEDIA_DEVICES: 'no-media-devices',
  NO_RECORDER: 'no-recorder',
}

export const VOICE_UNSUPPORTED_LABELS = {
  [VOICE_UNSUPPORTED_REASONS.NO_BROWSER]: 'Aucun navigateur détecté.',
  [VOICE_UNSUPPORTED_REASONS.INSECURE_CONTEXT]:
    'Cette page n’est pas servie en HTTPS : le navigateur bloque l’accès au microphone.',
  [VOICE_UNSUPPORTED_REASONS.NO_MEDIA_DEVICES]:
    'Ce navigateur n’expose pas l’accès au microphone.',
  [VOICE_UNSUPPORTED_REASONS.NO_RECORDER]:
    'Ce navigateur ne sait pas enregistrer d’audio.',
}

/**
 * @param {object} [scope] objet portant `navigator` et `MediaRecorder`
 *   (`window` par défaut). Injecté dans les tests.
 * @returns {{supported: boolean, reason: string|null}}
 */
export function detectVoiceSupport(scope = typeof window !== 'undefined' ? window : undefined) {
  if (!scope) return { supported: false, reason: VOICE_UNSUPPORTED_REASONS.NO_BROWSER }
  if (scope.isSecureContext === false) {
    return { supported: false, reason: VOICE_UNSUPPORTED_REASONS.INSECURE_CONTEXT }
  }
  const media = scope.navigator?.mediaDevices
  if (!media || typeof media.getUserMedia !== 'function') {
    return { supported: false, reason: VOICE_UNSUPPORTED_REASONS.NO_MEDIA_DEVICES }
  }
  if (typeof scope.MediaRecorder !== 'function') {
    return { supported: false, reason: VOICE_UNSUPPORTED_REASONS.NO_RECORDER }
  }
  return { supported: true, reason: null }
}

export function voiceUnsupportedLabel(reason) {
  return VOICE_UNSUPPORTED_LABELS[reason] || 'L’enregistrement audio n’est pas disponible ici.'
}
