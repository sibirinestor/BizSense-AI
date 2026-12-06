# Render Free — Déploiement WhatsApp Baileys (BizSense AI)

> Environnement de **test** uniquement. Pas de production. Le déploiement actuel
> utilise Render Free : le service peut se réveiller avec un cold start et
> n'offre aucune garantie de disponibilité. La session Baileys est sauvegardée
> dans PostgreSQL et restaurée au démarrage ; un workflow GitHub Actions pingue
> `/health` pour limiter la mise en veille.

## 1. Architecture retenue

Le déploiement de test utilise deux services Render Free :

- **`bizsense-backend-wa-test`** : backend FastAPI, branché sur la base dédiée
  `bizsense_wa_test` créée dans le Postgres Render existant
  (`bizsense-postgres`).
- **`bizsense-wa-gateway`** : gateway Baileys qui porte le numéro du bot.

La session Baileys n'est pas conservée sur un disque Render (payant) : elle est
sauvegardée dans la table `whatsapp_sessions` de `bizsense_wa_test` et restaurée
avant `useMultiFileAuthState`. Le système de fichiers du conteneur reste
éphémère, mais un redémarrage ne nécessite plus de re-pairing tant que la
session WhatsApp est valide.

Le workflow `.github/workflows/keep-wa-gateway.yml` pingue le gateway toutes les
10 minutes pour éviter la mise en veille de 15 minutes. Le backend de test, lui,
reste à la demande : il peut avoir un cold start au premier message.

> Quota Render Free : 750 h/mois pour tout le workspace. Un service maintenu
> éveillé 24/7 consomme ~730 h ; garder le backend à la demande pour ne pas
> dépasser le quota. Si le quota est atteint, espacer le keep-alive ou arrêter
> le backend de test.

## 2. Création du service Render

1. Render Dashboard → **New → Web Service**.
2. Connecter le dépôt Git, branche **`fix/backup-script-versioning`**.
3. **Root Directory** : `services/whatsapp-gateway`
4. **Runtime** : Docker
5. **Dockerfile Path** : `./Dockerfile` (relatif au root directory)
6. **Plan** : Free
7. **Region** : frankfurt (ou la plus proche)
8. **Health Check Path** : `/health`
9. **Auto-Deploy** : off (déploiement manuel uniquement)

> Render détecte le `Dockerfile` et lance `npm ci` puis `npx tsx src/index.ts`.

## 3. Build / Start

