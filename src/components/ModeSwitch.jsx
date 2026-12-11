import { Icon } from './Icon.jsx'
import { useRouter } from '../lib/router.jsx'
import { MODE_CLASSIC, MODE_VOICE, VOICE_PATH, readLastClassicPath } from '../lib/interfaceMode.js'

/**
 * Sélecteur de mode d'interface : « Classique » (tableau de bord) ou
 * « Vocal » (assistant). Les deux entrées pointent vers de vraies routes :
 * le mode classique ramène à la dernière page consultée, le mode vocal ouvre
 * l'assistant. Aucune déconnexion, aucune requête métier : seule la route
 * change.
 */
export function ModeSwitch({ value = MODE_CLASSIC, className = '' }) {
  const { navigate } = useRouter()

  return (
    <div className={`mode-switch ${className}`.trim()} role="group" aria-label="Mode d’interface">
      <button
        type="button"
        className={`mode-switch__btn${value === MODE_CLASSIC ? ' is-active' : ''}`}
        aria-pressed={value === MODE_CLASSIC}
        onClick={() => navigate(readLastClassicPath())}
      >
        <Icon name="overview" size={15} />
        <span>Classique</span>
      </button>
      <button
        type="button"
        className={`mode-switch__btn${value === MODE_VOICE ? ' is-active' : ''}`}
        aria-pressed={value === MODE_VOICE}
        onClick={() => navigate(VOICE_PATH)}
      >
        <Icon name="mic" size={15} />
        <span>Vocal</span>
      </button>
    </div>
  )
}
