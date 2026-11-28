# BizSense AI — Changelog de refactoring

**Date :** 2026-11-24
**Principe :** lots courts, vérifiés après chaque étape. Aucune règle financière validée n'a été
modifiée. Aucune migration historique n'a été supprimée.

---

## Lot 1 — Audit et nettoyage

### Supprimés
- `src/components/FormScreen.jsx` : aucune référence hors définition.
- `src/components/PeriodSelect.jsx` : aucune référence hors définition.

### Vérifications
- `grep -rn "FormScreen|PeriodSelect" src` : seules les définitions apparaissaient.
- `npm test` : 36/36.
- `npm run build` : succès.

---

## Lot 2 — Correction IA et réponses de consultation

### Backend
- `app/services/financial_analysis_service.py`
  - `external_call_attempted` n'est plus forcé à `True` avant l'appel.
  - Le provider `none` reste une erreur **pré-appel** (`provider_disabled`) et la même clé
    d'idempotence peut être reprise après configuration.
- `app/services/assistant_insights.py` (nouveau)
  - Réponses déterministes aux questions : ventes (jour/semaine), dépenses, solde théorique,
    explication des mouvements, résumé hebdomadaire.
  - Aucune cause inventée : « pourquoi » liste les mouvements et les crédits, pas un motif.
- `app/services/message_processor.py`
  - Les questions de consultation sont traitées **avant** l'extraction financière, uniquement
    hors confirmation en attente.
- `app/tests/test_phase5_p0_ai_idempotency.py`
  - Test : provider désactivé → `provider_disabled` → reprise même clé → succès.
- `app/tests/test_phase6_weekly_and_assistant.py` (nouveau)
  - 5 tests : agrégats, isolation, questions ventes/solde/pourquoi, non-régression du pipeline.

---

## Lot 3 — Correction traçable d'une opération

### Backend
- `app/schemas/transaction.py` : `TransactionCorrection` (montant/catégorie/description + motif).
- `app/services/transaction_service.py` (nouveau)
  - Types corrigeables : dépenses, stock, fournisseur, retrait, ventes cash/momo non liées,
    transfert interne.
  - Refus des opérations liées à une vente/créance et des statuts non confirmés.
  - Ajustement atomique du solde source/destination + audit `transaction.correct`
    avec avant/après et motif.
- `app/api/routes/transactions.py` : `POST /api/transactions/{id}/correct`
  (`FINANCE_WRITE`, isolation par commerce).
- `app/tests/test_phase6_transaction_correction.py` (nouveau)
  - 5 tests : solde + audit, refus vente liée, isolation, motif obligatoire/no-op, transfert.

### Frontend
- `src/lib/api.js` : `transactionsApi.correct`.
- `src/lib/store.jsx` : `correctTransaction`.
- `src/components/modals.jsx` : modale de correction avec motif obligatoire.
- `src/pages/Transactions.jsx` : action « Corriger » sur les opérations éligibles (mode réel).

---

## Lot 4 — Analyse IA dans le Web

### Frontend
- `src/lib/api.js` : `aiApi.list`, `aiApi.explain`.
- `src/lib/store.jsx` : chargement des analyses, `runAnalysis`.
- `src/pages/Insights.jsx`
  - Bouton « Analyser la dernière clôture ».
  - Affichage du résumé, des faits vérifiés (référence + montant), des hypothèses, des données
    manquantes, des recommandations, de la confiance et de l'historique.
  - Message explicite si le provider est désactivé (503), sans analyse inventée.

---

## Lot 5 — Résumé hebdomadaire

### Backend
- `app/services/weekly_summary_service.py` (nouveau)
  - Agrégats serveur : ventes cash/momo/crédit, remboursements, dépenses, stock, fournisseur,
    retrait, transfert, encaissements/décaissements, net.
  - Comptes théoriques, clôtures de la semaine, écarts, créances ouvertes/en retard.
  - Jours sans transaction, opérations non affectées/non catégorisées, clôtures incomplètes.
  - Rappel explicite : chiffre d'affaires ≠ trésorerie ≠ bénéfice.
- `app/api/routes/reports.py` : `GET /api/reports/weekly-summary`.
- `app/tests/test_phase6_weekly_and_assistant.py` : agrégats et isolation.

### Frontend
- `src/lib/api.js` : `reportsApi.weeklySummary`.
- `src/lib/store.jsx` : `fetchWeeklySummary`, état `weeklySummary`.
- `src/pages/Insights.jsx` : section « Résumé hebdomadaire · serveur ».
- `src/pages/Reports.jsx` : totaux serveur et soldes/écarts dans l'historique.

---

## Lot 6 — WhatsApp Cloud API et audio

### Backend
- `app/integrations/whatsapp_cloud.py` (nouveau)
  - Envoi texte Graph API.
  - Téléchargement média en deux étapes avec jeton serveur, plafond de taille, HTTPS obligatoire.
  - Vérification `X-Hub-Signature-256` en temps constant.
- `app/api/routes/whatsapp_webhook.py`
  - Vérification Meta (challenge en texte brut).
  - Signature obligatoire ; refus 403 si absente/invalide.
  - Parsing `entry[].changes[].value.messages[]`.
  - Texte, audio (téléchargé puis transcrit), type non supporté → réponse claire.
  - Déduplication via `external_message_id` (contrainte unique + vérification applicative).
  - Association à une identité WhatsApp avec `phone_number_id`.
