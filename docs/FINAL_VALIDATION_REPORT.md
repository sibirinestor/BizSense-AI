# BizSense AI — Rapport final de validation

**Date d'exécution :** 24 novembre 2026  
**Environnement :** Linux, Python 3.14.4, Node 22.23.2, Chrome, Docker, PostgreSQL 16 éphémère.  
**Périmètre :** validation des fonctionnalités déjà livrées, intégrations externes, authentification,
PostgreSQL, parcours navigateur et scénario métier complet. Aucune refactorisation générale.

---

## 1. Verdict

Le MVP est **démontrable de bout en bout** sur les briques locales :

- inscription, vérification par e-mail, connexion, réinitialisation de mot de passe ;
- scénario financier complet WhatsApp simulé ↔ Web ;
- correction traçable d'une opération ;
- résumé hebdomadaire calculé par le backend ;
- PostgreSQL 16 avec migrations montantes et descendantes ;
- parcours navigateur réel (Chrome headless).

Les intégrations **Meta WhatsApp Cloud**, **RodiumAI** et **transcription externe** restent
**non validées en réel** : aucun identifiant n'est disponible dans l'environnement. Le code et les
contrats sont testés avec des transports simulés ; aucun succès externe n'est déclaré.

---

## 2. Environnement inspecté

| Élément | Constat |
| --- | --- |
| `backend/.env` / `.env` racine | Absents. |
| Variables `RODIUM_*`, `WHATSAPP_*`, `TRANSCRIPTION_*`, `OPENAI_*`, `SMTP_*` | Aucune valeur dans le shell. |
| PostgreSQL local | Écoute sur `127.0.0.1:5432`, authentification non fournie. |
| Docker | Disponible ; images `postgres:16-alpine` disponibles localement. |
| Ports | `8000` et `5173` libres au démarrage. |
| Chrome | `/usr/bin/google-chrome`, utilisé avec Playwright. |

Pour ne pas toucher à la base système, la validation PostgreSQL a utilisé un conteneur
`bizsense-validation-db` exposé sur `127.0.0.1:5436`, supprimable sans impact sur les données locales.

---

## 3. Audit de l'état livré

### Fonctionnalités accessibles depuis le frontend

| Écran | Vérification navigateur |
| --- | --- |
| Connexion / inscription | Oui, rendu et soumission testés. |
| Vérification de compte | Oui, lien `?verify_token=` prérempli, vérification puis connexion. |
| Mot de passe oublié | Oui, demande générique puis e-mail SMTP capturé. |
| Réinitialisation | Oui, lien `?reset_token=`, nouveau mot de passe, reconnexion. |
| Vue d'ensemble | Oui, soldes et agrégats réels issus du backend. |
| Transactions | Oui, 4 opérations, correction via modale et toast de succès. |
| Analyses IA | Oui ; provider désactivé affiché clairement, aucune analyse inventée. |
| Rapports | Oui ; totaux serveur, écart de clôture, résumé hebdomadaire. |
| Assistant WhatsApp | Oui ; bandeau « Mode simulation » explicite, aucun faux statut Cloud. |
| Crédits / catalogue / rapprochement / paramètres | Rendu sans erreur console. |

### Endpoints et providers

- Les routes frontend utilisent les endpoints backend existants ; aucun endpoint fantôme détecté
  dans les parcours testés.
- `FINANCIAL_ANALYSIS_PROVIDER` vaut `none` par défaut → `/api/ai/explain-reconciliation`
  renvoie `503` avec un message français explicite.
- `WHATSAPP_PROVIDER` vaut `simulated` → `/api/whatsapp/status` renvoie `cloud_configured=false`.
- `TRANSCRIPTION_PROVIDER` vaut `none` par défaut ; le pipeline simulé est testé.
- PostgreSQL était le point de blocage principal : la table Alembic `alembic_version` ne pouvait
  pas stocker les identifiants de révision longs.

---

## 4. Corrections réellement effectuées

| # | Problème constaté | Correction | Preuve |
| --- | --- | --- | --- |
| 1 | `alembic upgrade` échouait sur PostgreSQL : `alembic_version.version_num` en `VARCHAR(32)`. | `alembic/env.py` initialise/élargit la table à `VARCHAR(128)` avant le upgrade. | 8 migrations appliquées, `0008_p0_ai_analyses`. |
| 2 | `alembic downgrade base` échouait sur des FK déjà supprimées implicitement avec leur colonne. | Suppression des `drop_constraint` explicites dans `0001`, `0003` ; downgrade de `0006` complété. | `upgrade head` → `downgrade base` → `upgrade head` : exit 0. |
| 3 | Aucun envoi réel de vérification, aucune réinitialisation de mot de passe. | `email_service.py` SMTP, routes `/forgot-password` et `/reset-password`, jetons à usage unique, révocation des sessions. | E-mail capturé par SMTP local, reset, ancien mot de passe refusé, replay refusé, ancien JWT refusé. |
| 4 | `resend-verification` révélait `verification_required` selon l'existence du compte. | Réponse strictement générique `{"status":"ok"}`. | Test connue/inconnue en production. |
| 5 | Une nouvelle opération envoyée pendant une clarification en attente était fusionnée avec l'ancien texte, produisant « plusieurs montants ». | `looks_like_new_transaction()` annule la clarification et traite la nouvelle opération. | Test de régression dédié. |
| 6 | Le grand chiffre « mouvement net » des Analyses utilisait ventes − dépenses (12 000) au lieu du flux encaissé backend (14 000). | Utilisation de `weekly.activity.net_treasury_delta`. | Build + navigateur. |
| 7 | Textes d'aide de vérification obsolètes (aucun e-mail). | Textes alignés sur l'envoi SMTP réel et le mode développement. | Build + navigateur. |

