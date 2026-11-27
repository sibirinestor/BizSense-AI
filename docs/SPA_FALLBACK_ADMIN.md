# Fallback SPA des routes du back-office

## Constat

Le frontend est une application monopage : le routeur du back-office utilise l’API
History (`window.history.pushState`, `popstate` dans
`src/admin/router/adminRouter.jsx`) et le tableau de bord marchand fait de même.
Une URL comme `/espace-pilotage/dashboard` ou `/espace-pilotage/merchants/<id>`
**n’existe pas comme fichier** dans `dist/` : sans réécriture côté hébergeur, un
accès direct ou un rafraîchissement renvoie 404 et le routeur n’est jamais exécuté.

La base est configurable au build (`VITE_ADMIN_BASE_PATH`, défaut
`/espace-pilotage`) ; les tableaux ci-dessous utilisent la valeur par défaut.

Vérifications effectuées en local sur le build de production
(`npm run build` puis `npx vite preview`) :

| Requête | Résultat |
| --- | --- |
| `GET /` | 200, landing |
| `GET /espace-pilotage/login` | 200, écran de connexion |
| `GET /espace-pilotage/dashboard` (sans session) | index.html servi, redirection client vers `/espace-pilotage/login?next=…` |
| `GET /espace-pilotage/inconnu` | index.html servi, redirection client vers `/espace-pilotage/login?next=…` |
| `GET /conditions.html` | 200, page statique |
| `GET /media/hero-commercant.jpg` | 200, fichier statique |

Côté backend, `backend/app/main.py` ne monte **aucun** `StaticFiles` ni
`FileResponse` : le serveur d’API n’a jamais servi le frontend et ne doit pas
être utilisé comme fallback. La réécriture concerne uniquement l’hébergement
statique du dossier `dist/`.

## Configuration de l’hébergement

La règle doit toujours être une **réécriture** (URL conservée, statut 200) et
jamais une redirection 301/302, sinon le routeur perd la route demandée. Elle
doit aussi s’appliquer **en dernier**, après les fichiers réels, pour ne pas
renvoyer `index.html` à la place d’un `assets/*.js` manquant.

### Cloudflare Pages (hébergement actuel)

Pages sert automatiquement `index.html` pour tout chemin qui ne correspond pas à
un fichier statique, **tant qu’aucun `404.html` n’existe à la racine du dossier
publié**. Aucune règle supplémentaire n’est donc nécessaire aujourd’hui.

Points de vigilance :

- `functions/api/[[path]].js` intercepte `/api/*` et `functions/privacy.js`
  intercepte `/privacy` (proxy vers `API_ORIGIN`) ; les règles de `_redirects` ne
  s’appliquent jamais aux requêtes traitées par une Function ;
- si un `public/404.html` est ajouté un jour, le mode SPA par défaut est désactivé
  et les routes du back-office renvoient 404. Il faudra alors ajouter
  `public/_redirects` avec, en dernière ligne :

  ```text
  /*      /index.html                                       200
  ```

- `conditions.html` est servi sur `/conditions` (Pages redirige les URL `.html`
  vers leur version sans extension) ; le lien `/conditions.html` de
  `siteConfig.js` continue de fonctionner via cette redirection 308.

Le site statique Render `bizsense-web` a été retiré de `render.yaml` : il faisait
doublon avec Cloudflare Pages (deux builds, deux origines CORS, deux caches).

### nginx

```nginx
server {
    root /var/www/bizsense/dist;
    index index.html;

    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }

    location / {
        try_files $uri $uri/ /index.html;
    }
}
```

### Caddy

```caddy
example.com {
    root * /var/www/bizsense/dist
    encode gzip
    reverse_proxy /api/* 127.0.0.1:8000
    try_files {path} /index.html
    file_server
}
```

## Contrôle après déploiement

Sur l’URL publique du site :

```bash
BASE=https://bizsense-ai.pages.dev
curl -s -o /dev/null -w '%{http_code}\n' $BASE/espace-pilotage/login      # 200
curl -s -o /dev/null -w '%{http_code}\n' $BASE/espace-pilotage/dashboard  # 200 (index.html)
```

Puis, dans un navigateur : ouvrir directement `/espace-pilotage/dashboard`,
rafraîchir, puis naviguer vers `/espace-pilotage/merchants`,
`/espace-pilotage/transactions`, `/espace-pilotage/roles`,
`/espace-pilotage/settings` et revenir en arrière — aucune 404 ne doit apparaître.
