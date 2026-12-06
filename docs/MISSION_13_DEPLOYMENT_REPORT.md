# Mission 13 — Déploiement en ligne du bot WhatsApp Baileys (rapport)

**Date :** 2026-12-05  
**Branche :** `feature/whatsapp-baileys-integration` (non commitée / modifs locales présentes).  
**Contrainte absolue :** aucun déploiement effectué, aucun commit/push, aucun secret divulgué, aucune base prod utilisée, aucun service payant souscrit, aucun appel IA payant.

---

## Phase 1 — Audit technique

### 1.1 Référentiel Git (constaté)
- `git status` : modifications en cours (Mission 10/11/12), fichiers non suivis (docs Mission 11/12, modules `conversation_context.py`, `intent_classifier.py`, `whatsapp_proactive_engine.py`, tests Mission 11).
- `git log --oneline -5` : commits récents incluent `feat(whatsapp): add Baileys gateway with pairing-code login and robust reconnection`, `chore: add Render Free blueprint for WhatsApp Baileys test stack`, `fix: remove invalid fromService url property in blueprint`.
- Aucun `render.yaml` à la racine principal dans la liste fournie ; fichiers présents : `render.whatsapp-test.yaml`, `render.yaml` (inspecté partiellement), `docker-compose.yml`, `backend/Dockerfile`, `services/whatsapp-gateway/Dockerfile`.

### 1.2 Backend FastAPI — route interne WhatsApp
- **Route :** `POST /api/internal/whatsapp/turn` (router `app.api.routes.internal_whatsapp`, inclus dans `app/main.py`).
- **Exposition :** publique par chemin HTTP (sans middleware spécial bloquant hors prod dans ce routeur), mais protégée par :
  - `X-BizSense-Internal-Token` (HMAC `compare_digest`, longueur minimale 32). Rejet si absent/invalide → 401.
  - Refus si `BAILEYS_INTERNAL_TOKEN` identique à `PROXY_SHARED_SECRET` → 503 (anti-mauvaise configuration).
  - **Kill switch + env :** si `BAILEYS_INTERNAL_ENABLED` faux **ou** `APP_ENV` dans `{prod, production}` → **404**. En pratique, l’activation en “prod” est bloquée par cette logique (sécurité). Les déploiements de test doivent utiliser `APP_ENV=development` (ou `local/test`) selon le code.
  - Rate limit par IP (`SharedRateLimiter`, 60/min) + par expéditeur (`baileys_rate_limit_per_minute`, défaut 30/min). 429 si dépassé, 503 si backend rate-limit indisponible.
  - Validation stricte JSON (taille max 16 Ko, `Content-Type` application/json), schéma Pydantic strict (`extra=forbid`), numéro E.164, id message 8–128 chars alphanum/`._:-`, texte non vide ≤ 4000.
  - Mapping serveur `BAILEYS_DEMO_MAPPINGS_JSON` : lie `from_number` (sans `+`) à `{user_id, business_id}` après validation (utilisateur actif/vérifié, business appartient).  
    - Si pas de mapping pour le numéro : **pas de rejet** — le flux passe en onboarding WhatsApp-first (conversation créée par le processeur) avec `authenticated_user=None`, `conversation=None` au départ (création gérée ensuite). Comportement observé dans le code : « un expéditeur non mappé n'est pas rejeté ».  
    - **Wildcard `*`** : autorisé **uniquement si `APP_ENV` ∈ {dev, development, local, test, testing}**. Hors ces environnements, le wildcard est ignoré → tout numéro non listé suit le chemin onboarding ou échec selon contexte. C’est cohérent avec la correction documentée (Mission 10).
- **Isolation / verrouillage :** `conversation_serialized` par clé `baileys:<business_id|onboarding>:<sender>`. Traitement via `process_inbound_message` (même pipeline métier Web/WhatsApp simulé) avec `channel="baileys_demo"`.
- **Réponses :** collectées par `CollectorProvider` (messages texte + interactifs) → JSON `{ messages, duplicate }`.

