/**
 * Parcours d'authentification marchand, isolé du rendu React.
 *
 * Le backend n'accepte qu'un code à six chiffres (`^\d{6}$`). Toute la décision
 * « ce code peut-il être envoyé ? » vit donc ici, en JS pur, pour rester
 * testable avec `node --test` sans DOM ni transformation JSX.
 *
 * Les fonctions reçoivent leurs dépendances (appels API, adoption de session)
 * en argument : les tests les remplacent par des doublures, aucun service réel
 * n'est contacté.
 */

export const OTP_CODE_LENGTH = 6

export const INCOMPLETE_OTP_MESSAGE =
  'Saisissez les 6 chiffres reçus sur WhatsApp pour continuer.'

/* Codes renvoyés par le store : ils servent aussi de type de résultat. */
export const OTP_REQUIRED = 'phone_verification_required'
export const EMAIL_VERIFICATION_REQUIRED = 'verification_required'
export const SESSION_READY = 'session_ready'
export const FAILED = 'failed'

/** Ne conserve que les chiffres, plafonnés à la longueur d'un code. */
export function normalizeOtpInput(value) {
  return String(value ?? '')
    .replace(/\D/g, '')
    .slice(0, OTP_CODE_LENGTH)
}

/** Vrai uniquement pour un code complet : le bouton ne s'active qu'ici. */
export function isOtpComplete(value) {
  return normalizeOtpInput(value).length === OTP_CODE_LENGTH
}

/** Texte d'aide affiché sous le champ, cohérent avec l'état du code saisi. */
export function otpGuidance(value) {
  const length = normalizeOtpInput(value).length
  if (length === 0) {
    return `Saisissez les ${OTP_CODE_LENGTH} chiffres reçus sur WhatsApp.`
  }
  if (length < OTP_CODE_LENGTH) {
    return `Code incomplet : ${length} chiffre${length > 1 ? 's' : ''} sur ${OTP_CODE_LENGTH}.`
  }
  return 'Code complet.'
}

/**
 * Message d'erreur d'un code refusé.
 *
 * Le backend reste volontairement générique (« code invalide ou expiré ») pour
 * ne rien révéler ; on distingue seulement l'expiration et la limite de
 * tentatives, qui appellent une nouvelle demande de code.
 */
export function describeOtpError(error) {
  const message = typeof error?.message === 'string' ? error.message.trim() : ''
  // Le message générique du backend (« invalide ou expiré ») ne permet pas de
  // trancher : on le restitue tel quel au lieu d'affirmer une expiration.
  const isAmbiguous = /invalide/i.test(message)
  if (/expir/i.test(message) && !isAmbiguous) {
    return 'Le code a expiré. Demandez un nouveau code.'
  }
  if (error?.status === 429) {
    return message || 'Trop de tentatives. Demandez un nouveau code.'
  }
  if (message) return message
  return 'Code invalide. Vérifiez les 6 chiffres reçus sur WhatsApp.'
}

/** Charge utile d'une inscription téléphone seul : ni e-mail, ni mot de passe. */
export function buildPhoneOnlyRegistration({
  phoneNumber,
  displayName,
  businessName,
  businessSector,
  city,
} = {}) {
  return {
    email: null,
    password: null,
    display_name: displayName?.trim() || null,
    business_name: businessName?.trim() || null,
    phone_number: String(phoneNumber ?? '').trim(),
    business_sector: businessSector || null,
    city: city?.trim() || null,
    accept_terms: true,
  }
}

/**
 * Inscription sans e-mail.
 *
 * Résultat :
 * - `OTP_REQUIRED` : compte créé, la preuve du numéro reste à faire ;
 * - `EMAIL_VERIFICATION_REQUIRED` : le backend a choisi la voie e-mail ;
 * - `SESSION_READY` : session déjà utilisable ;
 * - `FAILED` : rien n'a été créé, `error` porte le message à afficher.
 */
export async function submitPhoneRegistration({
  register,
  phoneNumber,
  displayName,
  businessName,
  businessSector,
  city,
}) {
  const phone = String(phoneNumber ?? '').trim()
  if (!phone) {
    return { kind: FAILED, error: 'Indiquez votre numéro WhatsApp.' }
  }

  try {
    const created = await register(
      buildPhoneOnlyRegistration({ phoneNumber: phone, displayName, businessName, businessSector, city }),
    )
    return { kind: SESSION_READY, session: created ?? null }
  } catch (error) {
    if (error?.code === OTP_REQUIRED) {
      return {
        kind: OTP_REQUIRED,
        phone: error.phone || phone,
        message:
          error.message ||
          'Compte créé. Saisissez le code reçu sur WhatsApp pour activer votre espace.',
      }
    }
    if (error?.code === EMAIL_VERIFICATION_REQUIRED) {
      return {
        kind: EMAIL_VERIFICATION_REQUIRED,
        email: error.email || null,
        message: error.message || 'Compte créé. Vérifiez votre e-mail pour l’activer.',
      }
    }
    return {
      kind: FAILED,
      error: error?.message || 'Création du compte impossible. Réessayez.',
    }
  }
}

/** Demande l'envoi du code d'activation sur le numéro du compte. */
export async function startPhoneActivation({ requestPhoneVerification }) {
  try {
    const response = await requestPhoneVerification()
    const devCode = typeof response?.code === 'string' ? response.code : ''
    return {
      ok: true,
      devCode,
      message: devCode
        ? 'Code de démonstration pré-rempli (environnement de développement).'
        : 'Un code vient d’être envoyé sur votre WhatsApp.',
    }
  } catch (error) {
    return { ok: false, error: error?.message || 'Envoi du code impossible. Réessayez.' }
  }
}

/**
 * Valide le code d'activation puis adopte la session.
 *
 * Un code incomplet n'atteint jamais l'API : le backend n'accepte que six
 * chiffres, l'appeler avec moins ne produirait qu'une erreur trompeuse.
 */
export async function confirmPhoneActivation({
  code,
  confirmPhoneVerification,
  adoptSession,
}) {
  if (!isOtpComplete(code)) {
    return { ok: false, error: INCOMPLETE_OTP_MESSAGE }
  }
  try {
    await confirmPhoneVerification(normalizeOtpInput(code))
    const me = await adoptSession()
    return { ok: true, user: me?.user ?? null }
  } catch (error) {
    return { ok: false, error: describeOtpError(error) }
  }
}

/** Connexion d'un compte existant par numéro + code WhatsApp. */
export async function loginWithPhoneCode({ phoneNumber, code, loginWithOtp }) {
  const phone = String(phoneNumber ?? '').trim()
  if (!phone) {
    return { ok: false, error: 'Indiquez votre numéro de téléphone.' }
  }
  if (!isOtpComplete(code)) {
    return { ok: false, error: INCOMPLETE_OTP_MESSAGE }
  }
  try {
    const session = await loginWithOtp(phone, normalizeOtpInput(code))
    return { ok: true, session: session ?? null }
  } catch (error) {
    return { ok: false, error: describeOtpError(error) }
  }
}
