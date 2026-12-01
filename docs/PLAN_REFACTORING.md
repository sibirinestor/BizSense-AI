# Plan de refactoring — BizSense AI

**Date :** 29 novembre 2026
**Référence :** `docs/AUDIT_TECHNIQUE_COMPLET.md`
**Principe :** lots courts, indépendants, vérifiables, sans changement du périmètre fonctionnel validé.

---

## 1. Règles du chantier

- Aucune réécriture globale.
- Aucun changement de règle métier, de contrat public ou de migration sans justification et validation.
- Le lot 0026 Stocks & Suppliers reste en base, non exposé dans le MVP.
- `WeeklyAccount.expected_balance` et `WeeklyAccount.gap` restent les champs canoniques ; leurs alias restent cohérents.
- Un écart non calculable reste `null`, jamais `0`.
- Toute écriture financière reste soumise à confirmation.
- Chaque lot doit avoir un test ciblé avant/après et un résultat vérifiable.
- Aucun commit, push, déploiement ou accès production pendant le chantier.

---

## 2. Vue d'ensemble des lots

| Lot | Sujet | Priorité | Risque | Dépendance | État |
|---|---|---|---|---|---|
| 1 | Résolution unique du commerce tenant | Haute | Moyen | Aucune | Terminé |
| 2 | Normalisation UTC unique | Moyenne | Moyen | Aucune | Terminé |
| 3 | Suppression du `get_db` dupliqué | Basse | Faible | Aucune | Terminé |
| 4 | Contrats explicites entre services | Moyenne | Moyen | Lots 1–2 | Terminé |
| 5 | Cohérence du résumé hebdomadaire frontend | Moyenne | Faible | Aucune | Terminé |
| 6 | Scoping unique des listes multi-tenant | Moyenne | Moyen | Lot 1 | À planifier |
| 7 | Découpage du pipeline conversationnel | Moyenne | Élevé | Tests de caractérisation | À planifier |
| 8 | Découpage du store frontend | Moyenne | Moyen | Lot 5 | À planifier |
| 9 | Observabilité et diagnostic | Moyenne | Faible | Aucune | À planifier |
| 10 | Tests PostgreSQL bloquants | Haute | Faible | Environnement dédié | À planifier |
| 11 | Validation Meta en sandbox | Haute | Moyen | Identifiants Meta | Bloqué |

---

## 3. Lots réalisés

### Lot 1 — Résolution unique du commerce tenant

**Problème.** Dix routeurs définissaient leur propre `_resolve_business_id`, avec des variantes de vérification et de message d'erreur.

**Fichiers.**

- `backend/app/services/authorization_service.py`
- `backend/app/api/routes/sales.py`
- `backend/app/api/routes/categories.py`
- `backend/app/api/routes/ai_analyses.py`
- `backend/app/api/routes/products.py`
- `backend/app/api/routes/reconciliations.py`
- `backend/app/api/routes/receivables.py`
- `backend/app/api/routes/customers.py`
- `backend/app/api/routes/reports.py`
- `backend/app/api/routes/transactions.py`
- `backend/app/api/routes/financial_accounts.py`

**Changement.** Ajout de `resolve_business_id(db, user, business_id)` : un identifiant explicite est vérifié via `require_business_access`, sinon le premier commerce possédé est retenu ; absence de commerce et commerce inexistant renvoient le même 404. Suppression des helpers locaux et adaptation des imports.

**Critères d'acceptation.**

- Les 10 routeurs utilisent la fonction commune.
- Aucun helper `_resolve_business_id` ne subsiste.
- Les tests d'isolation, de RBAC et de routes passent.
- Aucun changement de contrat HTTP.

**Vérification.** 99 tests ciblés réussis.

---

### Lot 2 — Normalisation UTC unique

**Problème.** Dix services recopiaient `_as_utc`, avec des différences de traitement entre dates naïves SQLite et dates aware PostgreSQL.

**Fichiers.**