**Constats de risque / points d’attention**
- `APP_ENV=production` rend la route **404** (par conception actuelle). Pour un pilote en ligne, il faut donc un **environnement de test dédié** (ex. `APP_ENV=development` ou `staging` selon conventions du projet) avec base de données de test isolée. Ne pas exposer ce mode à des données réelles sensibles.
- `BAILEYS_DEMO_MAPPINGS_JSON` en JSON dans les variables d’environnement : pratique fragile, sensible aux erreurs de quoting. Préférer un mapping explicite par numéros test quand possible.
- La route ne vérifie pas que l’appel vient du gateway Baileys (sauf token) — toute machine connaissant le token + l’URL peut appeler l’API (nécessite token fort, transport HTTPS, restriction réseau si possible).

### 1.3 Gateway WhatsApp (Node.js, Baileys)
- **Entrée :** `services/whatsapp-gateway/src/index.ts` — serveur HTTP sur `PORT` (défaut 3000), endpoints `GET /health|/healthz|/` renvoient `{ ok, linked, pairingPhone }`.
- **Config :** `loadConfig()` exige `FASTAPI_INTERNAL_TOKEN` (≥32), `FASTAPI_INTERNAL_URL` (HTTPS hors localhost), `WHATSAPP_ALLOWED_NUMBERS` E.164 si `WHATSAPP_ALLOW_ALL_NUMBERS` n’est pas true, `WHATSAPP_SESSION_PATH` (par défaut `~/.local/share/bizsense-whatsapp/session`), flags `WHATSAPP_GATEWAY_ENABLED`, `WHATSAPP_QR_DISPLAY_ENABLED`, `WHATSAPP_PAIRING_PHONE`, `WHATSAPP_ALLOW_ALL_NUMBERS`.
- **Sécurité session :** `prepareSessionDirectory` refuse un chemin sous la racine du repo, impose mode 700, fichiers 600, aucun symlink ; `umask 0o077`.
- **Connexion Baileys :** `@whiskeysockets/baileys`, `useMultiFileAuthState(sessionPath)`, reconnexion exponentielle (1s → 30s), déconnexion si `loggedOut`. Pairing code si configuré ; QR affichable en TTY ou fichiers debug optionnels.
- **Flux :** `message-handler.ts` filtre les messages entrants via `allowedPrivateTextMessage` (nombres autorisés ou allow-all) ; envoie vers backend via `sendTurn` (`backend-client.ts`) puis renvoie les réponses (`sendBaileysReply`).
- **En cas d’échec backend :** log sans contenu sensible ; message de repli générique envoyé à l’utilisateur.

### 1.4 Persistance de session WhatsApp (important pour test en ligne)
- La session est stockée sur le **filesystem** du processus gateway (`WHATSAPP_SESSION_PATH`).
- Sur **Render Free Web Service** (et la plupart des PaaS gratuits éphémères), le disque est **éphémère** : redéploiement, redémarrage, ou éventuel déplacement de conteneur → **perte de session**, nécessitant un nouveau scan QR / pairing code. C’est documenté dans `render.whatsapp-test.yaml` (« Filesystem is ephemeral: WhatsApp session is lost on restart/redeploy -> re-pair »).
- **Conséquence pour un pilote réel :** ce n’est pas adapté à la stabilité long terme. Solutions possibles (hors scope gratuit immédiat) : disque persistant, stockage externe chiffré (complexe avec Baileys), ou hébergement sur une VM/VPS avec volume persistant.

### 1.5 Base de données PostgreSQL
- `render.whatsapp-test.yaml` définit un `bizsense-wa-test-db` (plan free, région Frankfurt) et injecte `DATABASE_URL` dans le backend test.
- Le backend utilise `DATABASE_URL` (et migrations au démarrage via `DB_AUTO_MIGRATE=true` dans le blueprint test).
- **Séparation des données :** isolation par `business_id` / mapping ; pas de partage de base prod. Pour “plusieurs testeurs”, il faut soit plusieurs mappings vers différents businesses, soit comprendre que le wildcard `*` (autorisé en dev/test) mappe tous les numéros vers le même couple `(user_id, business_id)` du mapping `*` — ce qui **n’isole pas** les commerçants entre eux. Risque critique pour un pilote : à éviter sauf commerce démo unique.

