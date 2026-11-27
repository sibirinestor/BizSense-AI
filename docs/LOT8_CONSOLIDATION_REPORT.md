# LOT8 — Consolidation pré-pilote

**Date :** 27 novembre 2026
**Branche candidate :** `integration/pre-pilot-lot8`
**Base :** `28c7225` (`docs/lot6-production`), lignée validée LOT5 → LOT7
**Décision :** **GO sous conditions** (voir section 13)

---

## 1. Objet et périmètre

Ce lot ne développe aucune fonctionnalité métier nouvelle. Il consolide la lignée déjà
validée en une branche candidate unique, sécurise la migration `0014`, ajoute une CI
minimale, corrige un défaut d'aperçu sur les remboursements, prouve qu'une sauvegarde
PostgreSQL est restaurable, et documente précisément ce qui manque avant un pilote réel.

Hors périmètre, volontairement : aucune nouvelle migration, aucun nouveau service
(pas de Redis, pas de file de messages), aucun merge automatique, aucun push, aucun
déploiement, aucune modification d'un compte Render réel.

## 2. État Git de départ

L'état du dépôt principal a été vérifié **avant** tout travail et comparé au rapport LOT7 :

- 98 entrées locales préexistantes : **64 fichiers non suivis** (`??`) et **34 fichiers
  modifiés** (`M`) ;
- aucune de ces entrées n'a été modifiée, déplacée, indexée ou supprimée par ce lot ;
- aucun `git add .`, `git reset --hard`, `git clean`, `git worktree prune`, ni suppression
  de branche ou de worktree n'a été exécuté ;
- l'état est identique à la fin du lot (98 entrées revérifiées).

Le travail a été réalisé dans un worktree isolé, sur la branche `integration/pre-pilot-lot8`
créée depuis `28c7225`. Le dépôt principal n'a reçu aucune écriture.

## 3. Travaux réalisés

| # | Changement | Fichier(s) |
| --- | --- | --- |
| 1 | Aperçu de remboursement bloqué si une information obligatoire manque | `backend/app/services/message_processor.py` |
| 2 | Messages d'erreur de confirmation sans codes internes | `backend/app/services/confirmation_service.py` |
| 3 | Tests de non-régression LOT8 (2 tests) | `backend/app/tests/test_lot8_repayment_preview.py` |
| 4 | CI minimale (backend PG16 + SQLite, frontend, Docker) | `.github/workflows/ci.yml` |
| 5 | Déploiement Render rendu manuel | `render.yaml` |
| 6 | Ce rapport | `docs/LOT8_CONSOLIDATION_REPORT.md` |

La migration `0014_normalize_user_role_values.py` a été **conservée telle quelle** : c'est
la version de `28c7225`, déjà corrigée pour PostgreSQL. Aucune migration `0015` n'a été
créée pour contourner un conflit.

## 4. Consolidation des branches

| Branche | Constat | Décision |
| --- | --- | --- |
| `integration/admin-ui-lot5` | Aucun fichier propre : ses 134 fichiers sont tous présents dans `28c7225`. Un merge apporterait 1 624 suppressions de travail plus récent. | **Non mergée.** Son contenu fonctionnel est déjà dans la lignée. |
| `integration/mvp-frontend-lot5` | Ancêtre direct de `28c7225`. | **Déjà incluse.** |
| `integration/whatsapp-menu-b3` | 3 commits sur une base plus ancienne ; un merge supprimerait 23 592 lignes. Les boutons de confirmation liés au `pending_id` sont déjà présents dans le code de `28c7225`. | **Non mergée.** Aucune perte fonctionnelle constatée à la lecture du code et des tests. |
| `integration/whatsapp-rodium` | Ancêtre direct. | **Déjà incluse.** |

Aucun merge n'a été effectué : la consolidation consiste à figer une base unique et
vérifiée, pas à réintroduire des variantes plus anciennes.

## 5. Migration 0014 — sécurisation

- `alembic heads` retourne **une seule tête** : `0014_normalize_user_role_values`. La
  chaîne est linéaire, sans branche de révision.