- `backend/app/core/time_utils.py` (nouveau)
- `backend/app/services/receivable_service.py`
- `backend/app/services/financial_account_service.py`
- `backend/app/services/whatsapp_link_service.py`
- `backend/app/services/phone_verification_service.py`
- `backend/app/services/whatsapp_onboarding_service.py`
- `backend/app/services/financial_integrity.py`
- `backend/app/services/transaction_service.py`
- `backend/app/services/financial_snapshot_service.py`
- `backend/app/services/whatsapp_access_service.py`
- `backend/app/services/confirmation_service.py`

**Changement.** `as_utc` normalise une date naïve en UTC et convertit une date aware via `astimezone(timezone.utc)`. Les appels `_as_utc` sont renommés.

**Critères d'acceptation.**

- Une seule implémentation de normalisation UTC.
- Les expirations, reprises et comparaisons de dates restent identiques.
- Les tests comptes/créances/snapshots/WhatsApp passent.

**Vérification.** 133 réussis, 2 ignorés.

---

### Lot 3 — Suppression du `get_db` dupliqué

**Problème.** `db/session.py` redéfinissait `get_db`, déjà fourni par `api/deps.py`.

**Fichier.** `backend/app/db/session.py`

**Changement.** Suppression de la fonction et de l'import `Generator` devenu inutile. `engine`, `SessionLocal` et `init_db` sont inchangés.

**Critères d'acceptation.**

- Aucune référence à `app.db.session.get_db`.
- La dépendance utilisée par les routes reste `app.api.deps.get_db`.
- Compilation et suite complète réussies.

**Vérification.** Compilation OK ; suite complète réussie.

---

### Lot 4 — Contrats explicites entre services

**Problème.** Des helpers préfixés `_` étaient importés par d'autres modules, et les tests monkeypatchaient ces noms privés.

**Fichiers.**

- `backend/app/services/confirmation_service.py`
- `backend/app/services/transaction_service.py`
- `backend/app/services/sale_service.py`
- `backend/app/services/sale_conversation_service.py`
- `backend/app/services/db_locking.py`
- `backend/app/tests/test_phase2_confirmation.py`
- `backend/app/tests/test_phase2_integration.py`
- `backend/app/tests/test_phase3_task3_conversation_pipeline.py`

**Changement.**

- `_apply_operation_to_accounts` → `apply_operation_to_accounts`
- `_compute_line_total` → `compute_line_total`
- `_recompute_totals` → `recompute_totals`
- Docstring ajoutée sur la primitive partagée.
- Cibles de monkeypatch mises à jour.

**Critères d'acceptation.**

- Aucun ancien nom privé ne subsiste.
- Les calculs et les messages restent identiques.
- Les tests de confirmation, d'intégration et de pipeline passent.

**Vérification.** 103 tests ciblés réussis ; aucun ancien nom trouvé.

---

### Lot 5 — Cohérence du résumé hebdomadaire frontend

**Problème.**

1. `isCurrentWeek` était figé à `true`, y compris pour les archives de démonstration.
2. Après une clôture, `weeklySummary` n'était pas rechargé.
3. `Insights.jsx` entretenait un état local concurrent du store.

**Fichiers.**

- `src/lib/store.jsx`
- `src/pages/Insights.jsx`
- `src/pages/Reconciliation.jsx`

**Changement.**

- `isCurrentWeek: week.current`.
- Rechargement de `fetchWeeklySummary()` après clôture, sans transformer un échec de rafraîchissement en échec de clôture.
- Suppression de l'état local `weekly` dans `Insights`, utilisation de `weeklySummary`.

**Critères d'acceptation.**

- Le mode réel reste sur la semaine courante.
- Une archive de démonstration n'est plus marquée comme semaine courante.
- Le résumé affiché après clôture correspond à l'état enregistré.
- Les tests frontend et le build passent.

**Vérification.** 176 tests réussis, build réussi (133 modules), E2E 20/20.

---

## 4. Lots à planifier

### Lot 6 — Scoping unique des listes multi-tenant

**Objectif.** Factoriser le motif « vérifier `business_id` sinon filtrer sur les commerces de l'utilisateur » sans introduire de repository générique.

**Approche.**

- Identifier les endpoints de liste concernés.
- Extraire un helper de construction de requête ou de résolution de périmètre.
- Ajouter des tests d'isolation sur chaque endpoint migré.
- Migrer un endpoint à la fois.

