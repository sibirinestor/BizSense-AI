# Rapport de refactoring — BizSense AI

**Date :** 29 novembre 2026
**Périmètre exécuté :** lots 1 à 5 du `docs/PLAN_REFACTORING.md`.
**Principe respecté :** aucune règle métier, route publique, migration ou interface du MVP n'a été modifiée.

---

## 1. Résumé des changements réellement réalisés

| Lot | Changement | Fichiers | Résultat |
|---|---|---|---|
| 1 | Résolution unique du commerce tenant | 1 service + 10 routeurs | 99 tests ciblés réussis |
| 2 | Normalisation UTC unique | 1 module + 10 services | 133 réussis, 2 ignorés |
| 3 | Suppression du `get_db` dupliqué | `db/session.py` | Compilation + suite complète |
| 4 | Contrats explicites entre services | 5 services + 3 tests | 103 tests ciblés réussis |
| 5 | Cohérence du résumé hebdomadaire | 3 fichiers frontend | 176 tests, build, E2E 20/20 |

Aucune dépendance ajoutée. Aucune migration créée. La tête Alembic reste `0026_suppliers_stock`.

---

## 2. Détail des lots

### 2.1 Lot 1 — Résolution unique du commerce tenant

**Problème.** Dix routeurs dupliquaient la même résolution : vérifier un `business_id` explicite, sinon prendre le premier commerce de l'utilisateur. Les messages et les imports variaient.

**Modification.**

- Ajout de `resolve_business_id` dans `backend/app/services/authorization_service.py`.
- Suppression des helpers `_resolve_business_id` dans :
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
- Adaptation des imports.

**Justification.** Une seule implémentation d'autorisation réduit le risque qu'une route future applique une vérification différente. Le comportement reste identique : 404 identique pour un commerce absent ou non possédé, sans révéler son existence.

**Fichiers de test exécutés.** Routes, isolation, RBAC, ventes, rapports, créances, réconciliations, transactions, comptes financiers.

**Résultat.** `99 passed`, exit 0.

---

### 2.2 Lot 2 — Normalisation UTC unique

**Problème.** Dix services recopiaient `_as_utc`. Les variantes pouvaient traiter différemment une date naïve (SQLite) et une date aware (PostgreSQL), notamment pour les expirations et la reprise WhatsApp.

**Modification.**

- Création de `backend/app/core/time_utils.py` :

```python
def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
```

- Suppression des copies dans :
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
- Renommage des appels `_as_utc` → `as_utc`.

**Justification.** Une seule règle de normalisation temporelle, identique entre SQLite et PostgreSQL. Aucun calcul financier n'est modifié.

**Résultat.** `133 passed, 2 skipped`, exit 0.

---

### 2.3 Lot 3 — Suppression du `get_db` dupliqué

**Problème.** `backend/app/db/session.py` définissait un `get_db` local, alors que `backend/app/api/deps.py` fournit la dépendance utilisée par les routes.

**Modification.** Suppression de la fonction et de l'import `Generator`. `engine`, `SessionLocal`, `init_db`, le pool et les réglages SQLite/PostgreSQL sont inchangés.

**Justification.** Éviter deux comportements de cycle de vie de session.

**Vérification.** `grep` : aucune référence restante à `app.db.session.get_db`. Compilation Python réussie.

---

### 2.4 Lot 4 — Contrats explicites entre services

**Problème.** Des fonctions préfixées `_` étaient importées par d'autres modules et monkeypatchées par les tests. Le contrat réel était implicite.

**Modification.**

| Ancien nom | Nouveau nom | Fichiers |
|---|---|---|
| `_apply_operation_to_accounts` | `apply_operation_to_accounts` | `confirmation_service.py`, `transaction_service.py`, `sale_service.py` |
| `_compute_line_total` | `compute_line_total` | `sale_service.py`, `sale_conversation_service.py` |
| `_recompute_totals` | `recompute_totals` | `sale_service.py`, `sale_conversation_service.py` |

- `db_locking.py` : référence documentaire mise à jour.
- Tests : cibles de monkeypatch renommées dans `test_phase2_confirmation.py`, `test_phase2_integration.py` et `test_phase3_task3_conversation_pipeline.py`.