- Sur un PostgreSQL 16 jetable : `upgrade head`, puis `downgrade 0013_admin_foundation`,
  puis `upgrade head` — les trois étapes réussissent.
- Après migration, `users.role` ne contient plus de valeur en minuscules
  (`SELECT count(*) FROM users WHERE role <> lower(role)` → `0`) et les inserts
  applicatifs fonctionnent.
- Les tests de migration `test_migration_0013_admin_foundation.py` et
  `test_migration_0014_user_role_values.py` passent sur PostgreSQL (voir section 8).

## 6. CI minimale

`.github/workflows/ci.yml` déclare trois jobs, sans aucun déploiement :

1. **backend** : PostgreSQL 16 en service, `alembic heads` doit renvoyer exactement une
   ligne, `alembic upgrade head`, puis `pytest` avec `BIZENSE_TEST_POSTGRES_URL`
   (les tests PostgreSQL ne sont plus ignorés).
2. **frontend** : `npm ci`, `npm test`, `npm run build`.
3. **docker** : `docker compose config` puis construction de l'image backend.

Le workflow s'exécute sur `main`, `dev` et `integration/**` ; `permissions: contents: read` ;
aucun secret n'est requis. **Limite :** aucun push n'étant autorisé pendant ce lot, le
workflow n'a pas pu être exécuté sur GitHub. Les commandes qu'il contient ont toutes été
exécutées localement avec succès (section 8), mais la CI elle-même reste à confirmer au
premier push.

## 7. Correction de l'aperçu des remboursements

**Défaut.** Un remboursement sans nom de client (ou sans moyen de paiement) pouvait être
affiché sous forme d'aperçu confirmable. La confirmation échouait ensuite, après que le
commerçant avait validé, avec un message technique.

**Correction.**

- `_missing_information_question()` valide les opérations avant l'aperçu et renvoie une
  question en français quand une information obligatoire manque. Le processeur répond
  alors cette question et reste en `AWAITING_CLARIFICATION`, sans bouton de confirmation ;
  l'opération reste en attente pour que la réponse la complète.
- `_validation_error_message()` traduit les codes internes (`customer_required_for_repayment`,
  `payment_method_required`, etc.) en une phrase compréhensible. Plus aucun code interne
  n'est envoyé au commerçant.
- Aucun moyen de paiement par défaut n'est inventé : la question est posée.

## 8. Preuves d'exécution

Toutes les commandes ci-dessous ont été exécutées sur la branche candidate, dans son état
final.

| Vérification | Commande | Résultat |
| --- | --- | --- |
| Tests backend, PostgreSQL 16 inclus | `pytest app/tests` | **579 passed**, 0 échec, 0 ignoré |
| Tests frontend | `npm test` | **119 pass**, 0 fail |
| Build frontend | `npm run build` | OK (`dist/` généré) |
| Configuration Docker Compose | `docker compose config` | exit 0 |
| Image backend | `docker build -f backend/Dockerfile` | OK |
| Têtes Alembic | `alembic heads` | une seule tête, `0014_normalize_user_role_values` |

Les tests PostgreSQL ont été exécutés sur une base `postgres:16` jetable, repartie de zéro
(`DROP SCHEMA public CASCADE` puis `alembic upgrade head`) avant la campagne.

## 9. Sauvegarde et restauration

Procédure exécutée sur une base PostgreSQL 16 jetable contenant des données métier de test :

1. `pg_dump --format=custom --no-owner --no-privileges` → 90 193 octets,
   SHA-256 `a1c800cb…cadb0`.
2. `pg_dumpall --globals-only --no-role-passwords` pour les rôles.
3. `pg_restore` dans une base neuve `lot8_restore` : **exit 0**.
4. Contrôles d'intégrité, tous verts :
   - 25 tables comparées par empreinte `md5` : **identiques** (diff vide) ;
   - `alembic_version` = `0014_normalize_user_role_values` ;
   - 115 index de part et d'autre, 100 contraintes de part et d'autre ;
   - `users` avec rôle en minuscules : 0 ;
   - données métier intactes (commerce, client, vente à crédit, remboursement cash).

