/** Logique pure du panneau de vérification OTP (testable sans DOM). */

export const OTP_LENGTH = 6

export function normalizeCode(value) {
  return String(value ?? '').replace(/\D/g, '').slice(0, OTP_LENGTH)
}

export function isCodeComplete(value) {
  return normalizeCode(value).length === OTP_LENGTH
}

export function availableChannels(channels, { email, phone } = {}) {
  return (channels || []).filter((channel) =>
    channel === 'email' ? Boolean(email) : channel === 'whatsapp' ? Boolean(phone) : false,
  )
}

export function defaultChannelFor(available, preferred) {
  return available.includes(preferred) ? preferred : available[0] || 'email'
}

export function resetChannelState(channel) {
  return {
    channel,
    stage: 'choose',
    code: '',
    verificationId: null,
    error: '',
    success: false,
    countdown: 0,
  }
}

export function buildConfirmPayload({ channel, code, verificationId }) {
  const payload = { channel, code: normalizeCode(code) }
  if (verificationId) payload.verification_id = verificationId
  return payload
}

export function buildResendPayload({ channel, verificationId }) {
  const payload = { channel }
  if (verificationId) payload.verification_id = verificationId
  return payload
}