- `app/api/routes/whatsapp_status.py` : statut public sans secret.
- `app/core/config.py` + `backend/.env.example` : version Graph, base URL, timeout.
- `app/main.py` : validation production cohérente pour `cloud` **et** `meta`.
- `app/services/message_processor.py` : accepte des octets audio déjà téléchargés (webhook),
  sans exposer cette entrée à la route de simulation.
- `app/services/conversation_service.py` : conserve `phone_number_id` sur l'identité.
- `app/tests/test_phase6_whatsapp_webhook.py` (nouveau)
  - 6 tests : challenge, signature, texte, doublon, audio + confirmation, type non supporté,
    statut authentifié sans fuite de secret.
- `app/tests/test_phase6_whatsapp_cloud.py` (nouveau)
  - 5 tests : envoi Graph, erreur sans fuite, téléchargement média, plafond de taille, signature.

### Frontend
- `src/lib/api.js` : `whatsappApi.status`.
- `src/lib/store.jsx` : statut du canal.
- `src/pages/WhatsApp.jsx` : bandeau dynamique Cloud API / simulation, exemples compatibles.

---

## Lot 7 — Authentification complète et validation PostgreSQL

### Backend
- `app/services/email_service.py` (nouveau) : SMTP réel avec `smtplib`, mode console explicite,
  aucun secret journalisé.
- `app/api/routes/auth.py` :
  - envoi de l'e-mail de vérification à l'inscription et au renvoi ;
  - `POST /api/auth/forgot-password` et `POST /api/auth/reset-password` ;
  - jetons de reset liés à l'empreinte du mot de passe (usage unique) ;
  - révocation des JWT émis avant un reset ;
  - réponses génériques anti-énumération pour renvoi et mot de passe oublié.
- `app/core/security.py` : empreinte `pwd` dans les jetons d'accès ; vérification dans `deps.py`.
- `app/core/config.py` : TTL vérification/reset, configuration SMTP, URL frontend.
- `app/schemas/auth.py` : `ForgotPasswordRequest`, `ResetPasswordRequest`.
- `alembic/env.py` : table `alembic_version` élargie à 128 caractères avant migration PostgreSQL.
- `alembic/versions/0001...`, `0003...`, `0006...` : rollbacks PostgreSQL corrigés.
- `app/services/transaction_extraction.py` + `message_processor.py` : une nouvelle opération
  complète remplace une clarification en attente au lieu de fusionner les textes.

### Frontend
- `src/pages/Auth.jsx` : écrans mot de passe oublié / réinitialisation, prise en charge de
  `?verify_token=` et `?reset_token=`, textes d'aide actualisés.
- `src/lib/api.js` : `forgotPassword`, `resetPassword`.
- `src/lib/apiClient.js` : traduction des erreurs de reset.
- `src/pages/Insights.jsx` : mouvement net aligné sur le backend (remboursements inclus).

### Tests
- `test_phase7_auth_email_reset.py` (7 tests) : e-mails, reset, replay, révocation, anti-énumération.
- `test_phase7_email_service.py` (3 tests) : console, SMTP, configuration incomplète.
- `test_phase7_scenario_flow.py` (2 tests) : scénario complet sans double comptage, nouvelle
  opération après clarification.

---

## Fichiers modifiés / créés

**Backend modifiés :** `app/main.py`, `app/core/config.py`, `app/api/routes/transactions.py`,
`app/api/routes/whatsapp_webhook.py`, `app/schemas/conversation.py`,
`app/schemas/transaction.py`, `app/services/message_processor.py`,
`app/services/conversation_service.py`, `app/services/financial_analysis_service.py`,
`app/tests/test_phase5_p0_ai_idempotency.py`.

**Backend créés :** `app/integrations/whatsapp_cloud.py`,
`app/services/weekly_summary_service.py`, `app/services/assistant_insights.py`,
`app/services/activity_aggregator.py`, `app/services/transaction_service.py`,
`app/services/email_service.py`, `app/api/routes/reports.py`, `app/api/routes/whatsapp_status.py`,
trois fichiers de tests phase 6 et trois fichiers de tests phase 7.

**Frontend modifiés :** `src/lib/api.js`, `src/lib/store.jsx`, `src/lib/adapters.js`,
`src/components/modals.jsx`, `src/pages/Transactions.jsx`, `src/pages/Insights.jsx`,
`src/pages/Reports.jsx`, `src/pages/WhatsApp.jsx`.

**Frontend supprimés :** `src/components/FormScreen.jsx`,
`src/components/PeriodSelect.jsx`.

**Documentation :** `README.md`, `backend/.env.example`, ce changelog, `PROJECT_AUDIT.md`,
`INTEGRATIONS_STATUS.md`, `MVP_SUBMISSION_STATUS.md`.

---

## Vérifications finales

| Commande | Résultat |
| --- | --- |
| `BIZ_TEST_DB_PATH=/tmp/... .venv/bin/python -m pytest -q` | **329 tests collectés, tous passés** |
| `npm test` | **36 pass, 0 fail** |
| `npm run build` | **succès**, 61 modules |
| `alembic heads` | `0008_p0_ai_analyses` (aucune migration ajoutée) |
| PostgreSQL 16 : upgrade / downgrade / upgrade | **succès** |
| Navigateur Chrome headless | **parcours validés**, aucune erreur console hors 503 IA attendu |

**Non exécuté :** appels Rodium réels, appels Meta réels, transcription réelle, SMTP externe.
Ces points sont documentés dans `INTEGRATIONS_STATUS.md` et `FINAL_VALIDATION_REPORT.md`.