### 1.6 Authentification / limitation
- Interne : token partagé + validation stricte (pas de JWT côté gateway→backend pour cette route).
- Rate limiting en place (IP + sender).
- CORS backend : `CORS_ORIGINS=*` dans le blueprint test (pratique pour tests, à durcir pour tout usage au-delà du démo).
- Pas d’auth utilisateur WhatsApp côté Baileys au-delà du numéro autorisé / allow-all + mapping (le mapping fait foi côté serveur).

### 1.7 Éléments empêchant un déploiement “prêt pilote” en l’état (Phase 1)
1. **Session Baileys non persistante** sur Render Free → reconnexion manuelle fréquente.
2. **Route interne indisponible en production** (`APP_ENV=production` → 404) : il faut un env de test explicite, ce qui n’est pas “prod”.
3. **Wildcard `*`** dangereux si mal utilisé ; isolation multi-commerces impossible avec un seul mapping `*`.
4. **Pas de persistance garantie** du gateway (sleep Render Free, redémarrages) ; besoin d’uptime monitoring et discipline de re-pairing.
5. **Secrets** à gérer via Dashboard Render (pas dans Git). `render.whatsapp-test.yaml` utilise `generateValue` pour certains et `sync: false` pour `FASTAPI_INTERNAL_URL` côté gateway (à renseigner après déploiement backend).
6. **Aucun test E2E WhatsApp réel documenté** comme réussi (contraintes de la mission : ne pas déclarer opérationnel sans test réel).
7. **Coûts/fiabilité** : plans Free limités (sleep, DB 90 jours, pas de disque persistant).

---

## Phase 2 — Architecture de test en ligne (recommandée)

### 2.1 Vue d’ensemble (minimale, test)
- **Backend (FastAPI)** : service Docker sur Render (ex. `bizsense-backend-wa-test`, blueprint `render.whatsapp-test.yaml`). Base Postgres test (Render Free ou Neon test isolé). `APP_ENV=development` (ou équivalent autorisant `BAILEYS_INTERNAL_ENABLED`) avec `ALLOW_SIMULATED_PROVIDERS=true` si on veut pas d’IA payante ; les routes IA restent limitées par config (déjà le cas en test).
- **Gateway (Node/Baileys)** : service Docker Render (`bizsense-wa-gateway`) avec `FASTAPI_INTERNAL_URL=https://<backend-test>.onrender.com`, `FASTAPI_INTERNAL_TOKEN` synchronisé depuis le backend (`fromService` dans le blueprint). `WHATSAPP_GATEWAY_ENABLED=true`, session sur disque éphémère (connu). Healthcheck `GET /health` (défini dans le code).
- **Dashboard Web** : inchangé (`https://bizsense-ai.pages.dev`) pour consulter les données de la base de test **uniquement si** ce dashboard est configuré pour pointer vers l’API de test — **attention** : actuellement le frontend peut cibler d’autres origines ; toute confusion backend prod vs test est un risque. Recommandation : ne pas utiliser le dashboard prod pour valider les données de test sans vérification explicite de `VITE_API_URL` / proxy.

### 2.2 Contraintes du gateway (exigences)
- Processus persistent (service web Render) ; accepter le sleep Free (ralentit la première réponse après idle) et prévoir un ping externe (UptimeRobot) si test prolongé.
- Session WhatsApp : conserver dans `WHATSAPP_SESSION_PATH` (volume éphémère) → perte au redéploiement ; documenter la procédure de re-pairing.
- Reconnexion automatique (déjà implémentée, backoff jusqu’à 30s).
- Communication HTTPS vers backend ; ne jamais exposer `BAILEYS_INTERNAL_TOKEN` au client navigateur.
- Health : `GET /health` (JSON) — à surveiller.

### 2.3 Contraintes du backend (test)
- Base de données de test isolée (pas Neon/prod).
- Refus des requêtes internes non authentifiées (déjà fait).
- Mapping explicite par numéros autorisés (`BAILEYS_DEMO_MAPPINGS_JSON`) **sans wildcard `*`** pour un pilote multi-testeurs, ou un mapping `*` **unique** clairement documenté comme démo partagée (non isolée).
- Isolation des données par business (respectée si mappings distincts).
- Confirmation obligatoire avant écriture (respecté par le pipeline existant).

