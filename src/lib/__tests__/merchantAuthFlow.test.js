import test from 'node:test'
import assert from 'node:assert/strict'
import {
  EMAIL_VERIFICATION_REQUIRED,
  FAILED,
  INCOMPLETE_OTP_MESSAGE,
  OTP_CODE_LENGTH,
  OTP_REQUIRED,
  SESSION_READY,
  buildPhoneOnlyRegistration,
  confirmPhoneActivation,
  describeOtpError,
  isOtpComplete,
  loginWithPhoneCode,
  normalizeOtpInput,
  otpGuidance,
  startPhoneActivation,
  submitPhoneRegistration,
} from '../merchantAuthFlow.js'

const PHONE = '+22890001234'

/* ------------------------------ Doublures d'API ------------------------------ */

function recorder(result) {
  const calls = []
  const fn = async (...args) => {
    calls.push(args)
    if (result instanceof Error) throw result
    return typeof result === 'function' ? result(...args) : result
  }
  fn.calls = calls
  return fn
}

function apiError(message, { status = 400, code } = {}) {
  const error = new Error(message)
  error.status = status
  if (code) error.code = code
  return error
}

/* ------------------------------- Saisie du code ------------------------------ */

test('un code n’accepte que des chiffres, plafonné à six', () => {
  assert.equal(OTP_CODE_LENGTH, 6)
  assert.equal(normalizeOtpInput('12a3-45 6'), '123456')
  assert.equal(normalizeOtpInput('1234567'), '123456')
  assert.equal(normalizeOtpInput('  '), '')
  assert.equal(normalizeOtpInput(undefined), '')
})

test('le bouton n’est activable qu’avec six chiffres', () => {
  assert.equal(isOtpComplete(''), false)
  assert.equal(isOtpComplete('1234'), false)
  assert.equal(isOtpComplete('12345'), false)
  assert.equal(isOtpComplete('1234567'), true, 'les chiffres au-delà de six sont ignorés')
  assert.equal(isOtpComplete('123456'), true)
})

test('l’aide sous le champ décrit l’état du code saisi', () => {
  assert.match(otpGuidance(''), /Saisissez les 6 chiffres/)
  assert.match(otpGuidance('1234'), /Code incomplet : 4 chiffres sur 6/)
  assert.match(otpGuidance('1'), /Code incomplet : 1 chiffre sur 6/)
  assert.equal(otpGuidance('123456'), 'Code complet.')
})

/* --------------------------------- Inscription -------------------------------- */

test('l’inscription téléphone seul ne demande ni e-mail ni mot de passe', () => {
  const payload = buildPhoneOnlyRegistration({
    phoneNumber: ` ${PHONE} `,
    displayName: ' Ama ',
    businessName: '',
    businessSector: 'commerce',
    city: ' Lomé ',
  })

  assert.equal(payload.email, null)
  assert.equal(payload.password, null)
  assert.equal(payload.phone_number, PHONE)
  assert.equal(payload.display_name, 'Ama')
  assert.equal(payload.business_name, null)
  assert.equal(payload.city, 'Lomé')
  assert.equal(payload.accept_terms, true)
})

test('l’inscription téléphone seul mène à l’écran OTP', async () => {
  const calls = []
  const register = async (payload) => {
    calls.push(payload)
    const error = apiError('Compte créé. Saisissez le code reçu sur WhatsApp.', {
      code: OTP_REQUIRED,
    })
    error.phone = PHONE
    throw error
  }

  const result = await submitPhoneRegistration({ register, phoneNumber: PHONE })

  assert.equal(result.kind, OTP_REQUIRED)
  assert.equal(result.phone, PHONE)
  assert.match(result.message, /WhatsApp/)
  assert.equal(calls.length, 1)
  assert.equal(calls[0].email, null)
  assert.equal(calls[0].password, null)
})

test('une inscription refusée remonte un message affichable', async () => {
  const register = async () => {
    throw apiError('Ce numéro de téléphone est déjà utilisé.', { status: 409 })
  }

  const result = await submitPhoneRegistration({ register, phoneNumber: PHONE })

  assert.equal(result.kind, FAILED)
  assert.match(result.error, /déjà utilisé/)
})

test('une inscription sans numéro n’appelle pas l’API', async () => {
  const register = recorder({})
  const result = await submitPhoneRegistration({ register, phoneNumber: '   ' })

  assert.equal(result.kind, FAILED)
  assert.equal(register.calls.length, 0)
})

test('une création immédiatement utilisable donne une session prête', async () => {
  const register = recorder({ access_token: 'jeton' })
  const result = await submitPhoneRegistration({ register, phoneNumber: PHONE })

  assert.equal(result.kind, SESSION_READY)
  assert.deepEqual(result.session, { access_token: 'jeton' })
})

test('la vérification e-mail reste un résultat distinct de l’OTP', async () => {
  const register = async () => {
    const error = apiError('Compte créé. Vérifiez votre e-mail.', {
      code: EMAIL_VERIFICATION_REQUIRED,
    })
    error.email = 'ama@exemple.com'
    throw error
  }

  const result = await submitPhoneRegistration({ register, phoneNumber: PHONE })

  assert.equal(result.kind, EMAIL_VERIFICATION_REQUIRED)
  assert.equal(result.email, 'ama@exemple.com')
})

/* ---------------------------- Activation du numéro ---------------------------- */