**Ce que cette preuve ne dit pas.** Aucune sauvegarde n'est automatisée : `render.yaml` ne
déclare aucune tâche planifiée et le plan gratuit Render ne garantit ni la rétention ni la
durée de vie de la base. La restauration n'a pas été testée sur la base Render réelle. Tant
que la procédure de `docs/BACKUP_AND_RESTORE.md` n'est pas planifiée et surveillée, il faut
considérer qu'il n'existe **aucune sauvegarde exploitable en production**.

## 10. Checklists de configuration réelle

### 10.1 SMTP

Variables (`render.yaml`, valeurs secrètes à saisir dans le dashboard) :

```
EMAIL_PROVIDER=smtp
SMTP_HOST=<hôte SMTP>
SMTP_PORT=587
SMTP_USERNAME=<si le serveur l'exige>
SMTP_PASSWORD=<si le serveur l'exige>
SMTP_FROM=<adresse expéditrice valide>
FRONTEND_APP_URL=https://bizsense-web.onrender.com
```

Recette :

1. `GET /health/ready` → `checks.email: true`, `email_missing: []`. Si `SMTP_HOST` ou
   `SMTP_FROM` manque, le nom exact apparaît dans `email_missing` (aucun secret n'est exposé).
2. Créer un compte avec une adresse réelle : l'e-mail de vérification doit arriver et son
   lien doit pointer vers `FRONTEND_APP_URL`.
3. Cliquer le lien de vérification, puis vérifier que `POST /api/auth/verify` réussit.
4. Demander une réinitialisation (`POST /api/auth/forgot-password`), recevoir l'e-mail,
   changer le mot de passe, se reconnecter.
5. Vérifier le dossier spam et la délivrabilité (SPF/DKIM du fournisseur) : un e-mail qui
   n'arrive pas bloque l'inscription en pilote.

**Statut :** SMTP local déjà éprouvé (messages réellement livrés) ; **aucun fournisseur
externe validé**. À refaire avec le fournisseur choisi avant le pilote.

### 10.2 WhatsApp Cloud API

```
WHATSAPP_PROVIDER=cloud
WHATSAPP_VERIFY_TOKEN=<valeur aléatoire, jamais "change-me">
WHATSAPP_ACCESS_TOKEN=<jeton durable>
WHATSAPP_PHONE_NUMBER_ID=<id du numéro, pas le numéro affiché>
WHATSAPP_APP_SECRET=<secret de l'app Meta>
WHATSAPP_DISPLAY_PHONE_NUMBER=<numéro affiché>
WHATSAPP_API_VERSION=v26.0
```

Recette :

1. **Vérification du webhook (`GET`)** : Meta envoie `hub.mode`, `hub.verify_token`,
   `hub.challenge`. Le backend compare le jeton avec `hmac.compare_digest` et renvoie le
   challenge brut. Un jeton erroné doit renvoyer 403.
2. **Signature (`POST`)** : chaque requête doit porter `X-Hub-Signature-256` et être
   validée par `verify_webhook_signature` sur le corps brut. Une signature absente ou
   invalide est rejetée ; aucun message n'est traité.
3. **Idempotence** : chaque message est enregistré dans `WebhookEvent` avec la contrainte
   unique `(provider, idempotency_key)`. Un rejeu Meta (même `message.id`) est ignoré et
   journalisé, sans double écriture.
4. **Types non gérés** : les statuts et types silencieux sont acquittés sans réponse ni
   erreur ; le webhook répond toujours rapidement (traitement en tâche de fond).
5. **Reprise après redémarrage** : `recover_pending_events()` reprend au démarrage les
   événements `received`/`processing` de moins de 24 h ; au-delà, ils passent en `expired`
   et leur contenu est effacé.
6. **Concurrence** : les verrous par expéditeur sont **en mémoire du processus**. Un seul
   worker est donc obligatoire (voir section 11).
7. **Numéro inconnu** : un expéditeur non rattaché passe par `get_or_create_merchant`, qui
   crée un commerce vide et déclenche le parcours de liaison par code. Aucune opération
   n'est écrite avant la confirmation.
8. **Boutons** : vérifier qu'un bouton de confirmation est bien lié au `pending_id` de
   l'aperçu affiché (pas à l'aperçu précédent).

