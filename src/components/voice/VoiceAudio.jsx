import { useCallback, useRef, useState } from 'react'
import { formatClock } from '../../lib/voiceFormat.js'

/**
 * Lecteur d'un tour vocal.
 *
 * Chrome ne renseigne pas la durée d'un WebM produit par `MediaRecorder` : le
 * lecteur affiche « 0:00 » alors que l'audio contient bien la voix. On force
 * le calcul de la durée en cherchant au-delà de la fin, puis on affiche la
 * durée réellement mesurée à côté du lecteur.
 */
export function VoiceAudio({ src, durationMs }) {
  const audioRef = useRef(null)
  const [measuredMs, setMeasuredMs] = useState(
    Number.isFinite(durationMs) && durationMs > 0 ? durationMs : null,
  )

  const syncDuration = useCallback(() => {
    const el = audioRef.current
    if (!el) return
    const seconds = el.duration
    if (Number.isFinite(seconds) && seconds > 0) {
      setMeasuredMs(seconds * 1000)
      // Le saut utilisé pour forcer la durée laisse la tête de lecture à la fin.
      if (el.currentTime > seconds) {
        try {
          el.currentTime = 0
        } catch {
          /* ignoré */
        }
      }
      return
    }
    // Durée inconnue (WebM sans métadonnée) : ce saut force le navigateur à la
    // calculer, puis `durationchange` rappelle cette fonction.
    try {
      el.currentTime = 1e101
    } catch {
      /* certains navigateurs refusent la valeur */
    }
  }, [])

  return (
    <div className="voice-turn__audio">
      <audio
        ref={audioRef}
        controls
        preload="metadata"
        src={src}
        onLoadedMetadata={syncDuration}
        onDurationChange={syncDuration}
        onTimeUpdate={syncDuration}
        aria-label="Réécouter votre enregistrement"
      />
      {measuredMs ? (
        <span className="voice-turn__duration">Durée · {formatClock(measuredMs)}</span>
      ) : (
        <span className="voice-turn__duration">Durée · inconnue</span>
      )}
    </div>
  )
}
