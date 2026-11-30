import test from 'node:test'
import assert from 'node:assert/strict'
import {
  CONTACT_EMAIL,
  PRIVACY_URL,
  SUPPORT_PHONE,
  SUPPORT_PHONE_CONFIGURED,
  SUPPORT_PHONE_DISPLAY,
  WHATSAPP_CONFIGURED,
  WHATSAPP_NUMBER,
  WHATSAPP_NUMBER_DISPLAY,
  buildMailtoLink,
  buildWhatsAppLink,
  formatPhoneNumber,
  mailtoLink,
  normalizeContactEmail,
  normalizeSupportPhone,
  normalizeWhatsAppNumber,
  supportPhoneLink,
  whatsappLink,
} from '../siteConfig.js'

test('normalise un numéro international pour wa.me', () => {
  assert.equal(normalizeWhatsAppNumber('+228 90 00 12 34'), '22890001234')
  assert.equal(normalizeWhatsAppNumber('228-90-00-12-34'), '22890001234')
  assert.equal(normalizeWhatsAppNumber(' 22890001234 '), '22890001234')
})

test('refuse les numéros invalides et l’ancien numéro de test', () => {
  assert.equal(normalizeWhatsAppNumber(''), '')
  assert.equal(normalizeWhatsAppNumber(null), '')
  assert.equal(normalizeWhatsAppNumber('1234'), '')
  assert.equal(normalizeWhatsAppNumber('0123456789'), '')
  assert.equal(normalizeWhatsAppNumber('1234567890123456'), '')
  // Numéro fictif de l’ancienne version : ne doit jamais être publié.
  assert.equal(normalizeWhatsAppNumber('15551463984'), '')
  assert.equal(normalizeWhatsAppNumber('+1 555 146 3984'), '')
})

test('construit un lien wa.me avec le message encodé', () => {
  assert.equal(
    buildWhatsAppLink('22890001234', 'Bonjour & test'),
    'https://wa.me/22890001234?text=Bonjour%20%26%20test',
  )
  assert.equal(
    buildWhatsAppLink('22890001234', ''),
    'https://wa.me/22890001234',
  )
})

test('ne construit aucun lien WhatsApp sans numéro valide', () => {
  assert.equal(buildWhatsAppLink('', 'Bonjour'), null)
  assert.equal(buildWhatsAppLink('15551463984', 'Bonjour'), null)
  assert.equal(buildWhatsAppLink('abc', 'Bonjour'), null)
})

test('les constantes publiques restent cohérentes sans configuration', () => {
  assert.equal(WHATSAPP_CONFIGURED, Boolean(WHATSAPP_NUMBER))
  if (WHATSAPP_CONFIGURED) {
    assert.match(whatsappLink(), /^https:\/\/wa\.me\/\d+\?text=/)
  } else {
    assert.equal(whatsappLink(), null)
  }
  assert.equal(PRIVACY_URL.endsWith('/privacy'), true)
})

test('affiche les numéros internationaux de façon lisible', () => {
  assert.equal(formatPhoneNumber('22873394050'), '+228 73 39 40 50')
  assert.equal(formatPhoneNumber('+228 90 00 12 34'), '+228 90 00 12 34')
  assert.equal(formatPhoneNumber('15551463984'), '')
  assert.equal(formatPhoneNumber(''), '')
  assert.equal(WHATSAPP_NUMBER_DISPLAY, formatPhoneNumber(WHATSAPP_NUMBER))
})

test('le numéro d’assistance reste distinct du bot', () => {
  assert.equal(normalizeSupportPhone(WHATSAPP_NUMBER), '')
  assert.equal(normalizeSupportPhone('22890001234'), '22890001234')
  assert.equal(normalizeSupportPhone('1234'), '')
  assert.equal(normalizeSupportPhone('15551463984'), '')
})

test('aucun numéro d’assistance inventé par défaut', () => {
  assert.equal(SUPPORT_PHONE_CONFIGURED, Boolean(SUPPORT_PHONE))
  assert.equal(SUPPORT_PHONE_DISPLAY, formatPhoneNumber(SUPPORT_PHONE))
  if (SUPPORT_PHONE) {
    assert.notEqual(SUPPORT_PHONE, WHATSAPP_NUMBER)
    assert.equal(supportPhoneLink(), `tel:+${SUPPORT_PHONE}`)
  } else {
    assert.equal(supportPhoneLink(), null)
  }
})

test('valide une adresse e-mail publique', () => {
  assert.equal(normalizeContactEmail(' contact@bizsense.ai '), 'contact@bizsense.ai')
  assert.equal(normalizeContactEmail('support+site@exemple.tg'), 'support+site@exemple.tg')
  assert.equal(normalizeContactEmail(''), '')
  assert.equal(normalizeContactEmail('pas-un-email'), '')
  assert.equal(normalizeContactEmail('a@b'), '')
  assert.equal(normalizeContactEmail('a b@c.tg'), '')
})

test('construit un lien mailto avec sujet et corps', () => {
  assert.equal(
    buildMailtoLink('contact@bizsense.ai', 'Question', 'Bonjour'),
    'mailto:contact@bizsense.ai?subject=Question&body=Bonjour',
  )
  assert.equal(
    buildMailtoLink('contact@bizsense.ai'),
    'mailto:contact@bizsense.ai',
  )
  assert.equal(buildMailtoLink('', 'Question'), null)
  assert.equal(buildMailtoLink('invalide', 'Question'), null)
})

test('aucun contact e-mail inventé par défaut', () => {
  if (CONTACT_EMAIL) {
    assert.match(mailtoLink('Question'), /^mailto:/)
  } else {
    assert.equal(mailtoLink('Question'), null)
  }
})