**Statut :** code complet et testé avec Meta **simulé** ; **aucun message Meta réel** n'a
été échangé. À valider avec un vrai numéro avant le pilote.

## 11. Contraintes d'exploitation

- **Un seul worker.** `app/core/rate_limit.py` (limitation des échecs de connexion) et les
  verrous par expéditeur vivent dans la mémoire du processus. Deux workers
  répartiraient ces états et permettraient doublons ou contournements. Lancer le backend
  avec un seul worker (par défaut dans le `Dockerfile`) ; ne passer à plusieurs instances
  qu'après introduction d'un stockage partagé, avec justification et analyse de coût.
- **Conteneur root.** L'image backend s'exécute en root. Risque accepté pour le pilote,
  à corriger avant une exposition large.
- **CORS.** Les origines autorisées viennent de `CORS_ORIGINS`, complétées par l'origine
  Render connue (`https://bizsense-web.onrender.com`). Toute nouvelle URL frontend doit être
  ajoutée explicitement.
- **Santé.** `GET /health/ready` ne renvoie 503 que si la base est injoignable ; les canaux
  externes manquants sont listés dans `missing` / `email_missing`, sans exposer de secret.
- **Déploiement manuel.** `autoDeployTrigger: "off"` sur les deux services Render : un push
  ne met plus rien en ligne tout seul. La branche suivie reste `dev` ; la mise en ligne se
  fait depuis le dashboard, après CI verte.
- **Plan Render gratuit.** La base gratuite expire et n'offre pas de garantie de rétention.
  C'est un risque de perte de données, pas un simple inconvénient de performance.

## 12. Risques et conditions restantes

| Risque | Impact | Condition de levée |
| --- | --- | --- |
| Aucune sauvegarde automatisée | Perte totale des données en cas d'incident | Planification + surveillance + test de restauration sur la base réelle |
| Base Render gratuite (expiration, limites) | Perte de service en pilote | Passer sur un plan payant ou un PostgreSQL géré sauvegardé |
| SMTP externe non validé | Inscription et réinitialisation impossibles | Recette section 10.1 avec le fournisseur choisi |
| WhatsApp Cloud non validé en réel | Canal principal inutilisable | Recette section 10.2 avec un vrai numéro |
| CI non exécutée sur GitHub | Première exécution potentiellement rouge | Push autorisé puis CI verte |
| Mono-worker non outillé | Pas de montée en charge | Stockage partagé + analyse de coût |
| Conteneur root | Surface d'attaque | Utilisateur non privilégié dans l'image |

## 13. Décision

**GO sous conditions** pour la consolidation technique, **NO-GO pour un pilote commerçant
en l'état**.

La branche `integration/pre-pilot-lot8` est prête à être relue et fusionnée dans `dev`
après autorisation explicite. Le code est cohérent, la migration est linéaire et validée
sur PostgreSQL 16, les tests backend et frontend passent, la sauvegarde a été restaurée
avec des empreintes identiques, et le déploiement automatique est neutralisé.

Le MVP n'est pas déclaré prêt pour les commerçants tant que les trois conditions bloquantes
ne sont pas satisfaites sur l'infrastructure réelle :

1. sauvegarde automatisée, chiffrée, hors serveur, avec restauration testée ;
2. SMTP réel validé de bout en bout (vérification + réinitialisation) ;
3. WhatsApp Cloud réel validé (webhook, signature, un message entrant et une confirmation).

Actions recommandées, dans cet ordre : autoriser le push de la branche et vérifier la CI ;
choisir un fournisseur SMTP et exécuter sa recette ; planifier et tester la sauvegarde sur
la base cible ; ouvrir un numéro WhatsApp de test et dérouler la recette section 10.2 ;
seulement ensuite, décider du passage en pilote.