**Justification.** Rendre explicite ce qui est déjà partagé, sans déplacer la logique ni changer les calculs. Une extraction plus large de `_apply_operation_to_accounts` a été écartée : ses dépendances (comptes, clients, créances, erreurs d'intégrité) et les tests qui la monkeypatchment rendent l'extraction plus risquée que le bénéfice immédiat.

**Vérification.** Aucun ancien nom trouvé. `103 passed`, exit 0.

---

### 2.5 Lot 5 — Cohérence du résumé hebdomadaire frontend

**Problème 1.** `src/lib/store.jsx` renvoyait `isCurrentWeek: true` en dur, y compris pour les états archivés de démonstration.

**Modification.**

```diff
-    isCurrentWeek: true,
+    isCurrentWeek: week.current,
```

**Problème 2.** `src/pages/Reconciliation.jsx` ne rechargeait pas le résumé après une clôture.

**Modification.** Après succès de `closeAccount`, appel de `fetchWeeklySummary()`. Un échec de ce seul rechargement affiche un message explicite sans faire croire que la clôture a échoué :

> « La clôture est enregistrée, mais le résumé de la semaine n’a pas pu être actualisé. »

**Problème 3.** `src/pages/Insights.jsx` conservait un état local `weekly` en plus de `weeklySummary` du store.

**Modification.** Suppression de l'état local et de son `setWeekly`; la page consomme `weeklySummary`. L'appel de rafraîchissement met à jour le store et efface l'erreur en cas de succès.

**Justification.** Une seule source de vérité pour les chiffres affichés, et un indicateur de semaine conforme à l'état réel.

**Vérification.** `npm test` : 176 réussis. `npm run build` : réussi (133 modules). E2E : 20/20.

---

## 3. Vérifications exécutées

### 3.1 Backend — suite complète

Commande :

```bash
cd backend
BIZ_TEST_DB_PATH=/dev/shm/audit_after.db \
  .venv/bin/python -m pytest -o addopts='' -q --disable-warnings
```

Résultat :

```
695 passed, 17 skipped, 2747 warnings in 271.24s (0:04:31)
EXIT=0
```

**Comparaison avec la référence transmise.** La campagne de référence annonçait `693` réussis et `17` ignorés. L'exécution locale après refactoring compte `695` réussis et `17` ignorés. Aucun test n'a été ajouté par ce chantier : les trois fichiers de tests modifiés ne changent que des noms de monkeypatch, à nombre de cas constant. L'écart de deux cas provient donc de l'état de travail préexistant, non de ce refactoring. La première baseline de cette session avait produit un exit `0` mais aucun décompte exploitable, car `pytest.ini` ajoutait déjà `-q` et le double `-q` supprimait le résumé.

### 3.2 Backend — tests ciblés

| Lot | Fichiers | Résultat |
|---|---|---|
| 1 | 9 fichiers routes/isolation/RBAC | `99 passed` |
| 2 | 11 fichiers comptes/créances/snapshots/IA/transactions/téléphone/onboarding/WhatsApp | `133 passed, 2 skipped` |
| 4 | 8 fichiers confirmation/intégration/pipeline/ventes/conversation | `103 passed` |

### 3.3 Frontend

```bash
npm test
# tests 176
# pass 176
# fail 0

npm run build
# ✓ built in 1.85s
# 133 modules
```

Le build précédent, avant modification, avait été mesuré à `1.76s`. L'écart de 0,09 s n'est pas une mesure de performance applicative : c'est le temps de build d'un environnement local, non comparable.

### 3.4 E2E navigateur

Commande :

```bash
bash e2e/run.sh
```

Résultat :

```
20/20 parcours réussis
```

La pile E2E utilise une base SQLite jetable, un backend local sur le port 8011 et Vite sur le port 5180. Aucune donnée réelle, aucun envoi WhatsApp, aucun paiement.

### 3.5 Migrations

```bash
cd backend
.venv/bin/python -m alembic heads
# 0026_suppliers_stock (head)
```

Chaîne linéaire, aucune migration ajoutée ou supprimée.

---

## 4. Tests non exécutés et raisons

| Test | Raison | Conséquence |
|---|---|---|
| Suite PostgreSQL 16 (`132` réussis / `1` ignoré de référence) | `BIZSENSE_TEST_POSTGRES_URL` absent ; le cluster local n'expose pas le rôle de test documenté | Les garanties `SELECT ... FOR UPDATE` ne sont pas re-prouvées dans cette session |
| Envoi/réception Meta réels | `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN` absents | Le code reste testé en simulé uniquement |
| Test de course PostgreSQL `test_phase14b_onboarding_hardening.py:398` | `conftest.py` force SQLite ; le test nécessite PostgreSQL | Reste ignoré dans la suite standard |
| Benchmark de charge API | Aucun changement de performance revendiqué | Aucune mesure de latence ou de débit |
| Audit d'accessibilité automatisé complet | Non demandé dans ce lot ; E2E couvre le responsive et les parcours | Pas de certification WCAG |

Aucun test n'a été supprimé, ignoré ou affaibli pour faire passer la suite.

---

## 5. Régressions et corrections

Aucune régression fonctionnelle observée.

Deux ajustements ont été nécessaires pendant le chantier :

1. **Monkeypatchs de tests.** Le renommage des helpers a cassé les cibles `app.services.confirmation_service._apply_operation_to_accounts`. Les trois fichiers concernés ont été mis à jour vers le nouveau nom.
2. **Rechargement du résumé après clôture.** Le premier réflexe aurait été de laisser l'échec de `fetchWeeklySummary` remonter comme un échec de clôture. Le code distingue désormais les deux : la clôture est enregistrée, seul le résumé peut être en retard.

Aucun test n'a été désactivé.

---

## 6. Duplications éliminées

- **10** helpers de résolution du commerce.
- **10** helpers de normalisation UTC.
- **1** dépendance `get_db` en double.
- **3** contrats privés entre services rendus explicites.
- **1** état local du résumé hebdomadaire supprimé dans `Insights`.

Aucune abstraction générique n'a été ajoutée.

---

## 7. Sécurité

Améliorations réelles :

- Une seule fonction décide du commerce cible ; la vérification d'appartenance est centralisée.
- Le 404 ne distingue pas un commerce inexistant d'un commerce non possédé.
- Une seule normalisation temporelle pour les expirations et les fenêtres de reprise.
- Une seule dépendance de session pour toutes les routes.
- Aucun secret, aucune configuration sensible et aucune donnée de production n'a été consulté ou modifié.
- Aucun numéro d'assistance fictif n'a été introduit ; le numéro du bot reste distinct.

Aucune faille critique nouvelle n'a été identifiée pendant la revue. Aucun audit d'intrusion dynamique n'a été réalisé.

---

## 8. Performance

**Aucune amélioration de performance n'est revendiquée.** Les changements sont structurels (centralisation, renommage, cohérence d'état) et ne modifient ni les requêtes SQL, ni les index, ni le nombre d'appels réseau.

