import { forwardToApi } from './_lib/apiProxy.js'

/**
 * `/privacy` → page publique de confidentialité servie par le backend.
 *
 * Elle est exigée par Meta (URL de politique de confidentialité) et vit sur
 * l'origine du backend ; le frontend publié la référence en relatif.
 */
export async function onRequest(context) {
  return forwardToApi(context, { pathname: '/privacy', search: '' })
}
