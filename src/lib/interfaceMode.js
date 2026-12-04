/**
 * Mode d'interface : « classique » (tableau de bord) ou « vocal » (assistant).
 *
 * Le mode ne change que l'écran affiché. Il n'est jamais transmis au backend
 * et ne touche à aucune donnée métier : le commerce, la session et les
 * permissions restent identiques dans les deux modes.
 *
 * Le choix est mémorisé par appareil, comme le mode aperçu/réel existant
 * (`bizsense.mode`), afin qu'un rechargement de page retrouve le bon écran
 * sans créer de préférence serveur supplémentaire.
 *
 * Le premier lancement ouvre le mode vocal : c'est l'expérience principale
 * pour un commerçant. Le mode classique reste mémorisé dès qu'il est choisi.
 */

export const VOICE_PATH = '/assistant'

export const INTERFACE_MODE_STORAGE_KEY = 'bizsense.interface-mode.v1'
export const LAST_CLASSIC_PATH_STORAGE_KEY = 'bizsense.classic-path.v1'

export const MODE_CLASSIC = 'classic'
export const MODE_VOICE = 'voice'

function storage() {
  try {
    if (typeof localStorage === 'undefined' || !localStorage) return null
    return localStorage
  } catch {
    // Navigation privée ou stockage désactivé : l'application reste utilisable.
    return null
  }
}

/** Mode correspondant à une route : seule `/assistant` ouvre le mode vocal. */
export function modeForPath(path) {
  return path === VOICE_PATH ? MODE_VOICE : MODE_CLASSIC
}

export function isVoicePath(path) {
  return path === VOICE_PATH
}

export function readPreferredMode() {
  const store = storage()
  if (!store) return MODE_VOICE
  try {
    return store.getItem(INTERFACE_MODE_STORAGE_KEY) === MODE_CLASSIC
      ? MODE_CLASSIC
      : MODE_VOICE
  } catch {
    return MODE_VOICE
  }
}

export function writePreferredMode(mode) {
  const store = storage()
  if (!store) return
  try {
    store.setItem(INTERFACE_MODE_STORAGE_KEY, mode === MODE_CLASSIC ? MODE_CLASSIC : MODE_VOICE)
  } catch {
    /* stockage indisponible : le mode reste celui de la route courante */
  }
}

/**
 * Dernière route du mode classique, pour que « Quitter le mode vocal » ramène
 * l'utilisateur là où il travaillait au lieu de le renvoyer systématiquement
 * à l'accueil.
 */
export function readLastClassicPath() {
  const store = storage()
  if (!store) return '/'
  try {
    const value = store.getItem(LAST_CLASSIC_PATH_STORAGE_KEY)
    if (!value || value === VOICE_PATH || !value.startsWith('/')) return '/'
    return value
  } catch {
    return '/'
  }
}

export function writeLastClassicPath(path) {
  if (!path || path === VOICE_PATH || !path.startsWith('/')) return
  const store = storage()
  if (!store) return
  try {
    store.setItem(LAST_CLASSIC_PATH_STORAGE_KEY, path)
  } catch {
    /* stockage indisponible */
  }
}

/** Écran d'entrée quand l'URL ne précise aucune route. */
export function defaultEntryPath() {
  return readPreferredMode() === MODE_VOICE ? VOICE_PATH : '/'
}