Les temps mesurés sont uniquement :

- suite backend complète : 271,24 s ;
- build frontend : 1,85 s ;
- E2E : 20 parcours.

Ils ne constituent pas des benchmarks et ne permettent pas de conclure à un gain ou à une perte de performance applicative.

---

## 9. Dette restante

1. `message_processor.py` reste volumineux ; découpage à faire avec tests de caractérisation.
2. `store.jsx` reste volumineux ; extraction par domaine à planifier.
3. Le scoping des listes multi-tenant reste recopié.
4. L'observabilité reste limitée (pas de request ID, métriques ni tracing).
5. Les tests PostgreSQL ne sont pas exécutés dans la suite locale standard.
6. L'ordre du commerce par défaut n'est pas explicitement déterministe.
7. L'intégration Meta réelle reste à valider.
8. Aucun plan `EXPLAIN` ni mesure de requête lente.

---

## 10. Risques connus

- **Régression conversationnelle** lors d'un futur découpage de `message_processor.py` : risque élevé, mitigation par tests de caractérisation.
- **Nouvelle route sans scoping** : risque faible mais impact critique, mitigation par helper unique et tests d'isolation.
- **Concurrence PostgreSQL non re-testée localement** : risque moyen, mitigation par CI PostgreSQL.
- **Premier envoi Meta** : risque moyen, mitigation par sandbox et journalisation.
- **Écart non calculable** : le code conserve `null` ; toute évolution doit préserver cette règle.

---

## 11. Conclusion

Les lots 1 à 5 sont terminés et vérifiés. Le code est plus cohérent sur trois axes concrets : autorisation tenant, temps, et contrats entre services. Le frontend n'a plus qu'une source de vérité pour le résumé hebdomadaire et le mode démonstration distingue correctement semaine courante et archive.

Le périmètre fonctionnel est inchangé. Le lot 0026 est préservé. Aucune migration, aucun commit, aucun push et aucun déploiement n'ont été effectués. Les prochains gains viendront de l'observabilité, du scoping des listes et de la réduction maîtrisée des gros modules, pas d'une réécriture.