### 2.4 Sécurité (limites explicites)
- `CORS_ORIGINS=*` en test → à ne pas garder en contexte plus large.
- `BAILEYS_INTERNAL_ENABLED` doit rester désactivé en prod (404). En test, limiter l’accès réseau si possible (pas natif Render Free sans couche supplémentaire).
- Token interne ≥32 chars, transmis uniquement en en-tête serveur-à-serveur (gateway → backend).
- Pas de logs de contenu/message/token (déjà visé dans le code).

---

## Phase 3 — Déploiement (options et coût) — **aucune action effectuée**

### 3.1 Options d’hébergement (analyse)
| Option | Backend | Gateway | Avantages | Inconvénients | Coût estimé |
|---|---|---|---|---|---|
| **Render Free (blueprint existant)** | Web service Docker `bizsense-backend-wa-test` | Web service Docker `bizsense-wa-gateway` | Blueprint `render.whatsapp-test.yaml` déjà présent, CLI Render installé (`render v2.41.1`, connecté), même région FR | Sleep après inactivité, disque éphémère (session perdue), Postgres Free expire (90 j), moins stable pour démo continue | 0 $/mois (Free) + temps d’ops (re-pair) |
| **Render Starter / payant** | Starter | Starter (ou background worker adapté) | Moins de sleep, meilleure stabilité | Coût mensuel | Selon Render (ex. plusieurs $/mois par service) — **non autorisé sans approbation** |
| **VPS (Hetzner, etc.)** | Docker/systemd | Docker/systemd + volume persistant | Session persistante, contrôle, pas de sleep | Gestion OS, sécurité, mise à jour manuelle | ~4–6 €/mois (exemple) — hors gratuit |
| **Fly.io / Railway** | Variable | Variable | Souvent offre free tier limitée | Config différente, disque persistant parfois payant | À vérifier, potentiellement gratuit limité |

**Recommandation pour “plusieurs personnes testent avant Demo Day” (court terme) :** Render Free avec `render.whatsapp-test.yaml`, en assumant les limites (re-pairing, sleep). C’est la voie la plus proche de l’existant.

### 3.2 Ressources nécessaires (estimées)
- Backend : 1 web service Docker, 512 Mo RAM typique Free, CPU partagé.
- Gateway : 1 web service Docker (Node), mémoire légère sauf Baileys.
- Postgres : 1 instance Free Render (ou Neon test gratuit séparé).
- UptimeRobot (gratuit) pour ping du backend/gateway et réduire les sleeps si souhaité.

### 3.3 Variables d’environnement (liste sans valeurs)
**Backend (`bizsense-backend-wa-test`) — à définir via Dashboard Render :**
- `APP_ENV=development` (requis pour permettre `BAILEYS_INTERNAL_ENABLED` et le comportement test attendu ; ne pas mettre `production`).
- `ALLOW_SIMULATED_PROVIDERS=true`, `WHATSAPP_PROVIDER=simulated`, `FINANCIAL_ANALYSIS_PROVIDER=none`, `MESSAGE_UNDERSTANDING_PROVIDER=none`, `SALE_EXTRACTION_PROVIDER=simulated`, `TRANSCRIPTION_PROVIDER=none`, `EMAIL_PROVIDER=console`.
- `DB_AUTO_MIGRATE=true`, `FORWARDED_ALLOW_IPS=*` (test), `DEFAULT_TIMEZONE=Africa/Lome`, `DEFAULT_CURRENCY=XOF`, `MAX_REQUEST_BODY_BYTES=10000000`.
- `BAILEYS_INTERNAL_ENABLED=true`, `BAILEYS_INTERNAL_TOKEN` (généré), `BAILEYS_DEMO_MAPPINGS_JSON` (JSON mappant numéros → user_id/business_id ; **sans `*`** pour pilote multi-testeurs si isolation souhaitée).
- `DATABASE_URL` (from DB), `AUTH_SECRET_KEY`, `OTP_HASH_SECRET`, `PROXY_SHARED_SECRET` (générés).
- `CORS_ORIGINS` (restreindre si possible ; `*` seulement démo), `FRONTEND_APP_URL`, `PRIVACY_CONTACT_EMAIL`, `WHATSAPP_BUSINESS_PHONE_NUMBER` (indicatif).

