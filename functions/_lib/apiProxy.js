/**
 * Proxy same-origin des routes servies par le backend FastAPI.
 *
 * Le frontend publié sur Cloudflare Pages n'appelle jamais directement l'URL du
 * backend : `VITE_API_BASE_URL` reste vide en production et les requêtes
 * partent vers `/api/*` (et `/privacy`) sur la même origine. L'origine réelle
 * du backend n'est donc stockée qu'ici, dans la variable d'environnement
 * `API_ORIGIN` du projet Pages.
 *
 * Ce fichier commence par `_` : Cloudflare Pages ne l'expose pas comme route.
 */

// `API_ORIGIN` est obligatoire : jamais de repli vers un backend de production.
// Un environnement preview/staging ne doit pas pouvoir atteindre la prod par oubli.
const FALLBACK_API_ORIGIN = ''

// En-têtes propres à Cloudflare, retirés pour que le backend ne voie que ce que
// ce proxy décide de transmettre.
const STRIPPED_HEADERS = [
  'host',
  'cf-connecting-ip',
  'cf-ipcountry',
  'cf-ray',
  'cf-visitor',
  'x-forwarded-proto',
  'x-real-ip',
  'x-forwarded-for',
  'x-bizsense-proxy-secret',
]

// IPv4 ou IPv6 simple : refuse tout ce qui pourrait injecter un autre en-tête.
const IP_PATTERN = /^[0-9a-fA-F:.]{3,45}$/

export function resolveApiOrigin(env) {
  const origin = String(env?.API_ORIGIN || FALLBACK_API_ORIGIN || '').trim().replace(/\/+$/, '')
  if (!origin) {
    throw new Error('API_ORIGIN is required for the API proxy')
  }
  return origin
}

export async function forwardToApi(context, { pathname, search = '' } = {}) {
  const origin = resolveApiOrigin(context.env)
  const incoming = new URL(context.request.url)
  const target = `${origin}${pathname || incoming.pathname}${search || incoming.search}`

  const headers = new Headers(context.request.headers)
  for (const name of STRIPPED_HEADERS) headers.delete(name)

  // Le backend indexe ses limites et ses journaux d'audit sur l'IP cliente.
  // Sans cette ligne, il ne verrait que les IP de l'edge Cloudflare : toutes les
  // actions d'audit seraient attribuées à quelques adresses de proxy.
  // `CF-Connecting-IP` est posé par Cloudflare (une valeur envoyée par le client
  // est écrasée) ; la valeur d'origine est lue avant d'être retirée.
  const clientIp = (context.request.headers.get('cf-connecting-ip') || '').trim()
  if (IP_PATTERN.test(clientIp)) headers.set('x-forwarded-for', clientIp)

  // Preuve que l'appel vient bien de cette Function et non d'un client
  // joignant directement l'URL Render. Le backend refuse tout appel direct en
  // production ; la valeur ne doit jamais être exposée au navigateur.
  const proxySecret = String(context.env?.PROXY_SHARED_SECRET || '').trim()
  if (proxySecret) headers.set('x-bizsense-proxy-secret', proxySecret)

  const init = {
    method: context.request.method,
    headers,
    redirect: 'manual',
  }
  if (context.request.method !== 'GET' && context.request.method !== 'HEAD') {
    init.body = await context.request.arrayBuffer()
  }

  const response = await fetch(target, init)
  // Aucune donnée financière ou personnelle ne doit être mise en cache par
  // l'edge ni par le navigateur, même si le backend l'oubliait.
  const proxied = new Response(response.body, response)
  proxied.headers.set('Cache-Control', 'no-store, no-cache, must-revalidate, private')
  return proxied
}