- **Build Command** : (géré par le Dockerfile) `npm ci`
- **Start Command** : (géré par le Dockerfile) `node --import tsx src/index.ts`
- Le conteneur expose le port indiqué par `PORT` (Render l'injecte). Le code
  lit `process.env.PORT || 3000` et écoute sur `0.0.0.0` par défaut (`server.listen(port)`).

## 4. Variables d'environnement

À configurer dans Render → Service → Environment.

| Variable | Rôle | Obligatoire | Secret | Valeur attendue |
|---|---|---|---|---|
| `PORT` | Port d'écoute (injecté par Render) | oui (auto) | non | fourni par Render |
| `WHATSAPP_GATEWAY_ENABLED` | Active le Gateway | oui | non | `true` |
| `WHATSAPP_QR_DISPLAY_ENABLED` | Affiche le QR dans les logs (TTY requis) | oui | non | `false` sur Render (pas de TTY ; utiliser la page QR ou le pairing code) |
| `WHATSAPP_DEBUG_FILES` | Écrit QR/pairing dans `/tmp` | non | non | `false` |
| `WHATSAPP_PAIRING_PHONE` | Numéro qui recevra le code de pairing (sans `+`) | oui | non | numéro de test, ex. `22873394050` |
| `WHATSAPP_PAIRING_QR_TOKEN` | Jeton temporaire de la page `/pairing-qr?token=...` | non | oui | valeur aléatoire ≥ 32 caractères ; retirer après pairing |
| `WHATSAPP_ALLOW_ALL_NUMBERS` | Autorise tous les numéros (onboarding des nouveaux comptes) | oui | non | `true` pour tester l'onboarding, sinon `false` + liste explicite |
| `WHATSAPP_ALLOWED_NUMBERS` | Liste explicite des numéros de test (sans `+`, séparés par virgule) | oui si allow-all désactivé | non | ex. `22898664848` |
| `WHATSAPP_SESSION_PATH` | Dossier local de session Baileys (restauré depuis Postgres au démarrage) | oui | non | `/tmp/wa-session` |
| `WHATSAPP_SESSION_DATABASE_URL` | URL PostgreSQL de sauvegarde/restauration de la session | non (recommandé) | **oui** | `postgresql://...` (même base que le backend de test) |
| `WHATSAPP_SESSION_ID` | Identifiant logique de la session dans `whatsapp_sessions` | non | non | `bizsense-wa-22873394050` |
| `FASTAPI_INTERNAL_URL` | URL HTTPS du backend BizSense | oui | non | `https://<backend-staging>.onrender.com` (à renseigner manuellement) |
| `FASTAPI_INTERNAL_TOKEN` | Token partagé gateway↔backend (≥32 chars) | oui | **oui** | généré côté backend, copié ici |

### Côté backend (service existant — staging ou test)

À activer sur le backend qui recevra les messages :

| Variable | Rôle | Valeur attendue |
|---|---|---|
| `BAILEYS_INTERNAL_ENABLED` | Active la route interne | `true` (uniquement env de test, jamais prod) |
| `BAILEYS_INTERNAL_TOKEN` | Même token que le Gateway | identique à `FASTAPI_INTERNAL_TOKEN` |
| `BAILEYS_DEMO_MAPPINGS_JSON` | Mapping explicite numéro → user/business | JSON explicite, **pas de wildcard `"*"`** |
| `BAILEYS_RATE_LIMIT_PER_MINUTE` | Rate limit par numéro | `30` (défaut) |
| `APP_ENV` | Environnement | `staging` ou `testing` (jamais `prod`/`production`) |

> `APP_ENV` doit rester hors de `{prod, production}` : la route renvoie 404 sinon.
> Le wildcard `"*"` n'est accepté qu'en env dev/test/local et est désactivé
> hors de ces envs par le code.

## 5. Health Check

- Gateway : `GET /health` → `{"ok": true, "linked": <bool>, "state": "<connecting|connected|disconnected|error>", "enabled": <bool>, "pairingPhone": <bool>, "sessionBackup": <bool>}`.
  Ne révèle aucun secret (pas de token, pas de session). `sessionBackup` indique
  seulement si `WHATSAPP_SESSION_DATABASE_URL` est configurée.
- Au démarrage, le log `SESSION_BACKUP restored N file(s) from Postgres` confirme
  la restauration. Aucun contenu de session n'est journalisé.
- Backend : `GET /health/ready` (vérifie la base).

## 6. Procédure de pairing (QR via page web ou code)

Render n'offre pas de TTY : `WHATSAPP_QR_DISPLAY_ENABLED=false` est donc
obligatoire. Deux méthodes sont disponibles.

### 6a. QR scannable (recommandé)

1. Générer un jeton temporaire, par exemple `openssl rand -hex 24`, et le
   définir dans `WHATSAPP_PAIRING_QR_TOKEN`.
2. Déployer / redémarrer le service.
3. Ouvrir dans un navigateur :
   `https://<gateway>.onrender.com/pairing-qr?token=<jeton>`.
   La page affiche le QR courant et se rafraîchit toutes les 10 s.
4. Sur le téléphone WhatsApp du bot : Appareils connectés → Connecter un
   appareil → scanner le QR.
5. Attendre `CONNECTED me=...` dans les logs. `linked` passe à `true` sur
   `/health`, puis la page QR renvoie 404.
6. Retirer `WHATSAPP_PAIRING_QR_TOKEN` (ou le faire tourner) après le pairing.

### 6b. Code de pairing (repli)

1. S'assurer que `WHATSAPP_PAIRING_PHONE` est renseigné (numéro WhatsApp du bot,
   sans `+`).
2. Déployer / redémarrer le service.
3. Ouvrir Render → Service → **Logs**.
4. Chercher la ligne `PAIRING_CODE XXXXXXXX` (8 caractères). Un nouveau code est
   émis automatiquement toutes les ~55 s : toujours utiliser le dernier.
5. Sur le téléphone du bot : WhatsApp → Appareils connectés → Connecter un
   appareil → **Connecter avec un numéro de téléphone** → saisir le code.
6. Attendre `CONNECTED me=...` dans les logs.

> Les logs Render sont privés au compte. Ne jamais partager un pairing code, un
> jeton QR ou une session publiquement. Ne jamais commiter de données de
> session.

## 7. Vérification post-déploiement

- `GET https://<gateway>.onrender.com/health` → `ok: true`.
- Logs : `WhatsApp gateway started.` puis `CONNECTED`.
- Envoyer un message WhatsApp depuis le numéro de test → réponse du bot.
- Vérifier dans les logs backend qu'aucun secret n'est divulgué.

## 8. Redémarrage, session et keep-alive

### 8a. Sauvegarde / restauration de session

- Avant Baileys, le gateway restaure les fichiers JSON depuis la table
  `whatsapp_sessions` (`session_id` = `WHATSAPP_SESSION_ID`).
- Pendant l'exécution, les fichiers modifiés sont envoyés toutes les 5 s et
  après chaque mise à jour des credentials.
- Un redémarrage / redéploiement Render restaure donc la session : plus de
  re-pairing si WhatsApp ne l'a pas invalidée.
- En cas de `logged out`, le gateway supprime la session locale et distante :
  il faut refaire le pairing (section 6).
- Si la restauration échoue (base indisponible), le gateway démarre sans
  sauvegarde pour cette exécution et ne supprime pas la sauvegarde distante.
  Vérifier `/health` (`sessionBackup`) et les logs.

### 8b. Keep-alive GitHub Actions