**Critères d'acceptation.** Aucun endpoint ne peut retourner une ligne d'un autre commerce ; les contrats de pagination/tri restent identiques.

**Risque.** Moyen. Ne pas modifier les règles de tri ni les réponses.

---

### Lot 7 — Découpage du pipeline conversationnel

**Objectif.** Réduire `message_processor.py` sans changer les parcours.

**Approche.**

1. Écrire des tests de caractérisation des parcours critiques : vente cash, vente crédit, dépense, remboursement, clarification, confirmation, annulation, correction, audio indisponible.
2. Extraire d'abord les fonctions pures (normalisation, détection d'intention, construction de messages).
3. Extraire ensuite les handlers de confirmation/annulation.
4. Laisser le routage et le transport dans le module d'origine.

**Critères d'acceptation.** Les 56 tests assistant et les tests de conversation restent verts ; aucun changement de texte utilisateur ni d'ordre des opérations.

**Risque.** Élevé. Ne pas commencer sans filet de tests.

---

### Lot 8 — Découpage du store frontend

**Objectif.** Séparer auth, données financières, rapports et mode démo.

**Approche.** Extraire des hooks par domaine en conservant l'API du contexte ; migrer les pages progressivement ; garder les tests existants.

**Critères d'acceptation.** Aucune page ne change de comportement ; build et tests verts.

**Risque.** Moyen.

---

### Lot 9 — Observabilité

**Objectif.** Rendre les incidents diagnosticables.

**Approche.**

- Request ID propagé dans les logs et les réponses d'erreur.
- Logs structurés (JSON) pour les webhooks, confirmations et erreurs IA.
- Métriques de latence, taux d'erreur et files de reprise.
- Ne jamais journaliser de secret, de token ni de message brut.

**Critères d'acceptation.** Un incident webhook peut être suivi de la réception à la réponse sans exposer de donnée sensible.

---

### Lot 10 — Tests PostgreSQL bloquants

**Objectif.** Exécuter réellement les tests de concurrence et de migration PostgreSQL.

**Approche.** Provisionner une base de test isolée, définir `BIZSENSE_TEST_POSTGRES_URL` uniquement dans l'environnement de test, exécuter la suite dédiée en CI, puis la rendre bloquante.

**Critères d'acceptation.** Les tests `SELECT ... FOR UPDATE`, migrations et concurrence passent sur PostgreSQL 16 ; aucun accès production.

**Risque.** Faible si la base est isolée.

---

### Lot 11 — Validation Meta en sandbox

**Objectif.** Prouver le premier envoi et la première réception réels.

**Approche.** Utiliser un numéro de test Meta, configurer token, phone number ID, app secret et verify token, envoyer un message texte, vérifier la signature, la déduplication et la réponse.

**Critères d'acceptation.** Un message réel est reçu, traité et acquitté ; un doublon n'est pas enregistré deux fois.

**État.** Bloqué par l'absence des identifiants Meta.

---

## 5. Ordre recommandé

1. Lot 6 (scoping) — faible risque, fort effet préventif.
2. Lot 10 (PostgreSQL) — sécurise les invariants de concurrence.
3. Lot 9 (observabilité) — nécessaire avant d'optimiser.
4. Lot 7 (pipeline) — après caractérisation.
5. Lot 8 (store) — après stabilisation frontend.
6. Lot 11 (Meta) — dès que les identifiants sont disponibles.

---

## 6. Critères d'acceptation globaux

- Aucune régression fonctionnelle sur les parcours validés.
- Aucune fuite de données entre commerçants.
- Aucun double enregistrement d'une opération.
- Confirmation obligatoire respectée.
- `expected_balance` et `gap` cohérents ; `gap = null` si non calculable.
- Compatibilité SQLite et PostgreSQL lorsque prévue.
- Aucun ajout de dépendance non justifié.
- Aucune exposition de 0026 dans les interfaces ou intentions.
- Documentation mise à jour à chaque lot.

---

## 7. Hors périmètre

- Réécriture globale du backend ou du frontend.
- Ajout d'une couche repository générique.
- Réintroduction de Stocks & Suppliers dans le MVP.
- Modification des règles de calcul financier.
- Changement des contrats publics sans versionnement.
- Optimisations non mesurées.
