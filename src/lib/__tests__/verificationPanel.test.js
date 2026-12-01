import test from 'node:test'
import assert from 'node:assert/strict'
import {
  OTP_LENGTH,
  availableChannels,
  buildConfirmPayload,
  buildResendPayload,
  defaultChannelFor,
  isCodeComplete,
  normalizeCode,
  resetChannelState,
} from '../verificationPanel.js'

test('seuls les canaux réellement disponibles sont proposés', () => {
  assert.deepEqual(availableChannels(['email', 'whatsapp'], { email: 'a@b.c' }), ['email'])
  assert.deepEqual(availableChannels(['email', 'whatsapp'], { phone: '+22890000000' }), ['whatsapp'])
  assert.deepEqual(
    availableChannels(['email', 'whatsapp'], { email: 'a@b.c', phone: '+22890000000' }),
    ['email', 'whatsapp'],
  )
  assert.deepEqual(availableChannels(['email', 'whatsapp'], {}), [])
  assert.deepEqual(availableChannels(['email', 'sms'], { email: 'a@b.c' }), ['email'])
})

test('le canal par défaut reste disponible ou bascule sur le premier canal utile', () => {
  assert.equal(defaultChannelFor(['email', 'whatsapp'], 'whatsapp'), 'whatsapp')
  assert.equal(defaultChannelFor(['email'], 'whatsapp'), 'email')
  assert.equal(defaultChannelFor([], 'whatsapp'), 'email')
})

test('la saisie OTP est strictement limitée à six chiffres', () => {
  assert.equal(OTP_LENGTH, 6)
  assert.equal(normalizeCode('12a3-45 6'), '123456')
  assert.equal(normalizeCode('1234567'), '123456')
  assert.equal(normalizeCode(undefined), '')
  assert.equal(isCodeComplete('12345'), false)
  assert.equal(isCodeComplete('123456'), true)
})

test('changer de canal remet à zéro le code et le verification_id', () => {
  const state = resetChannelState('whatsapp')
  assert.equal(state.channel, 'whatsapp')
  assert.equal(state.stage, 'choose')
  assert.equal(state.code, '')
  assert.equal(state.verificationId, null)
  assert.equal(state.error, '')
  assert.equal(state.success, false)
  assert.equal(state.countdown, 0)
})

test('confirm et resend conservent le verification_id quand il existe', () => {
  const confirm = buildConfirmPayload({
    channel: 'email',
    code: '12 34 56',
    verificationId: 'verification-123',
  })
  assert.deepEqual(confirm, {
    channel: 'email',
    code: '123456',
    verification_id: 'verification-123',
  })

  const resend = buildResendPayload({ channel: 'whatsapp', verificationId: 'verification-123' })
  assert.deepEqual(resend, { channel: 'whatsapp', verification_id: 'verification-123' })
})

test('aucun verification_id inventé quand la demande initiale n’en fournit pas', () => {
  const confirm = buildConfirmPayload({ channel: 'email', code: '123456' })
  assert.deepEqual(confirm, { channel: 'email', code: '123456' })
  assert.deepEqual(buildResendPayload({ channel: 'email' }), { channel: 'email' })
})
