# Cloudflare Pages — frontend, proxy API et futur domaine

Le frontend BizSense AI est publié sur **Cloudflare Pages**, projet `bizsense-ai`,
URL actuelle `https://bizsense-ai.pages.dev`. Le backend reste sur Render. Aucune
migration vers Vercel ou un site statique Render n'est prévue.

## 1. Réglages du projet Pages

| Réglage | Valeur |
| --- | --- |
| Framework preset | *None* (Vite détecté) |
| Build command | `npm ci && npm run build` |
| Build output directory | `dist` |
| Root directory | *(racine du dépôt)* |
| Node version | 20 ou 22 (`.nvmrc` absent : la valeur par défaut de Pages convient) |
| Variables de build | `VITE_API_BASE_URL` **vide**, `VITE_ADMIN_BASE_PATH=/espace-pilotage` |
| Variables runtime (Functions) | `API_ORIGIN=https://<service>.onrender.com` |

`VITE_*` est inliné dans le bundle : ces valeurs sont publiques. `API_ORIGIN` n'est
lue que par les Functions, côté serveur Cloudflare.

## 2. Proxy API (`functions/`)

| Fichier | Route | Rôle |
| --- | --- | --- |
| `functions/api/[[path]].js` | `/api/*` | Relaie vers `${API_ORIGIN}/api/*`. |
| `functions/privacy.js` | `/privacy` | Relaie la politique de confidentialité servie par le backend (URL exigée par Meta). |
| `functions/_lib/apiProxy.js` | *(non routé)* | Logique commune : origine, en-têtes retirés, `Cache-Control: no-store`. |

Le proxy supprime tous les en-têtes d'adressage envoyés par le client (`host`,
`cf-connecting-ip`, `cf-ray`, `cf-visitor`, `x-forwarded-proto`, `x-real-ip`,
`x-forwarded-for`) puis en reconstruit un seul : `X-Forwarded-For` reçoit la valeur
de `CF-Connecting-IP`, posée par Cloudflare (une valeur envoyée par le client est
écrasée). Sans cela, Render ne verrait que les IP de l'edge Cloudflare : les
limites par IP et le champ `ip_address` des journaux d'audit seraient inutiles.
La valeur est validée par une expression régulière IPv4/IPv6 avant d'être posée,
car une valeur contenant une virgule ou un saut de ligne pourrait injecter un
en-tête.

Contrepartie documentée : l'URL `*.onrender.com` reste joignable directement, donc
un appel qui contourne Cloudflare peut forger cet en-tête. Les limites sensibles
sont pour cette raison aussi indexées sur le compte, et une restriction à
l'origine Cloudflare (Tunnel, ou liste d'IP autorisées) est l'évolution recommandée.

Toutes les réponses proxifiées reçoivent `Cache-Control: no-store`, en plus de
l'en-tête posé par le backend : aucune donnée financière ne doit être stockée dans
un cache partagé.

Conséquence : le navigateur n'appelle **jamais** directement le backend. CORS reste
nécessaire pour les appels hors proxy (tests, outils), mais le parcours normal est
same-origin.

## 3. En-têtes et cache (`public/_headers`)

Copié dans `dist/` par Vite, donc appliqué par Pages :

