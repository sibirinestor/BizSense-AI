# Render Free — Déploiement WhatsApp Baileys (BizSense AI)

> Environnement de **test** uniquement. Pas de production. Aucun pairing réel
> n'a été effectué à la date de rédaction. Ne jamais présenter ce déploiement
> comme toujours disponible : Render Free met les services en veille après
> 15 minutes sans trafic et le système de fichiers est éphémère.

## 1. Architecture retenue (Option A)

**Un seul service Render Free : le Gateway WhatsApp Baileys.** Le backend FastAPI
reste hébergé là où il l'est déjà (Render staging / Neon), on n'ajoute ni
deuxième service web ni base Render gratuite.

Justification :
- 750 h gratuites/mois pour *tout* le workspace. Deux services web actifs 24/7
  consommeraient ~1440 h/mois et dépasseraient le quota. Un seul service évite
  ce dépassement.
- Pas de Render PostgreSQL : la base reste Neon (pas d'expiration 30 jours, pas
  de migration de données).
- Pas de duplication du backend : on réutilise le backend existant en lui
  activant les variables Baileys.
- Le Gateway est stateless côté code ; seule la session Baileys est stockée sur
  disque, et Render Free n'offre pas de disque persistant → la session est
  perdue à chaque redémarrage/redéploiement (procédure de re-pairing documentée).

Option B (blueprint `render.whatsapp-test.yaml` : backend + gateway + DB Render
free) reste disponible comme variante d'**isolation** si les tests mélangent
trop les données de staging, mais elle consomme plus d'heures et une DB qui
expire. À n'utiliser que si nécessaire.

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
| `WHATSAPP_SESSION_PATH` | Dossier de session Baileys (éphémère) | oui | non | `/tmp/wa-session` |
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

- Gateway : `GET /health` → `{"ok": true, "linked": <bool>, "state": "<connecting|connected|disconnected|error>", "enabled": <bool>, "pairingPhone": <bool>}`.
  Ne révèle aucun secret (pas de token, pas de session).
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

## 8. Redémarrage et perte de session

- Render Free peut mettre le service en veille après 15 min sans trafic.
  Le réveil prend quelques secondes ; le premier message peut échouer si le
  service dort — réessayer.
- Le système de fichiers est éphémère : **la session Baileys est perdue à
  chaque redémarrage/redéploiement**. Aucune garantie de persistance.
- En cas de session perdue (`logged out` ou absence de `CONNECTED`) :
  1. Supprimer le contenu de `/tmp/wa-session` (automatique au redémarrage).
  2. Redéployer / redémarrer le service.
  3. Refaire la procédure de pairing (section 6).
- Le backend détecte une session perdue côté gateway (pas de messages) ; aucun
  enregistrement financier n'est effectué sans confirmation explicite.

## 9. Limites du plan Free

- Mise en veille après 15 min sans trafic entrant.
- Délai de réveil (cold start).
- Système de fichiers éphémère (pas de disque persistant).
- 750 h gratuites/mois pour le workspace entier → un seul service web actif
  recommandé pour les tests.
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
- [ ] Redémarrage du service → re-pairing si session perdue.
- [ ] Mise en veille → réveil → message réessayé.
- [ ] Détection de perte de session documentée.

## 12. Risques connus

- Session non persistante → re-pairing fréquent.
- Cold start Render Free → premiers messages peuvent échouer.
- Pas de cron gratuit → proactivité manuelle.
- Tests E2E réels non effectués à ce jour → ne pas déclarer opérationnel.
- `origin/main` et `dev` ont des historiques non liés → déploiement prod hors scope.
- Le Gateway utilise `tsx` en runtime (devDependency déplacé en dependency pour
  le build Docker). Vérifier `npm ci` en production après tout changement.

## 13. Étapes manuelles restantes

1. Renseigner `FASTAPI_INTERNAL_URL` avec l'URL réelle du backend.
2. Copier le `BAILEYS_INTERNAL_TOKEN` généré côté backend dans le Gateway.
3. Configurer `WHATSAPP_ALLOWED_NUMBERS` avec les numéros de test réels.
4. Renseigner `BAILEYS_DEMO_MAPPINGS_JSON` avec les IDs réels du commerce de test.
5. Déployer manuellement (autoDeploy off).
6. Effectuer le pairing (section 6).
7. Exécuter la checklist (section 11).

---

*Document généré dans le cadre de la Mission 17. Aucun déploiement Render réel n'a
été effectué. Branche : `fix/backup-script-versioning`.*