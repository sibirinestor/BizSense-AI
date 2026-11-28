/**
 * Lien d'accès personnel reçu sur WhatsApp (`#acces=<jeton>`).
 *
 * Le fragment n'est jamais envoyé au serveur ni dans l'en-tête `Referer`. Toute
 * la lecture/nettoyage vit ici, en JS pur, pour rester testable avec
 * `node --test` sans DOM ni JSX.
 *
 * Règle de sécurité : le fragment n'est retiré qu'après une réponse serveur
 * définitive. Une erreur réseau ne doit pas faire perdre le seul lien reçu, mais
 * aucun rejeu automatique n'est déclenché : un lien consommé reste consommé.
 */

const ACCESS_PREFIX = 'acces='

/** Extrait le jeton du fragment, ou `''` s'il n'y en a pas. */
export function readAccessToken(win = typeof window === 'undefined' ? null : window) {
  if (!win) return ''
  const hash = String(win.location?.hash || '').replace(/^#/, '')
  if (!hash.startsWith(ACCESS_PREFIX)) return ''
  const raw = hash.slice(ACCESS_PREFIX.length)
  if (!raw) return ''
  try {
    return decodeURIComponent(raw) || ''
  } catch {
    return ''
  }
}

/** Indique si l'URL courante porte encore un lien d'accès. */
export function hasAccessFragment(win = typeof window === 'undefined' ? null : window) {
  if (!win) return false
  return String(win.location?.hash || '').replace(/^#/, '').startsWith(ACCESS_PREFIX)
}

/**
 * Retire le fragment de l'URL sans rechargement.
 *
 * ``replacement`` permet de garder la vue courante (par exemple `connexion`
 * sur l'écran d'authentification).
 *
 * Si l'historique est indisponible, le fragment reste en place : il n'est
 * jamais transmis au serveur, et l'utilisateur peut réessayer.
 */
export function clearAccessFragment(
  win = typeof window === 'undefined' ? null : window,
  replacement = '',
) {
  if (!win) return false
  if (!hasAccessFragment(win)) return false
  try {
    const target = `${win.location.pathname}${win.location.search}`
    win.history.replaceState(null, '', replacement ? `${target}#${replacement}` : target)
    return true
  } catch {
    return false
  }
}

/**
 * Une réponse serveur est-elle définitive au point d'oublier le jeton ?
 *
 * - 4xx (hors 429) : le lien est invalide, expiré ou déjà consommé.
 * - 429 : limiteur, nouvelle tentative légitime plus tard.
 * - 5xx / réseau (`status` absent ou 0) : incident passager, on garde le lien.
 */
export function isDefinitiveAccessFailure(status) {
  if (typeof status !== 'number') return false
  return status >= 400 && status < 500 && status !== 429
}
