# BizSense AI — Audit du projet

**Date :** 2026-11-24
**Périmètre :** frontend React/Vite, backend FastAPI/SQLAlchemy/Alembic, tests, configuration.
**Méthode :** lecture du code, recherche d'usages, exécution des tests et du build. Aucune
suppression n'a été faite sur la seule base d'une intuition.

---

## 1. À conserver

| Élément | Preuve / raison |
| --- | --- |
| Moteur financier (`financial_rules`, `confirmation_service`, `sale_service`, `receivable_service`, `reconciliation_service`) | Règles XOF en entiers, idempotence, plafond de remboursement, soldes théoriques, clôtures immuables. Couvert par les tests des phases 2 à 4. |
| Isolation multi-tenant et RBAC (`authorization_service`, `core/rbac.py`, dépendances API) | Chaque route vérifie l'appartenance au commerce ; `require_permission` protège les routes sensibles. Tests d'isolation présents. |
| Journal d'audit append-only (`AuditLog`, `record_audit`) | Les mutations financières et les corrections écrivent une trace avant/après. |
| Snapshot financier IA (`financial_snapshot_service`) | Déterministe, hashé, minimise les données envoyées au provider, refuse les références inconnues. |
| Abstraction des providers (`financial_analysis_provider*`, `transcription/base.py`, `messaging/base.py`) | Permet de changer Rodium/OpenAI/WhatsApp sans réécrire les services métier. |
| Pipeline conversationnel (`message_processor`, `conversation_service`, `sale_conversation_service`) | Texte, audio, clarifications, confirmations, expiration, déduplication par `external_message_id`. |
| Catalogue et ventes | CRUD produits/catégories, ventes en attente, confirmation atomique, annulation limitée au pending. |
| Migration Alembic unique jusqu'à `0008_p0_ai_analyses` | `alembic heads` renvoie un seul head ; les migrations s'appliquent sur une base neuve. |

## 2. À simplifier

| Élément | Constat | Action |
| --- | --- | --- |
| `src/components/FormScreen.jsx` | Composant exporté, jamais importé (recherche `FormScreen` hors fichier : 0 résultat). | Supprimé. |
| `src/components/PeriodSelect.jsx` | Composant exporté, jamais importé ; les pages utilisent `Segmented` ou des champs date. | Supprimé. |
| Duplication `_resolve_business_id` | Le même helper existe dans plusieurs routes (`ai_analyses`, `reconciliations`, `reports`, `financial_accounts`, `sales`, `simulate`). | Conservé pour ce lot : factorisation sûre mais non prioritaire face à l'échéance. À extraire dans `api/deps.py`. |
| Gestion d'erreur provider dupliquée | Deux blocs quasi identiques dans `financial_analysis_service.explain_reconciliation`. | Conservé ; une factorisation toucherait la logique d'idempotence sensible. |
| `WebhookEvent` | Modèle présent, non utilisé par le flux actuel (la déduplication repose sur `Message.external_message_id`). | Conservé comme socle d'audit technique ; ne pas supprimer sans migration. |
| `docs/SECURITY_AND_ACCESS.md` | Affirme encore l'absence de RBAC. | À mettre à jour (document historique). |
| Anciens documents `MVP_*` | Certains décrivent l'état d'une phase antérieure. | Conservés comme historique ; le présent audit et `MVP_SUBMISSION_STATUS.md` font foi. |

## 3. À corriger

### Corrigé dans ce lot

| Problème | Preuve initiale | Correction |
| --- | --- | --- |
| Provider IA désactivé classé `provider_error` | `external_call_attempted = True` avant `analyze()` alors que le provider `none` ne fait aucun appel. | Drapeau calculé à partir du provider réel ; test de reprise avec la même clé. |
| WhatsApp réel non implémenté | Webhook `503`/`not_implemented`. | Vérification de signature HMAC, parsing Meta, texte/audio, déduplication, envoi Graph API, statut sans secret. |
| Aucune correction d'opération confirmée | `cancel_sale` refuse une vente confirmée ; aucune route de correction. | `POST /api/transactions/{id}/correct` avec delta de solde atomique et audit. |
| L'assistant ne répond pas aux questions | « Combien ai-je vendu ? » demandait un montant. | Intentions de consultation déterministes (ventes, dépenses, solde, pourquoi, résumé). |
| Pas de résumé hebdomadaire serveur | Les rapports étaient calculés uniquement côté navigateur. | `GET /api/reports/weekly-summary`, affiché dans Rapports et Analyses. |
| IA non branchée au Web | Aucun appel `/api/ai` côté frontend. | Écran Analyses : lancement sur la dernière clôture, faits/hypothèses/données manquantes, historique. |
| UI WhatsApp trompeuse | « Cloud API non connecté » figé, exemples non fonctionnels. | Statut réel via `/api/whatsapp/status`, exemples compatibles avec les intentions implémentées. |

