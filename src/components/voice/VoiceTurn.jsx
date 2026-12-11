import { Icon } from '../Icon.jsx'
import { AssistantBubble } from './AssistantBubble.jsx'
import { VoiceAudio } from './VoiceAudio.jsx'
import { formatStamp } from '../../lib/voiceFormat.js'

/**
 * Un échange vocal : transcription, audio original, puis réponses texte de
 * l'assistant. La réécoute n'apparaît que si le navigateur expose une voix.
 */
export function VoiceTurn({ turn, canReplay, onSpeak }) {
  const assistantMessages = Array.isArray(turn.messages)
    ? turn.messages.filter((message) => message.direction === 'outbound' && message.body_text)
    : []

  return (
    <div className="voice-turn">
      {turn.transcript ? (
        <p className="voice-turn__user" aria-label="Votre message transcrit">
          <span className="voice-turn__user-label">Vous · Transcription vocale</span>
          {turn.transcript}
        </p>
      ) : (
        <p className="voice-turn__user voice-turn__user--empty" role="status">
          Transcription indisponible
        </p>
      )}
      {turn.audioUrl ? <VoiceAudio src={turn.audioUrl} durationMs={turn.durationMs} /> : null}
      {assistantMessages.length
        ? assistantMessages.map((message) => (
            <AssistantBubble
              key={message.id}
              text={message.body_text}
              meta={
                <div className="voice-turn__meta">
                  <span>{formatStamp(message.created_at || turn.at)}</span>
                  {canReplay ? (
                    <button
                      type="button"
                      className="voice-turn__replay"
                      onClick={() => onSpeak(message.body_text)}
                      aria-label="Écouter à nouveau cette réponse"
                    >
                      <Icon name="volume" size={13} />
                      Écouter
                    </button>
                  ) : null}
                </div>
              }
            />
          ))
        : turn.reply
          ? <AssistantBubble text={turn.reply} />
          : null}
    </div>
  )
}
