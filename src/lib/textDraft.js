/**
 * Clé d'idempotence d'un brouillon de message texte (assistant web).
 *
 * Règle (L6-5) : un seul brouillon = une seule clé. La clé est créée au
 * premier envoi du brouillon courant et conservée tant que le texte envoyé
 * est le même (réessai après perte de réponse inclus). Elle n'est tournée
 * qu'après un succès (`rotateDraft`) ou lorsqu'un texte différent est envoyé
 * — c'est alors un nouveau brouillon, donc une nouvelle clé.
 *
 * Fonctions pures : l'état vit dans un `useRef` côté composant, la fabrique
 * de clé est injectée pour rester testable sans DOM ni réseau.
 */

export function normalizeDraftText(text) {
  return String(text ?? '').trim()
}

/**
 * Renvoie le brouillon actif pour `text` :
 * - même texte normalisé que le brouillon courant → même clé (réessai sûr) ;
 * - sinon nouveau brouillon avec une clé fraîche.
 */
export function resolveDraftKey(current, text, makeKey) {
  const normalized = normalizeDraftText(text)
  if (current && current.key && current.text === normalized) return current
  return { text: normalized, key: makeKey() }
}

/** Après un envoi réussi : le prochain message est un nouveau brouillon. */
export function rotateDraft() {
  return null
}
