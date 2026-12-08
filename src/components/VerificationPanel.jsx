import { useCallback, useEffect, useRef, useState } from 'react'
import { authApi } from '../lib/api.js'
import {
  OTP_LENGTH,
  availableChannels,
  buildConfirmPayload,
  buildResendPayload,
  defaultChannelFor,
  isCodeComplete,
  normalizeCode,
  resetChannelState,
} from '../lib/verificationPanel.js'

/**
 * Vérification OTP commune (e-mail Resend + WhatsApp Meta).
 * - choix de la méthode ;
 * - saisie code 6 chiffres accessible ;
 * - compte à rebours avant renvoi ;
 * - renvoi ; changement de canal ;
 * - états chargement / succès / erreur ;
 * - mobile responsive + accessibilité (aria-live, labels, inputMode numeric).
 */
export default function VerificationPanel({
  channels = ['email', 'whatsapp'],
  email,
  phone,
  defaultChannel = 'email',
  onVerified,
  title = 'Vérifier votre identité',
}) {
  const available = availableChannels(channels, { email, phone })
  const [channel, setChannel] = useState(defaultChannelFor(available, defaultChannel))
  const [stage, setStage] = useState('choose') // choose | code
  const [code, setCode] = useState('')
  const [verificationId, setVerificationId] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState(false)
  const [countdown, setCountdown] = useState(0)
  const timerRef = useRef(null)
  const availableKey = available.join('|')

  const clearTimer = useCallback(() => {
    if (timerRef.current) {
      clearInterval(timerRef.current)
      timerRef.current = null
    }
  }, [])

  const startCountdown = useCallback((seconds) => {
    clearTimer()
    setCountdown(Math.max(0, Number(seconds) || 0))
    if (!seconds) return
    timerRef.current = setInterval(() => {
      setCountdown((prev) => {
        if (prev <= 1) {
          clearTimer()
          return 0
        }
        return prev - 1
      })
    }, 1000)
  }, [clearTimer])

  useEffect(() => () => clearTimer(), [clearTimer])

  useEffect(() => {
    // Ne jamais conserver un canal qui n'est plus disponible (ex. numéro ou
    // e-mail retiré du compte) ni un code lié à l'ancien canal.
    if (!available.includes(channel)) {
      const reset = resetChannelState(available[0] || 'email')
      setChannel(reset.channel)
      setStage(reset.stage)
      setCode(reset.code)
      setVerificationId(reset.verificationId)
      setError(reset.error)
      setSuccess(reset.success)
      clearTimer()
      setCountdown(reset.countdown)
    }
  }, [availableKey, channel, clearTimer])

  async function requestCode(nextChannel = channel) {
    setLoading(true)
    setError('')
    setSuccess(false)
    try {
      const resp = await authApi.requestVerification({ channel: nextChannel })
      setChannel(nextChannel)
      setVerificationId(resp?.verification_id || null)
      setCode('')
      setStage('code')
      startCountdown(resp?.resend_after ?? 60)
    } catch (err) {
      setError(err?.message || 'Impossible d’envoyer le code. Réessayez.')
    } finally {
      setLoading(false)
    }
  }

  async function resendCode() {
    setLoading(true)
    setError('')
    try {
      const resp = await authApi.resendVerificationOtp(
        buildResendPayload({ channel, verificationId }),
      )
      setVerificationId(resp?.verification_id || verificationId)
      setCode('')
      startCountdown(resp?.resend_after ?? 60)
    } catch (err) {
      setError(err?.message || 'Renvoi indisponible. Réessayez plus tard.')
    } finally {
      setLoading(false)
    }
  }

  async function confirmCode(event) {
    event?.preventDefault?.()
    if (!isCodeComplete(code)) {
      setError('Saisissez les 6 chiffres du code.')
      return
    }
    setLoading(true)
    setError('')
    try {
      await authApi.confirmVerification(
        buildConfirmPayload({ channel, code, verificationId }),
      )
      setSuccess(true)
      clearTimer()
      onVerified?.(channel)
    } catch (err) {
      setError('Code invalide ou expiré. Réessayez.')
    } finally {
      setLoading(false)
    }
  }

  function changeChannel(nextChannel) {
    const reset = resetChannelState(nextChannel)
    setChannel(reset.channel)
    setStage(reset.stage)
    setCode(reset.code)
    setVerificationId(reset.verificationId)
    setError(reset.error)
    setSuccess(reset.success)
    clearTimer()
    setCountdown(reset.countdown)
  }

  if (success) {
    return (
      <section className="verification-panel" aria-live="polite">
        <h3>{title}</h3>
        <p role="status">Vérification réussie. Votre canal est maintenant vérifié.</p>
      </section>
    )
  }

  return (
    <section className="verification-panel" aria-labelledby="verification-title" aria-busy={loading} style={{ maxWidth: '100%' }}>
      <h3 id="verification-title">{title}</h3>

      {available.length === 0 && (
        <p role="status">Aucun canal de vérification n’est disponible pour ce compte.</p>
      )}

      {/* Choix de la méthode */}
      <fieldset style={{ border: 0, padding: 0, margin: '0 0 12px 0' }}>
        <legend className="sr-only">Méthode de vérification</legend>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }} role="radiogroup" aria-label="Méthode de vérification">
          {available.includes('email') && (
            <button
              type="button"
              role="radio"
              aria-checked={channel === 'email'}
              onClick={() => changeChannel('email')}
              disabled={loading}
              style={{ flex: '1 1 140px' }}
            >
              E-mail
            </button>
          )}
          {available.includes('whatsapp') && (
            <button
              type="button"
              role="radio"
              aria-checked={channel === 'whatsapp'}
              onClick={() => changeChannel('whatsapp')}
              disabled={loading}
              style={{ flex: '1 1 140px' }}
            >
              WhatsApp
            </button>
          )}
        </div>
      </fieldset>

      {stage === 'choose' ? (
        <button type="button" onClick={() => requestCode(channel)} disabled={loading || available.length === 0} style={{ width: '100%' }}>
          {loading ? 'Envoi…' : 'Envoyer le code'}
        </button>
      ) : (
        <form onSubmit={confirmCode} noValidate style={{ display: 'grid', gap: '12px' }}>
          <label htmlFor="otp-code" style={{ fontSize: '14px' }}>Code à 6 chiffres</label>
          <input
            id="otp-code"
            name="otp-code"
            type="text"
            inputMode="numeric"
            autoComplete="one-time-code"
            pattern="[0-9]{6}"
            maxLength={OTP_LENGTH}
            value={code}
            onChange={(e) => setCode(normalizeCode(e.target.value))}
            aria-describedby="otp-help otp-error"
            aria-invalid={Boolean(error)}
            disabled={loading}
            style={{ fontSize: '24px', letterSpacing: '6px', textAlign: 'center', width: '100%', boxSizing: 'border-box' }}
          />
          <p id="otp-help" style={{ fontSize: '12px', color: 'var(--muted)', margin: 0 }}>
            Saisissez les 6 chiffres reçus. Le code expire rapidement.
          </p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
            <button type="submit" disabled={loading || normalizeCode(code).length !== OTP_LENGTH} style={{ flex: '1 1 140px' }}>
              {loading ? 'Vérification…' : 'Vérifier'}
            </button>
            <button
              type="button"
              onClick={resendCode}
              disabled={loading || countdown > 0}
              style={{ flex: '1 1 140px' }}
              aria-live="polite"
            >
              {countdown > 0 ? `Renvoyer dans ${countdown}s` : 'Renvoyer le code'}
            </button>
          </div>
          {available.length > 1 && (
            <button
              type="button"
              onClick={() => changeChannel(available.find((c) => c !== channel))}
              disabled={loading}
            >
              Changer de méthode
            </button>
          )}
        </form>
      )}

      <div id="otp-error" role="alert" aria-live="assertive" style={{ color: 'var(--danger-ink)', fontSize: '14px', marginTop: '8px', minHeight: '1em' }}>
        {error}
      </div>
      <div role="status" aria-live="polite" style={{ marginTop: '4px', fontSize: '12px', color: 'var(--muted)' }}>
        {loading ? 'Traitement en cours…' : ''}
      </div>
    </section>
  )
}
