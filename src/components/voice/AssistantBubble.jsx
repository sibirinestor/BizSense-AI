/**
 * Bulle de réponse de l'assistant, partagée par l'accueil, les tours et le
 * repli texte du mode vocal.
 */
export function AssistantBubble({ text, meta = null, className = 'voice-turn__assistant' }) {
  return (
    <div className={className}>
      <span className="voice-bubble__avatar" aria-hidden="true">
        b.
      </span>
      <div className="voice-bubble__body">
        <span className="voice-bubble__author">BizSense AI</span>
        <p>{text}</p>
        {meta}
      </div>
    </div>
  )
}
