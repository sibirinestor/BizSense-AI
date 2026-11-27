import { resolveBaseUrl } from './apiClient.js'

/**
 * Numéro affiché du compte WhatsApp Business, identique à
 * WHATSAPP_DISPLAY_PHONE_NUMBER côté backend. /api/whatsapp/status exige une
 * session : cette copie publique est donc la source des liens wa.me de la
 * landing, sans jamais en inventer un autre.
 */
export const WHATSAPP_NUMBER = '15551463984'

export const WHATSAPP_GREETING =
  'Bonjour BizSense, je souhaite découvrir le service pour mon commerce.'

export function whatsappLink(message = WHATSAPP_GREETING) {
  return `https://wa.me/${WHATSAPP_NUMBER}?text=${encodeURIComponent(message)}`
}

const API_BASE = resolveBaseUrl(
  typeof import.meta !== 'undefined' && import.meta.env
    ? import.meta.env.VITE_API_BASE_URL || import.meta.env.VITE_API_URL
    : undefined,
  typeof window !== 'undefined' ? window.location.hostname : undefined,
)

/** Politique de confidentialité publique réellement servie par le backend. */
export const PRIVACY_URL = `${API_BASE}/privacy`

/** Page statique du site (aucune route « conditions » n'existe côté backend). */
export const TERMS_URL = '/conditions.html'