**Gateway (`bizsense-wa-gateway`) :**
- `WHATSAPP_GATEWAY_ENABLED=true`, `WHATSAPP_QR_DISPLAY_ENABLED=true` (ou `false` si pairing code uniquement), `WHATSAPP_PAIRING_PHONE` (optionnel), `WHATSAPP_ALLOW_ALL_NUMBERS` (démo) ou `WHATSAPP_ALLOWED_NUMBERS` (liste E.164), `WHATSAPP_SESSION_PATH=/tmp/wa-session`, `WHATSAPP_DEBUG_FILES=false`.
- `FASTAPI_INTERNAL_URL=https://<backend-wa-test>.onrender.com` (**sync:false**, à renseigner après création backend).
- `FASTAPI_INTERNAL_TOKEN` (from service backend, env `BAILEYS_INTERNAL_TOKEN`).

**Secrets à ne jamais commiter ni afficher :** tous les `*_TOKEN`, `*_SECRET`, `DATABASE_URL`, clés API futures.

### 3.4 Fichiers de déploiement existants (référence)
- `render.whatsapp-test.yaml` : blueprint test (backend + gateway + DB). À utiliser tel quel en adaptant `BAILEYS_DEMO_MAPPINGS_JSON` et en s’assurant que `APP_ENV`/comportement correspond à « test/dev » (le blueprint met `APP_ENV=development` — cohérent avec la route qui n’accepte pas `production`).

### 3.5 Risques et limitations
- Perte de session → ré-pairing obligatoire.
- Sleep → latence au premier message après inactivité.
- Wildcard `*` + `APP_ENV` dev/test permet d’accepter des numéros non listés **en théorie** si configuré, mais le code restreint le wildcard aux envs dev/test/local — attention aux valeurs d’`APP_ENV`.
- Aucune garantie SLA (plan Free).
- Le gateway Baileys est un client non officiel WhatsApp : risque de blocage/rate limit côté WhatsApp (non documenté par Meta), à surveiller.

---

## Phase 4 — Tests réels (plan, non exécuté)

### 4.1 Checklist (à exécuter manuellement après déploiement autorisé)
1. Backend `GET /health/ready` (ou équivalent) répond 200 sur l’URL Render du backend test.
2. Gateway `GET /health` répond `{ ok:true, linked:false }` avant pair, puis `{ linked:true }` après connexion.
3. Pairing WhatsApp (QR ou code) réussi depuis le compte de test.
4. Envoi d’un message depuis un téléphone autorisé (ou allow-all configuré) → réception dans les logs gateway + réponse du bot.
5. Scénario imposé :
   - Message : « J'ai vendu 14 sacs de riz à 4 800 FCFA l'unité. Le client a réglé en cash. Il s'appelle Moussa. »
   - Attendu (selon Mission 12) : aperçu avec quantité 14, prix unitaire 4 800 FCFA, total 67 200 FCFA, client Moussa, encaissé 67 200 FCFA, reste 0 FCFA, confirmation explicite avant enregistrement. Répondre `1`/`confirmer` pour enregistrer.
6. Enregistrement d’une dépense via WhatsApp.
7. Consultation bilan journalier (`bilan du jour`).
8. Vérifier sur le dashboard la cohérence **uniquement** si le dashboard pointe vers la base/backend de test (sinon invalide).
9. Redémarrer le service gateway Render → vérifier reconnexion automatique **ou** nécessité de re-pair (attendu sur Free).
10. Vérification isolation : deux numéros mappés vers deux businesses différents ne doivent jamais voir les données de l’autre (test manuel).

### 4.2 Résultats
- **Aucun test réel exécuté dans cette mission.** Toute affirmation d’opérationnalité serait fausse sans ces étapes.

---

## Phase 5 — Rapport final (synthèse)

### Ce qui fonctionne réellement en ligne (constat code + config)
- Code backend/gateway présent et testé localement (tests simulés passés selon rapports précédents : `test_internal_whatsapp.py` 13/13, `test_mission11_whatsapp_conversational.py` 8/8, `tsc` OK).
- Blueprint Render test (`render.whatsapp-test.yaml`) défini pour un déploiement test.
- Route interne sécurisée (token, limites, kill switch env) et pipeline métier réutilisé.
- Gateway avec reconnexion et repli utilisateur en cas d’erreur.

### Ce qui a été testé depuis un vrai téléphone
- **Rien** (cette mission : audit/documentation uniquement).

