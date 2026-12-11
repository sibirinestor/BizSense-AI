/**
 * Helpers d'affichage du mode vocal.
 *
 * Fonctions pures, sans état ni accès réseau : elles formatent les libellés
 * et les horodatages renvoyés par l'API pour les composants de la page
 * `VoiceAssistant`. Les tests unitaires vivent dans
 * `src/lib/__tests__/voiceFormat.test.js`.
 */

export const CHANNEL_LABELS = Object.freeze({
  whatsapp: 'WhatsApp',
  whatsapp_simulated: 'WhatsApp · simulation',
  web_voice: 'Mode vocal',
})

const CHANNEL_FALLBACK = 'Conversation'

/** Libellé lisible d'un canal de conversation. */
export function channelLabel(channel) {
  return CHANNEL_LABELS[channel] || channel || CHANNEL_FALLBACK
}

/** Horodatage court `12 déc., 14:05`, vide si la date est invalide. */
export function formatStamp(iso) {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString('fr-FR', {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })
}

/** Durée `m:ss` à partir de millisecondes. */
export function formatClock(ms) {
  const total = Math.max(0, Math.round(ms / 1000))
  const minutes = Math.floor(total / 60)
  const seconds = String(total % 60).padStart(2, '0')
  return `${minutes}:${seconds}`
}

/** Premier mot d'un nom, ou `null` si le nom est vide. */
export function firstNameOf(name) {
  const value = String(name || '').trim()
  if (!value) return null
  return value.split(/\s+/)[0]
}

/** Opérations financières d'un aperçu en attente. */
export function operationsOf(pending) {
  const operations = pending?.payload?.operations
  return Array.isArray(operations) ? operations : []
}

/** Lignes produit d'un aperçu de vente. */
export function linesOf(pending) {
  const lines = pending?.payload?.lines
  return Array.isArray(lines) ? lines : []
}