Aucune règle financière n'a été modifiée. Aucune migration nouvelle n'a été créée.

---

## 5. Tests techniques exécutés

### Backend

```bash
cd backend
BIZ_TEST_DB_PATH=/tmp/final_validation_full_$$.db \
  .venv/bin/python -m pytest -q -p no:warnings
```

**Résultat : 329 tests collectés, 100 % passés, exit 0.**  
31 fichiers de tests. Les nouveaux tests couvrent l'e-mail SMTP, la réinitialisation, l'anti-énumération
et le scénario métier complet.

### Frontend

```bash
npm test
# 36 tests, 36 pass, 0 fail

npm run build
# ✓ 61 modules transformés, built in ~1.9 s
```

### PostgreSQL

```bash
docker run -d --name bizsense-validation-db \
  -e POSTGRES_DB=bizsense -e POSTGRES_USER=bizsense -e POSTGRES_PASSWORD=bizsense \
  -p 127.0.0.1:5436:5432 postgres:16-alpine

DATABASE_URL=postgresql+psycopg://bizsense:bizsense@127.0.0.1:5436/bizsense \
  .venv/bin/alembic upgrade head
```

- Migration initiale → `0008_p0_ai_analyses` : **succès**.
- 20 tables créées.
- Cycle `downgrade base` puis `upgrade head` : **succès** sur une base vierge.
- API complète exécutée sur PostgreSQL, pas seulement les migrations.

### SMTP réel local

Un serveur SMTP de capture a été lancé sur `127.0.0.1:1025`. Le backend a réellement ouvert une
connexion SMTP et livré les messages :

- e-mail de vérification reçu, lien et jeton extraits puis utilisés ;
- e-mail de réinitialisation reçu, lien et jeton extraits puis utilisés ;
- aucun message n'a été fabriqué côté test.

Ce test valide le transport SMTP et la construction des messages, **pas la délivrabilité d'un
fournisseur externe** (SPF, DKIM, réputation, spam).

### Navigateur réel

Chrome headless + Playwright, viewport desktop 1440 × 1000 :

- connexion au compte de validation ;
- navigation hash `/transactions`, `/analyses`, `/rapports`, `/whatsapp` ;
- modale de correction, modification de description, toast « Opération corrigée » ;
- demande de mot de passe oublié, lecture de l'e-mail, réinitialisation, reconnexion ;
- ouverture d'un lien de vérification, activation, connexion ;
- zéro erreur console hors la réponse `503` volontaire du provider IA désactivé.

Captures conservées localement : `/tmp/bizsense_login.png`, `/tmp/bizsense_dashboard.png`,
`/tmp/bizsense_forgot_sent.png`, `/tmp/bizsense_reset_done.png`,
`/tmp/bizsense_correction_modal.png`, `/tmp/bizsense_correction_done.png`,
`/tmp/bizsense_ai_disabled.png`, `/tmp/bizsense_verify_link.png`.

---

## 6. Scénario métier complet

Exécuté sur PostgreSQL via l'API et l'assistant WhatsApp simulé authentifié :

| Étape | Résultat |
| --- | --- |
| Vente comptant | 15 000 FCFA, confirmée une seule fois. |
| Dépense | 3 000 FCFA, clarification cash demandée, puis confirmée. |
| Vente à crédit | 5 000 FCFA pour Kossi, confirmée. |
| Remboursement | 2 000 FCFA, reste dû 3 000 FCFA. |
| Confirmation rejouée | Aucune nouvelle transaction. |
| Transactions confirmées | **4** : 1 vente cash, 1 dépense, 1 vente à crédit, 1 remboursement. |
| Solde théorique caisse | **14 000 FCFA**. |
| Déclaration | 14 000 FCFA, écart **0**. |
| Clôture | Écart **0 FCFA**. |
| Résumé hebdomadaire | Ventes 20 000, encaissements 17 000, dépenses 3 000, net 14 000, 4 transactions. |
| Correction | Description modifiée + motif, solde et audit cohérents. |
| Analyse IA | **Bloquée** : `503 provider_disabled`, message affiché, rien d'inventé. |
| Explication déterministe | « Combien ai-je vendu ? » → 20 000 FCFA ; « Pourquoi ? » → mouvements réels. |
| Cohérence WhatsApp/Web | 1 conversation, 26 messages, mêmes transactions dans le Web. |

