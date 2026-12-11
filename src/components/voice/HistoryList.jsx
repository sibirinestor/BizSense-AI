import { Icon } from '../Icon.jsx'
import { channelLabel, formatStamp } from '../../lib/voiceFormat.js'

/** Liste des conversations enregistrées, cliquables pour ouvrir le détail. */
export function HistoryList({ items, onOpen }) {
  if (!items?.length) {
    return <p className="voice-history-card__empty">Aucune conversation enregistrée.</p>
  }
  return items.map((item) => (
    <button
      type="button"
      key={item.id}
      className="voice-history__item"
      onClick={() => onOpen(item.id)}
    >
      <span className="voice-history__item-icon" aria-hidden="true">
        <Icon name="chat" size={16} />
      </span>
      <div>
        <strong>{channelLabel(item.channel)}</strong>
        <span>{formatStamp(item.created_at || item.updated_at)}</span>
      </div>
      <Icon name="arrowRight" size={15} />
    </button>
  ))
}
