import { Icon } from '../Icon.jsx'

/** Barre d'enregistrement : bouton principal, indication et niveau du micro. */
export function VoiceComposer({
  isRecording,
  busy,
  isRequesting,
  supported,
  level,
  hint,
  onStart,
  onStop,
}) {
  const disabled = !supported || busy || isRequesting

  return (
    <footer className="voice-room__composer">
      <button
        type="button"
        className={`voice-orb${isRecording ? ' is-live' : ''}${busy ? ' is-busy' : ''}`}
        onClick={isRecording ? onStop : onStart}
        disabled={disabled}
        aria-label={isRecording ? 'Arrêter l’enregistrement' : 'Commencer l’enregistrement'}
        aria-disabled={disabled}
      >
        <Icon name={isRecording ? 'stop' : 'mic'} size={18} />
      </button>
      <div className="voice-room__hint">
        <strong>{isRecording ? 'Arrêter' : busy ? 'Traitement…' : 'Parler'}</strong>
        <span>{hint}</span>
      </div>
      <div
        className={`voice-wave${isRecording ? ' is-live' : ''}${
          isRecording && level >= 0.015 ? ' is-speaking' : ''
        }`}
        aria-hidden="true"
      >
        {Array.from({ length: 12 }).map((_, index) => (
          <span
            key={index}
            style={
              isRecording
                ? { height: `${Math.max(4, Math.round(4 + level * 22 + (index % 4) * 2))}px` }
                : undefined
            }
          />
        ))}
      </div>
    </footer>
  )
}
