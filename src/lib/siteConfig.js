import { resolveBaseUrl } from './apiClient.js'

/**
 * Configuration publique du site.
 *
 * Le numéro WhatsApp est lu au build depuis Cloudflare Pages
 * (`VITE_WHATSAPP_NUMBER`). À défaut, le numéro officiel de référence communiqué
 * par le Product Lead est utilisé pour que le point d'entrée du site fonctionne
 * sans attendre la configuration Meta.
 *
 * Le numéro d'assistance humaine est volontairement vide par défaut : aucun
 * numéro fictif n'est publié. Il s'active avec `VITE_SUPPORT_PHONE` dès que
 * l'équipe dispose de sa ligne dédiée, distincte du bot.
 */

/** Ancien numéro de test : ne doit jamais être publié, même par erreur. */
const TEST_WHATSAPP_NUMBERS = new Set(['15551463984'])

/** Numéro officiel du bot (format wa.me, sans +). */
const OFFICIAL_WHATSAPP_NUMBER = '22873394050'

export const WHATSAPP_GREETING =
  'Bonjour BizSense AI, je souhaite découvrir votre assistant de gestion commerciale et financière.'

/**
 * Normalise un numéro au format attendu par wa.me : chiffres uniquement,
 * indicatif pays inclus, sans « + », sans espaces et sans zéro initial.
 */
export function normalizeWhatsAppNumber(raw) {
  const digits = String(raw || '').replace(/\D/g, '')
  if (!digits || digits.startsWith('0')) return ''
  if (digits.length < 8 || digits.length > 15) return ''
  if (TEST_WHATSAPP_NUMBERS.has(digits)) return ''
  return digits
}

/** Affiche un numéro international de façon lisible (ex. +228 73 39 40 50). */
export function formatPhoneNumber(raw) {
  const digits = normalizeWhatsAppNumber(raw)
  if (!digits) return ''
  if (digits.startsWith('228') && digits.length === 11) {
    const local = digits.slice(3)
    return `+228 ${local.slice(0, 2)} ${local.slice(2, 4)} ${local.slice(4, 6)} ${local.slice(6, 8)}`
  }
  return `+${digits}`
}

export function buildWhatsAppLink(number, message = WHATSAPP_GREETING) {
  const normalized = normalizeWhatsAppNumber(number)
  if (!normalized) return null
  const text = String(message || '').trim()
  const query = text ? `?text=${encodeURIComponent(text)}` : ''
  return `https://wa.me/${normalized}${query}`
}

const RAW_WHATSAPP_NUMBER =
  typeof import.meta !== 'undefined' && import.meta.env
    ? import.meta.env.VITE_WHATSAPP_NUMBER
    : ''

export const WHATSAPP_NUMBER =
  normalizeWhatsAppNumber(RAW_WHATSAPP_NUMBER) || OFFICIAL_WHATSAPP_NUMBER
export const WHATSAPP_NUMBER_DISPLAY = formatPhoneNumber(WHATSAPP_NUMBER)
export const WHATSAPP_CONFIGURED = Boolean(WHATSAPP_NUMBER)

/** Retourne le lien wa.me vers le numéro officiel (ou celui configuré au build). */
export function whatsappLink(message = WHATSAPP_GREETING) {
  return buildWhatsAppLink(WHATSAPP_NUMBER, message)
}

/**
 * Le numéro d'assistance doit rester distinct du canal automatisé : un même
 * numéro ne peut pas être à la fois le bot et une ligne humaine.
 */
export function normalizeSupportPhone(raw) {
  const digits = normalizeWhatsAppNumber(raw)
  if (!digits || digits === WHATSAPP_NUMBER) return ''
  return digits
}

const RAW_SUPPORT_PHONE =
  typeof import.meta !== 'undefined' && import.meta.env
    ? import.meta.env.VITE_SUPPORT_PHONE
    : ''

export const SUPPORT_PHONE = normalizeSupportPhone(RAW_SUPPORT_PHONE)
export const SUPPORT_PHONE_DISPLAY = formatPhoneNumber(SUPPORT_PHONE)
export const SUPPORT_PHONE_CONFIGURED = Boolean(SUPPORT_PHONE)

/** Lien téléphonique vers l'assistance humaine ; `null` si non configurée. */
export function supportPhoneLink() {
  return SUPPORT_PHONE ? `tel:+${SUPPORT_PHONE}` : null
}

export function normalizeContactEmail(raw) {
  const email = String(raw || '').trim()
  if (!email || email.length > 254) return ''
  return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email) ? email : ''
}

export function buildMailtoLink(email, subject = '', body = '') {
  const normalized = normalizeContactEmail(email)
  if (!normalized) return null
  const params = new URLSearchParams()
  if (subject) params.set('subject', subject)
  if (body) params.set('body', body)
  const query = params.toString()
  return `mailto:${normalized}${query ? `?${query}` : ''}`
}

const RAW_CONTACT_EMAIL =
  typeof import.meta !== 'undefined' && import.meta.env
    ? import.meta.env.VITE_CONTACT_EMAIL
    : ''

export const CONTACT_EMAIL = normalizeContactEmail(RAW_CONTACT_EMAIL)
export const CONTACT_EMAIL_CONFIGURED = Boolean(CONTACT_EMAIL)

/** Retourne `null` tant qu'aucune adresse officielle n'est configurée. */
export function mailtoLink(subject = '', body = '') {
  return buildMailtoLink(CONTACT_EMAIL, subject, body)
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