### URLs de test (à renseigner après déploiement)
- Backend test : `https://<bizsense-backend-wa-test>.onrender.com`
- Gateway health : `https://<bizsense-wa-gateway>.onrender.com/health`
- (Dashboard) `https://bizsense-ai.pages.dev` — à utiliser **uniquement** si configuré vers le backend de test.

### Étapes nécessaires pour connecter WhatsApp (opérationnel)
1. Déployer le blueprint `render.whatsapp-test.yaml` sur Render (branche `feature/whatsapp-baileys-integration`) via Dashboard ou CLI (`render deploys ...`) après validation humaine.
2. Renseigner `FASTAPI_INTERNAL_URL` du gateway avec l’URL publique du backend test.
3. Vérifier `BAILEYS_DEMO_MAPPINGS_JSON` (ou liste autorisée) et que `APP_ENV=development` côté backend test.
4. Ouvrir les logs du gateway, activer temporairement `WHATSAPP_QR_DISPLAY_ENABLED` ou utiliser `WHATSAPP_PAIRING_PHONE` pour pairer le compte WhatsApp de test.
5. Scanner QR / saisir code selon la procédure affichée dans les logs (pas d’interface web dédiée documentée ici).
6. Envoyer un message test depuis un numéro autorisé.

### Numéros autorisés
- Selon `WHATSAPP_ALLOW_ALL_NUMBERS` / `WHATSAPP_ALLOWED_NUMBERS` dans le gateway, et selon `BAILEYS_DEMO_MAPPINGS_JSON` côté backend. Pour un pilote, privilégier une liste explicite (pas de wildcard `*` côté backend en dehors des envs de test strictement contrôlés — et éviter `*` pour isolation).

### Problèmes restants
- Session éphémère sur Render Free → re-pairing fréquent.
- Pas de test E2E réel.
- Risque de confusion prod/test (dashboard, env). 
- Wildcard/mapping à sécuriser selon le nombre de testeurs.
- Aucune supervision/alerting formalisé (uptime externe recommandé).

### Coûts éventuels
- Render Free : **0 $** sous réserve des limites (Free). Dépassement ou passage Starter : coûts à valider sur le site Render avant toute action — **non faits ici**.
- VPS persistant : ~4–6 €/mois (si choisi plus tard).

### Limites de sécurité
- Token interne doit rester secret ; toute fuite = appel non autorisé à la route interne.
- `CORS_ORIGINS=*` en test = non adapté à un contexte sensible.
- Route interne désactivée en `APP_ENV=production` par code (bonne chose) — ne pas contourner.
- Baileys = client non officiel ; respecter les conditions d’utilisation WhatsApp et les limites.

### Étapes restantes avant un pilote réel
1. Décision d’hébergement (Free acceptable pour démo courte, sinon VPS/plan payant justifié).
2. Déploiement manuel contrôlé (sans commit/push automatique) et configuration des variables dans Render Dashboard.
3. Réalisation des 10 tests de la Phase 4 avec comptes réels, documentation des résultats (URLs, horodatages, captures sans données sensibles).
4. Suppression ou restriction stricte du wildcard, un mapping par commerce testeur si besoin.
5. Mise en place d’un ping d’uptime et d’une procédure de re-pairing documentée pour l’équipe.
6. Revue finale sécurité (tokens rotatés, logs propres, pas de `DEBUG` ni fichiers debug en clair).

---

## Verdict (Mission 13)

- **Non déployé, non testé en ligne, non opérationnel en production.**  
- **État actuel :** architecture test documentée, blueprint présent, code prêt côté implémentation, mais **aucun bot WhatsApp réellement accessible en ligne n’a été validé par un test E2E réel depuis un téléphone** dans cette mission.  
- **Prêt pour une tentative de déploiement test contrôlé** (Render Free + `render.whatsapp-test.yaml`) **sous réserve d’une décision humaine explicite** et du respect des règles ci-dessus. **Pas prêt pour pilote réel** tant que les tests Phase 4 ne sont pas passés et que la persistance/session et l’isolation multi-testeurs ne sont pas validées.

**Priorité respectée dans ce rapport :** préparer tout le nécessaire pour déployer un bot testable en ligne, sans l’avoir fait ici. PY