Aucun double comptage observé.

---

## 7. Intégrations externes

### RodiumAI — bloquée

Variables manquantes : `FINANCIAL_ANALYSIS_PROVIDER=rodium`, `RODIUM_API_KEY`, `RODIUM_MODEL`.
Le code appelle une API compatible OpenAI `POST /chat/completions`, avec JSON mode optionnel.
**Aucun appel réel n'a été effectué**, conformément à la règle « pas d'identifiants, pas de test réel ».
Action : fournir une clé et le nom exact du modèle, puis lancer une analyse depuis le Web.

### WhatsApp Cloud API — bloquée

Variables manquantes : `WHATSAPP_PROVIDER=cloud`, `WHATSAPP_VERIFY_TOKEN`,
`WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`.
Le client Graph, la signature HMAC, le téléchargement média et la déduplication sont testés avec
transports simulés. **Aucun message Meta réel n'a été reçu ou envoyé.**
Action : créer l'app Meta, exposer `/webhooks/whatsapp` en HTTPS, s'abonner à `messages`, puis
tester texte, vocal et retry.

### Transcription — bloquée

Variables manquantes : `TRANSCRIPTION_PROVIDER=openai`, `TRANSCRIPTION_API_KEY`,
`TRANSCRIPTION_MODEL` (URL compatible `/audio/transcriptions`).
Le pipeline audio, les plafonds et le provider simulé sont testés. **Aucun audio réel n'a été transcrit.**
Action : fournir une clé OpenAI ou compatible, puis envoyer un vocal WhatsApp.

### E-mail — fonctionnel localement, externe à configurer

Variables : `EMAIL_PROVIDER=smtp`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`,
`SMTP_FROM`, `SMTP_STARTTLS`, `SMTP_SSL`, `FRONTEND_APP_URL`.
Le mode `console` est réservé au développement ; en `APP_ENV=production`, le backend refuse de
démarrer sans `EMAIL_PROVIDER=smtp`, `SMTP_HOST` et `SMTP_FROM`. Un fournisseur SMTP externe doit
encore être choisi et testé pour la délivrabilité réelle.

### PostgreSQL — validé

Variables : `DATABASE_URL=postgresql+psycopg://...`.
Migrations et parcours API validés sur PostgreSQL 16. La suite automatisée reste exécutée sur SQLite
pour l'isolation ; le schéma et les parcours critiques ont été exercés sur PostgreSQL.

---

## 8. Sécurité et limites restantes

- Les jetons d'accès portent désormais une empreinte du mot de passe : un reset invalide les
  sessions émises après ce changement.
- Les réponses « renvoyer vérification » et « mot de passe oublié » sont génériques.
- L'inscription d'un e-mail déjà utilisé renvoie encore `409` : énumération possible à l'inscription.
- Rate limiting en mémoire, non partagé entre plusieurs workers ; un Redis reste nécessaire.
- Jetons stockés en `localStorage` ; cookies `httpOnly` recommandés en production.
- Pas de sauvegarde/restauration, TLS, supervision ni rotation de secrets automatisée.
- Pas de test mobile, pas de test de charge, pas de test de concurrence multi-process.
- Le résumé hebdomadaire n'est pas encore envoyé automatiquement sur WhatsApp (aucun scheduler).
- La liaison automatique WhatsApp ↔ compte Web existant reste volontairement absente.

---

## 9. Commandes de reproduction

```bash
# Tests backend
cd backend
BIZ_TEST_DB_PATH=/tmp/bizsense-tests.db .venv/bin/python -m pytest -q

# Frontend
cd ..
npm test
npm run build

# PostgreSQL + migrations
docker run -d --name bizsense-validation-db \
  -e POSTGRES_DB=bizsense -e POSTGRES_USER=bizsense -e POSTGRES_PASSWORD=bizsense \
  -p 127.0.0.1:5436:5432 postgres:16-alpine
cd backend
DATABASE_URL=postgresql+psycopg://bizsense:bizsense@127.0.0.1:5436/bizsense \
  .venv/bin/alembic upgrade head
DATABASE_URL=postgresql+psycopg://bizsense:bizsense@127.0.0.1:5436/bizsense \
  .venv/bin/alembic downgrade base
DATABASE_URL=postgresql+psycopg://bizsense:bizsense@127.0.0.1:5436/bizsense \
  .venv/bin/alembic upgrade head
```

---

## 10. Conclusion

La présentation du 25 novembre peut s'appuyer sur un parcours local complet et vérifié, avec des
statuts d'intégration honnêtes. Les trois intégrations externes ne doivent pas être présentées comme
opérationnelles tant que leurs identifiants n'ont pas été fournis et testés.