- `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `X-Frame-Options: DENY`,
  `Permissions-Policy`, HSTS ;
- `Content-Security-Policy` restrictive : `connect-src 'self'` (proxy same-origin),
  `style-src` autorise Google Fonts et les styles inline (attributs `style` de React) ;
- `/espace-pilotage/*` : `Cache-Control: no-store` et `X-Robots-Tag: noindex` ;
- `/api/*` : `Cache-Control: no-store` (ceinture et bretelles) ;
- `/assets/*` : cache long et immuable (noms de fichiers hachés).

Si l'API est un jour appelée sur une origine absolue, ajouter cette origine à
`connect-src`, sinon le navigateur bloquera les requêtes.

## 4. Réécriture SPA

Pages sert `index.html` pour tout chemin sans fichier correspondant, tant qu'aucun
`404.html` n'existe. `/espace-pilotage/login` et les fiches commerçant fonctionnent
donc au rafraîchissement direct. Ne pas ajouter de `404.html` sans ajouter en même
temps `public/_redirects` (voir [`SPA_FALLBACK_ADMIN.md`](SPA_FALLBACK_ADMIN.md)).

## 5. Ce que Cloudflare ne protège pas aujourd'hui

`bizsense-ai.pages.dev` est un domaine fourni par Cloudflare : la zone DNS
`pages.dev` n'appartient pas au projet. En conséquence :

- **aucune règle WAF personnalisée** ne s'applique à ce hostname ;
- les règles de rate limiting, de pare-feu géré et de bot management ne sont pas
  configurables pour ce projet tant qu'aucune zone ne lui appartient ;
- la protection DDoS de Cloudflare reste active (elle fait partie du service Pages),
  ainsi que le TLS et le HTTP/2/3.

Le tableau de bord Pages expose en revanche des **contrôles d'accès aux déploiements
de préversion** (Cloudflare Access) : à activer si les préversions contiennent des
données de démonstration.

## 6. Migration vers un domaine personnalisé (à faire le jour de l'achat)

Architecture cible :

| Hostname | Cible | Notes |
| --- | --- | --- |
| `app.<domaine>` | Cloudflare Pages (`bizsense-ai`) | hostname personnalisé du projet existant |
| `api.<domaine>` | Render (`bizsense-backend`) | hostname personnalisé Render, certificat géré |
| `pilotage.<domaine>` | Cloudflare Pages (même projet) | optionnel ; seulement si une séparation par hostname est réellement utile |

`pilotage.<domaine>` n'apporterait pas de sécurité supplémentaire (la protection est
côté backend). Ne le créer que si l'équipe veut une URL d'administration distincte
pour l'usage quotidien.

Étapes :

1. **Acheter le domaine** auprès du registrar (aucun achat n'est fait à ce stade).
2. **Créer la zone** dans Cloudflare et remplacer les serveurs DNS chez le registrar
   par ceux fournis par Cloudflare.
3. **Vérifier la zone** : statut *Active*, enregistrements NS propagés.
4. **Rattacher le frontend** : Pages → projet `bizsense-ai` → *Custom domains* →
   `app.<domaine>`. Cloudflare crée l'enregistrement CNAME et le certificat.
5. **Rattacher le backend** : Render → service `bizsense-backend` → *Settings* →
   *Custom Domains* → `api.<domaine>` ; créer le CNAME demandé, en **proxy désactivé
   (DNS only)** si Render gère lui-même le certificat, sinon vérifier que le mode
   proxy ne casse pas la validation ACME.
6. **Mettre à jour les variables** : `API_ORIGIN` (Pages) et `CORS_ORIGINS` +
   `FRONTEND_APP_URL` (Render) vers les nouveaux hostnames, puis redéployer.
7. **Activer le proxy Cloudflare** sur `app.<domaine>` et vérifier HTTPS, HSTS,
   redirection HTTP→HTTPS, absence de contenu mixte.
8. **Activer les règles de sécurité** de la zone : WAF managé, rate limiting sur
   `/api/auth/*` et `/api/auth/otp/*`, *Bot Fight Mode* si pertinent, protection
   DDoS (automatique).
9. **Vérifier le cache** : aucune règle de cache ne doit couvrir `/api/*` ; garder le
   cache uniquement sur `/assets/*`.
10. **Tester tous les parcours** puis **conserver le retour arrière** : les hostnames
    `*.pages.dev` et `*.onrender.com` restent actifs pendant la bascule, et les
    variables peuvent être remises à leurs anciennes valeurs en un redéploiement.

Points de vigilance :

- ne pas activer le proxy Cloudflare sur `api.<domaine>` sans vérifier la
  compatibilité avec Render (validation du certificat, en-têtes `X-Forwarded-*`) ;
- ne jamais mettre en cache `/api/*` ni `/privacy` ;
- ne pas annoncer un WAF actif avant de l'avoir configuré **et** vérifié sur la zone.

## 7. Contrôles après déploiement

```bash
BASE=https://bizsense-ai.pages.dev
curl -s -o /dev/null -w '%{http_code}\n' $BASE/                              # 200
curl -s -o /dev/null -w '%{http_code}\n' $BASE/espace-pilotage/login         # 200 (index.html)
curl -s -o /dev/null -w '%{http_code}\n' $BASE/espace-pilotage/dashboard     # 200 (index.html)
curl -s -D- -o /dev/null $BASE/api/auth/me | grep -i 'cache-control'         # no-store
curl -s $BASE/api/../health >/dev/null 2>&1 || true
curl -s -o /dev/null -w '%{http_code}\n' $BASE/privacy                       # 200
```

Puis dans un navigateur : rafraîchir `/espace-pilotage/dashboard`, naviguer vers
`/espace-pilotage/merchants`, revenir en arrière, vérifier qu'aucune 404
n'apparaît et que la console ne signale ni erreur CSP ni contenu mixte.
