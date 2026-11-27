import { forwardToApi } from '../_lib/apiProxy.js'

/**
 * `/api/*` → backend FastAPI (`API_ORIGIN`).
 *
 * Toute la logique (origine, en-têtes retirés, cache) est dans `_lib/apiProxy.js`
 * afin de rester identique pour les autres routes proxifiées.
 */
export async function onRequest(context) {
  return forwardToApi(context)
}