### Restant à corriger (hors périmètre de ce lot)

| Problème | Impact | Recommandation |
| --- | --- | --- |
| Livraison e-mail de vérification | Traitée : SMTP réel + mode console ; fournisseur externe à tester. | Tester SPF/DKIM et la délivrabilité avant pilote. |
| Récupération de mot de passe | Traitée : jeton à usage unique, expiration, réponses génériques. | Tester avec un SMTP externe. |
| PostgreSQL | Migrations et scénario API validés sur PostgreSQL 16 ; concurrence multi-process reste à prouver. | Tests de concurrence et de charge. |
| Liaison WhatsApp ↔ compte Web absente | Un premier contact crée un espace distinct. | Procédure de appairage explicite (code à usage unique), jamais une liaison par simple numéro. |
| JWT en `localStorage` | Vol de session en cas de XSS. | Cookie `httpOnly`/`Secure`/`SameSite`, révocation. |
| Rate limiting en mémoire | Contournable en multi-instance. | Stockage partagé. |
| Listes non paginées | Dégradation à volume élevé. | Curseur + agrégats serveur. |
| Sauvegardes/restauration absentes | Perte de données irréversible. | Politique testée avant pilote. |

## 4. À supprimer (avec preuve)

| Fichier | Preuve de non-utilisation | Conséquence |
| --- | --- | --- |
| `src/components/FormScreen.jsx` | `grep -rn "FormScreen" src` ne renvoie que sa définition. Aucun import statique ou dynamique. | Aucune page ne l'utilise ; suppression sans effet fonctionnel. |
| `src/components/PeriodSelect.jsx` | `grep -rn "PeriodSelect" src` ne renvoie que sa définition. | Aucune page ne l'utilise ; suppression sans effet fonctionnel. |

Aucun autre fichier n'a été supprimé. Les dépendances npm et Python n'ont pas été modifiées.

---

## 5. Cartographie rapide

### Backend

- `app/api/routes/` : auth, ventes, transactions, comptes, créances, clôtures, rapports,
  IA, audit, webhook WhatsApp, simulation.
- `app/services/` : règles financières, confirmation, ventes, créances, comptes, clôtures,
  snapshot, analyses IA, résumé hebdomadaire, réponses de consultation, audit.
- `app/integrations/whatsapp_cloud.py` : Graph API (envoi, téléchargement média, signature).
- `app/transcription/` : interface + provider OpenAI-compatible + provider simulé.
- `app/messaging/` : interface + provider simulé ; provider Cloud séparé.
- `app/models/` : utilisateurs, commerces, identités WhatsApp, conversations, messages,
  catalogue, ventes, finances, comptes, clôtures, analyses IA, audit.

### Frontend

- `src/pages/` : Overview, Transactions, Credits, Reconciliation, Insights, Reports,
  WhatsApp, Catalogue, Settings, Auth.
- `src/lib/store.jsx` : session, chargement des données, mutations, mode démo/réel.
- `src/lib/api.js` : client typé par domaine (auth, catalogue, ventes, comptes, créances,
  clôtures, transactions, IA, rapports, WhatsApp).
- `src/lib/adapters.js` : mapping backend → vues, sans recalcul métier.
- `src/components/` : shell, modales (ajout, remboursement, correction), UI, icônes.

### Tests

- 31 fichiers backend, **329 tests** collectés, SQLite isolé via `BIZ_TEST_DB_PATH`.
- 36 tests frontend `node --test` sur les adaptateurs, le client HTTP et les métriques.
- Tests navigateur Chrome headless exécutés le 24/11/2026 (connexion, reset, correction, pages).
- PostgreSQL 16 exercé : migrations montantes/descendantes et scénario API complet.
- Aucun appel Meta, Rodium ou transcription réelle sans identifiants.