`.github/workflows/keep-wa-gateway.yml` appelle `GET /health` toutes les
10 minutes (`workflow_dispatch` disponible). Cela évite la mise en veille de
15 minutes. GitHub peut retarder les crons ; en cas de sommeil, le premier
message subit un cold start.

Alternative gratuite : UptimeRobot (moniteur HTTP toutes les 5 min). Ne pas
créer plusieurs keep-alive redondants.

### 8c. Mise en veille

- Render Free peut endormir le gateway malgré le keep-alive (retard GitHub,
  quota, incident). Le réveil prend quelques secondes ; réessayer.
- Le backend de test n'est pas maintenu éveillé : cold start au premier message.
- Aucun enregistrement financier n'est effectué sans confirmation explicite.

## 9. Limites du plan Free

- Mise en veille après 15 min sans trafic entrant, limitée par le keep-alive.
- Délai de réveil (cold start), surtout côté backend.
- Système de fichiers éphémère, compensé par la sauvegarde PostgreSQL.
- 750 h gratuites/mois pour le workspace entier → garder le backend à la
  demande et surveiller la consommation du gateway maintenu éveillé.
- Render PostgreSQL Free expire après ~30 jours → on n'utilise pas Render PG
  (Neon reste la base).
- Pas de Background Workers / Cron sur le plan gratuit → la proactivité
  planifiée (cron) reste manuelle.
- Pas de garantie de disponibilité → ne pas présenter comme production.

## 10. Suppression sécurisée de l'environnement de test

1. Render Dashboard → Service → **Settings → Delete Service** (gateway).
2. Supprimer les variables sensibles (`FASTAPI_INTERNAL_TOKEN`, etc.) si un
   backend de test dédié a été créé.
3. Vérifier qu'aucun token/secret n'a été committé (scan git).
4. Révoquer le token interne côté backend (`BAILEYS_INTERNAL_TOKEN`).
5. Désactiver `BAILEYS_INTERNAL_ENABLED` (remettre `false`) sur le backend.
6. Supprimer le mapping de test dans `BAILEYS_DEMO_MAPPINGS_JSON` (ou
   remettre `{}`).

## 11. Checklist de validation manuelle

### A. Déploiement
- [ ] Service créé sur la bonne branche (`fix/backup-script-versioning`).
- [ ] Build réussi (`npm ci` + démarrage).
- [ ] `GET /health` → `ok: true`.
- [ ] `CONNECTED` dans les logs.

### B. Pairing
- [ ] `PAIRING_CODE` récupéré dans les logs (accès admin uniquement).
- [ ] Téléphone de test connecté.
- [ ] Session active (`linked: true`).

### C. Conversations
- [ ] Message de bienvenue reçu.
- [ ] Enregistrement d'une vente + confirmation.
- [ ] Enregistrement d'une dépense.
- [ ] Consultation du solde.
- [ ] Consultation des ventes du jour.
- [ ] Gestion d'un crédit client.
- [ ] Numéro non listé : avec `WHATSAPP_ALLOW_ALL_NUMBERS=false`, le gateway l'ignore ; avec `true`, il entre dans l'onboarding WhatsApp-first.

### D. Sécurité financière
- [ ] Aucun enregistrement sans confirmation.
- [ ] Pas de double transaction (idempotence).
- [ ] Pas de confusion cash / Mobile Money.
- [ ] Isolation entre deux commerces (deux mappings distincts).

### E. Résilience
- [ ] `SESSION_BACKUP restored N file(s) from Postgres` au démarrage.
- [ ] Redémarrage du service → session restaurée sans re-pairing.
- [ ] `logged out` → session distante supprimée → re-pairing.
- [ ] Mise en veille → réveil → message réessayé.
- [ ] Workflow keep-alive actif (dernier run vert).

## 12. Risques connus

- La restauration de session dépend de la disponibilité de PostgreSQL.
- Le keep-alive GitHub Actions peut être retardé ou désactivé après 60 jours
  d'inactivité du dépôt ; UptimeRobot reste une alternative.
- Cold start Render Free → premiers messages peuvent échouer.
- Pas de cron Render gratuit → proactivité planifiée via GitHub Actions.
- Quota Render 750 h/mois → surveiller la consommation si le backend reste
  éveillé.
- `origin/main` et `dev` ont des historiques non liés → déploiement prod hors scope.
- Le Gateway utilise `tsx` en runtime (devDependency déplacé en dependency pour
  le build Docker). Vérifier `npm ci` en production après tout changement.

## 13. Étapes manuelles restantes

1. Renseigner `WHATSAPP_SESSION_DATABASE_URL` sur le gateway (même base que le
   backend de test) et `WHATSAPP_SESSION_ID`.
2. Déployer manuellement le gateway (autoDeploy off).
3. Si la session a été invalidée, effectuer le pairing (section 6).
4. Redémarrer le gateway et vérifier `SESSION_BACKUP restored` puis
   `CONNECTED` sans re-pairing.
5. Vérifier le workflow keep-alive et `/health`.
6. Exécuter la checklist (section 11).

---

*Document de déploiement de test. Branche : `fix/backup-script-versioning`.*