test('l’activation prévient quand le code est simulé en développement', async () => {
  const requestPhoneVerification = recorder({ status: 'simulated', code: '123456' })
  const result = await startPhoneActivation({ requestPhoneVerification })

  assert.equal(result.ok, true)
  assert.equal(result.devCode, '123456')
  assert.match(result.message, /démonstration/)
})

test('l’activation annonce l’envoi réel sans exposer de code', async () => {
  const requestPhoneVerification = recorder({ status: 'sent' })
  const result = await startPhoneActivation({ requestPhoneVerification })

  assert.equal(result.ok, true)
  assert.equal(result.devCode, '')
  assert.match(result.message, /envoyé sur votre WhatsApp/)
})

test('un échec d’envoi est rendu lisible sans casser l’écran', async () => {
  const requestPhoneVerification = async () => {
    throw apiError('Envoi impossible pour le moment.', { status: 503 })
  }
  const result = await startPhoneActivation({ requestPhoneVerification })

  assert.equal(result.ok, false)
  assert.match(result.error, /Envoi impossible/)
})

test('un code incomplet n’appelle jamais l’API de confirmation', async () => {
  const confirmPhoneVerification = recorder({ phone_verified: true })
  const adoptSession = recorder({ user: { id: 'u1' } })

  const result = await confirmPhoneActivation({
    code: '1234',
    confirmPhoneVerification,
    adoptSession,
  })

  assert.equal(result.ok, false)
  assert.equal(result.error, INCOMPLETE_OTP_MESSAGE)
  assert.equal(confirmPhoneVerification.calls.length, 0)
  assert.equal(adoptSession.calls.length, 0)
})

test('six chiffres valident le numéro puis adoptent la session', async () => {
  const confirmPhoneVerification = recorder({ phone_verified: true })
  const adoptSession = recorder({ user: { id: 'u1', phone_verified: true } })

  const result = await confirmPhoneActivation({
    code: '12 34 56',
    confirmPhoneVerification,
    adoptSession,
  })

  assert.equal(result.ok, true)
  assert.deepEqual(result.user, { id: 'u1', phone_verified: true })
  assert.deepEqual(confirmPhoneVerification.calls, [['123456']])
  assert.equal(adoptSession.calls.length, 1, 'la session est adoptée une seule fois')
})

test('un code refusé à l’activation affiche l’erreur du backend', async () => {
  const confirmPhoneVerification = async () => {
    throw apiError('Code de vérification invalide ou expiré.', { status: 400 })
  }
  const adoptSession = recorder({ user: { id: 'u1' } })

  const result = await confirmPhoneActivation({
    code: '000000',
    confirmPhoneVerification,
    adoptSession,
  })

  assert.equal(result.ok, false)
  assert.match(result.error, /invalide ou expiré/)
  assert.equal(adoptSession.calls.length, 0, 'aucune session n’est adoptée sans preuve')
})

/* ------------------------------ Connexion par OTP ----------------------------- */

test('la connexion d’un compte existant envoie le numéro et le code', async () => {
  const loginWithOtp = recorder({
    access_token: 'jeton',
    user: { id: 'u1' },
    business_ids: ['b1'],
  })

  const result = await loginWithPhoneCode({
    phoneNumber: ` ${PHONE} `,
    code: '654321',
    loginWithOtp,
  })

  assert.equal(result.ok, true)
  assert.deepEqual(loginWithOtp.calls, [[PHONE, '654321']])
  assert.deepEqual(result.session.business_ids, ['b1'])
})

test('la connexion refuse un code incomplet sans atteindre l’API', async () => {
  const loginWithOtp = recorder({ access_token: 'jeton' })

  const result = await loginWithPhoneCode({
    phoneNumber: PHONE,
    code: '654',
    loginWithOtp,
  })

  assert.equal(result.ok, false)
  assert.equal(result.error, INCOMPLETE_OTP_MESSAGE)
  assert.equal(loginWithOtp.calls.length, 0)
})

test('la connexion exige un numéro avant tout appel', async () => {
  const loginWithOtp = recorder({ access_token: 'jeton' })

  const result = await loginWithPhoneCode({ phoneNumber: ' ', code: '654321', loginWithOtp })

  assert.equal(result.ok, false)
  assert.match(result.error, /numéro de téléphone/)
  assert.equal(loginWithOtp.calls.length, 0)
})

/* --------------------------- Erreurs et expirations --------------------------- */

test('un code expiré invite à en demander un nouveau', () => {
  const error = apiError('Verification token expired', { status: 400 })
  assert.equal(describeOtpError(error), 'Le code a expiré. Demandez un nouveau code.')
})

test('le message générique du backend n’est pas présenté comme une expiration', () => {
  const error = apiError('Code de vérification invalide ou expiré.', { status: 400 })
  assert.equal(describeOtpError(error), 'Code de vérification invalide ou expiré.')
})

test('une limite de tentatives conserve le message du backend', () => {
  const error = apiError('Trop de tentatives. Réessayez plus tard.', { status: 429 })
  assert.match(describeOtpError(error), /Trop de tentatives/)
})

test('une erreur sans message reste compréhensible', () => {
  assert.match(describeOtpError({}), /Code invalide/)
  assert.match(describeOtpError(null), /Code invalide/)
})

test('l’expiration est propagée à la connexion par OTP', async () => {
  const loginWithOtp = async () => {
    throw apiError('Code de vérification invalide ou expiré.', { status: 400 })
  }

  const result = await loginWithPhoneCode({ phoneNumber: PHONE, code: '654321', loginWithOtp })

  assert.equal(result.ok, false)
  assert.match(result.error, /invalide ou expiré/)
})
