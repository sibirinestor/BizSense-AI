# Audit technique complet — BizSense AI

**Date :** 29 novembre 2026
**Périmètre :** backend FastAPI, frontend React/Vite, assistant conversationnel, webhook WhatsApp Cloud API, schéma Alembic et tests.
**Nature :** audit statique du code et de l'état Git, complété par l'exécution des suites locales. Aucun accès à Neon, Render, à la base de production ou à Meta n'a été effectué.

---

## 1. Synthèse exécutive

L'architecture globale est saine et adaptée au MVP : séparation routes / schémas / services / modèles, calculs financiers centralisés côté backend, confirmation explicite avant écriture, isolation des commerçants vérifiée à chaque accès, webhook WhatsApp idempotent et migrations linéaires.

Les principaux problèmes constatés n'étaient pas des défauts de conception métier, mais des **duplications transverses** et quelques **incohérences d'état côté frontend** :

| Priorité | Problème | Risque | État |
|---|---|---|---|
| Haute | Résolution du commerce courant recopiée dans 10 routeurs | Divergence d'autorisation, fuite inter-commerçants | Corrigé |
| Moyenne | Normalisation UTC recopiée dans 10 services | Dates naïves/aware traitées différemment (expiration, reprise WhatsApp) | Corrigé |
| Moyenne | Helpers privés importés entre services (`_apply_operation_to_accounts`, etc.) | Contrat implicite, refactoring fragile | Corrigé |
| Moyenne | `isCurrentWeek` figé à `true` dans le store de démonstration | États archivés inaccessibles, démo trompeuse | Corrigé |
| Moyenne | Résumé hebdomadaire périmé après clôture | Écart affiché après une action réussie | Corrigé |
| Basse | `get_db` dupliqué dans `db/session.py` | Deux dépendances aux comportements différents | Corrigé |
| Moyenne | `message_processor.py` et `store.jsx` très volumineux | Maintenance et revue difficiles | Ouvert |
| Moyenne | Filtrage multi-tenant recopié dans les listes | Risque de divergence futur | Ouvert |
| Moyenne | Pas de logs structurés, de métriques ni de tracing | Diagnostic production limité | Ouvert |
| Haute (externe) | Identifiants Meta réels absents | Envoi/réception réels non prouvés | Bloqué |

**Conclusion :** le socle est robuste, mais la qualité dépend encore de quelques points de discipline structurelle. Les corrections réalisées suppriment les duplications les plus dangereuses sans changer une règle métier, une route publique ou le lot 0026.

---

## 2. Méthode et limites

### 2.1 Ce qui a été examiné

- Architecture backend : `app/main.py`, `app/api/routes`, `app/api/deps.py`, `app/services`, `app/models`, `app/schemas`, `app/core`, `app/db`.
- Flux financiers : confirmation, opérations de compte, ventes, créances, rapprochement, snapshots, intégrité.
- Assistant : `message_processor.py`, extraction de vente, compréhension, fournisseurs IA, confirmations en attente.
- WhatsApp : `whatsapp_webhook.py`, vérification de signature, déduplication, reprise, verrous par expéditeur, client Cloud API.
- Base : modèles, contraintes, index, migrations 0001 à 0026, tête Alembic.
- Frontend : store global, pages, appels API, états de chargement, résumé hebdomadaire, mode démo/archives.
- Tests : suite backend complète, tests ciblés, tests frontend, build, parcours E2E locaux.

### 2.2 Ce qui n'a pas été fait

- Aucun accès à une base distante, à Neon, à Render ou à la production.
- Aucun envoi WhatsApp réel : les identifiants Meta ne sont pas présents dans l'environnement local.
- Aucune modification de configuration sensible, de migration ou de identifiant.
- Aucune mesure de charge ou de performance applicative : les temps observés sont ceux des suites de tests, pas des benchmarks.
- Aucun test PostgreSQL exécuté lors de cette session : `BIZSENSE_TEST_POSTGRES_URL` n'est pas défini et le cluster local n'expose pas le rôle de test documenté. Aucune base distante n'a été contactée pour contourner cette limite.

### 2.3 Volumétrie indicative

| Élément | Valeur |
|---|---|
| Fichiers Python sous `backend/app` | 214 |
| Lignes Python sous `backend/app` | ~44 900 |
| Modules de services | 44 |
| Modules de modèles | 18 |
| Décorateurs de routes backend | 114 |
| Fonctions de test backend déclarées | 651 (695 cas après paramétrage) |
| Lignes JS/JSX sous `src` | ~23 000 |

Ces chiffres décrivent la taille, pas la qualité. Ils servent à situer les zones de dette.

---

## 3. Architecture constatée

### 3.1 Backend

Le backend suit une architecture en couches :

```
HTTP (FastAPI routes)
  → dépendances d'authentification / RBAC (api/deps.py)
  → schémas Pydantic (validation d'entrée/sortie)
  → services métier (transactions, confirmation, ventes, créances, rapports)
  → modèles SQLAlchemy
  → PostgreSQL ou SQLite
```

Points forts vérifiés :

- Les calculs financiers sont dans les services, jamais dans les réponses de l'IA.
- Les routes de lecture vérifient l'appartenance du commerce ; les routes d'écriture vérifient une permission RBAC puis l'appartenance de la ressource.
- Les erreurs métier sont converties en `HTTPException` avec un statut explicite ; les transactions sont annulées avant propagation.
- `get_db` fournit une session par requête et la ferme systématiquement.
- Les migrations Alembic sont linéaires, de `0001` à `0026_suppliers_stock` (tête unique).
- Le lot 0026 reste présent en base et n'est pas exposé dans les routes publiques du MVP.

Points de vigilance :

- Certains routeurs répètent le même filtrage `business_id` pour les listes. Ce n'est pas un défaut de sécurité aujourd'hui, mais une duplication à surveiller.
- Les routes d'écriture répètent le motif `try / except métier / rollback / commit / refresh`. Le motif est correct, mais gagnerait à être uniformisé.
- Le domaine est encore concentré dans quelques gros modules (`message_processor.py`, `confirmation_service.py`, `transaction_service.py`).

### 3.2 Frontend

Le frontend utilise un store unique basé sur `createContext`, avec un mode réel et un mode démonstration. Les appels API sont centralisés dans `src/lib/api.js`.

Points forts :

- Un seul point d'entrée pour les appels réseau et la gestion du jeton.
- Les pages gèrent explicitement les états de chargement et d'erreur.
- Le parcours E2E vérifie l'absence de débordement horizontal à 390, 768 et 1440 px.
- Le build passe et les 176 tests frontend passent.

Points de vigilance :

- `store.jsx` dépasse 1 100 lignes et mélange authentification, données métier, mode démo et mutations.
- `Insights.jsx` entretenait un second état local du résumé hebdomadaire, susceptible de diverger du store.
- Le mode démonstration utilisait un drapeau de semaine courante codé en dur, ce qui rendait les états archivés incohérents.

### 3.3 Assistant IA

Le pipeline conversationnel est le suivant :

```
message entrant
  → normalisation / détection texte-vocal
  → extraction d'intention et d'opérations
  → validation métier
  → création d'une confirmation en attente
  → confirmation explicite de l'utilisateur
  → application des mouvements de compte et persistance
```

Points forts :

- L'IA propose, mais ne décide pas des soldes : les deltas, créances et transactions sont calculés par les services.
- Une opération ambiguë déclenche une clarification avant toute confirmation.
- Une confirmation en attente peut être annulée, corrigée ou expirée.
- Les montants, méthodes de paiement et types d'opération sont validés avant écriture.
- Les tests de conversation couvrent les cas de confirmation, d'annulation, de correction et d'échec de persistance.

Points de vigilance :

- `message_processor.py` concentre compréhension, routage, réponses, gestion audio et confirmation. C'est le principal point de complexité du projet.
- Les réponses de secours et les chemins d'erreur sont nombreux ; ils sont testés, mais difficiles à relire d'un seul tenant.
- Les providers externes restent configurables ; aucun test réel de qualité de compréhension n'est possible sans clé et sans corpus de référence.

### 3.4 WhatsApp

Points forts vérifiés :

- Vérification de la signature Meta avant traitement.
- Refus des `phone_number_id` non configurés.
- Déduplication par identifiant de message via `WebhookEvent` et contrainte d'unicité.
- Traitement en arrière-plan, avec verrou par expéditeur pour sérialiser un même commerçant.
- Reprise des événements non terminés sur une fenêtre de 24 heures au démarrage.
- Limite de taille du corps webhook avant lecture complète.
- Signature et vérification testées en mode simulé.

Limites :

- Aucun test réel d'envoi, de réception ou de signature avec les identifiants Meta de production.
- Le comportement dépend de la configuration Meta (numéro, catalogue, fenêtre de session) qui n'est pas vérifiable localement.

### 3.5 Base de données

Points forts :

- Tête Alembic unique (`0026_suppliers_stock`), chaîne linéaire.
- Contraintes d'unicité sur les identifiants externes, les comptes financiers par type et les clés d'idempotence.
- Index nombreux sur les clés étrangères et les colonnes de filtrage/tri.
- `pool_pre_ping`, `pool_recycle` et timeouts PostgreSQL configurés.
- Clés étrangères SQLite activées par connexion.
- `hide_parameters=True` pour éviter que des messages ou secrets apparaissent dans les logs SQL.

Limites :

- Aucun plan `EXPLAIN` ni mesure de requête lente n'a été produit.
- Les tests de concurrence PostgreSQL ne sont pas exécutés dans la suite standard ; ils nécessitent une base dédiée.
- Le premier commerce retourné quand aucun `business_id` n'est fourni dépend de l'ordre de lecture ; le MVP suppose un commerce par commerçant, mais un ordre déterministe serait préférable.

---

## 4. Problèmes identifiés et traitement

### F-01 — Résolution du commerce dupliquée dans 10 routeurs

**Constat.** Chaque routeur définissait son propre `_resolve_business_id`, avec la même intention mais des variantes d'imports et de messages.

**Risque.** Une correction d'autorisation appliquée à un seul fichier pouvait laisser les autres exposés à une divergence. C'est le risque structurel le plus sérieux identifié.

**Traitement.** Création de `resolve_business_id` dans `authorization_service.py`, suppression des 10 helpers locaux, imports mutualisés. La fonction vérifie un identifiant explicite via `require_business_access` et renvoie un 404 indiscernable d'une ressource inexistante.

**État.** Corrigé et couvert par les tests de routes, d'isolation et de RBAC.

### F-02 — Normalisation UTC recopiée dans 10 services

**Constat.** Chaque service avait sa propre `_as_utc`, avec de légères différences de traitement des dates naïves.

**Risque.** Les expirations de confirmation, les fenêtres de reprise WhatsApp et les comparaisons de dates pouvaient diverger entre SQLite (naïf) et PostgreSQL (aware).

**Traitement.** Module `app/core/time_utils.py` avec une fonction unique `as_utc`, suppression des copies locales, renommage des appels.

**État.** Corrigé. Les tests de confirmation, de créances, de snapshots, de transactions et de WhatsApp passent.

### F-03 — `get_db` dupliqué

**Constat.** `db/session.py` redéfinissait une dépendance `get_db` déjà fournie par `api/deps.py`.

**Risque.** Deux implémentations pouvaient évoluer différemment (fermeture, rollback, gestion d'exception).

**Traitement.** Suppression de la copie et de l'import inutilisé dans `db/session.py`.

**État.** Corrigé.

### F-04 — Helpers privés importés entre services

**Constat.** `transaction_service.py` et `sale_service.py` importaient `_apply_operation_to_accounts`, `_compute_line_total` et `_recompute_totals`, pourtant préfixés comme privés.

**Risque.** Le contrat réel entre modules était implicite ; un renommage local cassait des modules distants, et les tests monkeypatchaient des noms privés.

**Traitement.** Renommage en `apply_operation_to_accounts`, `compute_line_total`, `recompute_totals`, ajout d'une docstring sur la primitive partagée, mise à jour des imports et des cibles de monkeypatch.

**État.** Corrigé. Aucun changement de calcul : seuls les noms et le contrat explicite changent.

### F-05 — `isCurrentWeek` figé à `true`

**Constat.** Le store de démonstration renvoyait toujours `isCurrentWeek: true`, alors que les états archivés et les statistiques de semaines précédentes existent.

**Risque.** Les écrans de démonstration affichaient une semaine courante même sur une archive, ce qui rendait le comportement incohérent et masquait les branches prévues.

**Traitement.** `isCurrentWeek: week.current`.

**État.** Corrigé. Le mode réel reste à `true` lorsque la semaine courante est active ; le mode archivé redevient cohérent.

### F-06 — Résumé hebdomadaire périmé après clôture

**Constat.** `submitClose` mettait à jour les comptes et les messages, mais ne rechargeait pas `weeklySummary`. L'écran pouvait afficher l'état d'avant la clôture.

**Traitement.** Rechargement de `fetchWeeklySummary()` après succès, avec un message explicite si seul le résumé échoue (la clôture reste enregistrée).

**État.** Corrigé.

### F-07 — Double état du résumé dans `Insights`

**Constat.** `Insights.jsx` conservait un état local `weekly` initialisé par un appel séparé, alors que le store expose déjà `weeklySummary`.

**Risque.** Deux sources de vérité pouvaient afficher des valeurs différentes après une clôture ou un rafraîchissement.

**Traitement.** Suppression de l'état local, utilisation de `weeklySummary` du store, l'appel de rafraîchissement ne sert plus qu'à mettre à jour le store et l'erreur.

**État.** Corrigé.

### F-08 — `message_processor.py` volumineux

**Constat.** Le module concentre l'entrée pré-compte, le menu, les confirmations, les corrections, les annulations, l'audio, les réponses et le routage.

**Risque.** Coût de revue élevé, couplage entre transport, compréhension et décision ; toute extraction mal préparée peut casser des parcours validés.

**État.** Ouvert. Une découpe doit être précédée de tests de caractérisation, pas d'une réécriture.

### F-09 — `store.jsx` volumineux

**Constat.** Le store global gère l'authentification, le mode démo, les opérations, les comptes, les rapports et les mutations.

**Risque.** Effets de bord difficiles à isoler, re-rendus plus larges que nécessaire, tests unitaires limités.

**État.** Ouvert. Une extraction par domaine (auth, finance, rapports, démo) est recommandée, sans changer l'API du contexte.

### F-10 — Filtrage multi-tenant recopié dans les listes

**Constat.** Plusieurs endpoints de liste répètent le motif « si `business_id`, vérifier l'accès, sinon filtrer sur les commerces de l'utilisateur ».

**Risque.** Faible aujourd'hui, mais une nouvelle route peut oublier une branche.

**État.** Ouvert. Un helper de requête scopée est recommandé ; il ne doit pas introduire de repository générique.

### F-11 — Observabilité limitée

**Constat.** Journalisation standard, pas de request ID, pas de métriques, pas de tracing, pas de journal de durée par endpoint.

**Risque.** Diagnostic difficile en production, notamment pour les webhooks et les erreurs IA.

**État.** Ouvert.

### F-12 — Tests PostgreSQL conditionnels

**Constat.** Les tests de concurrence et de migration PostgreSQL sont ignorés si `BIZSENSE_TEST_POSTGRES_URL` n'est pas défini.

**Risque.** Une régression de verrouillage (`SELECT ... FOR UPDATE`) peut passer la suite SQLite.

**État.** Ouvert. La CI les exécute avec PostgreSQL 16 ; la session locale n'a pas pu les reproduire faute d'identifiants de test.

### F-13 — Intégration Meta non prouvée en réel

**Constat.** Le code Cloud API, la signature et la déduplication sont présents et testés en simulé.

**Risque.** Le premier envoi réel peut révéler un problème de configuration (numéro, token, permissions, webhook).

**État.** Bloqué par l'absence des identifiants Meta. Aucun numéro d'assistance fictif n'a été introduit.

### F-14 — Ordre du commerce par défaut non déterministe

**Constat.** Sans `business_id`, `resolve_business_id` prend le premier identifiant retourné par la base.

**Risque.** Faible dans le MVP (un commerce par commerçant), mais un compte multi-commerces pourrait cibler un commerce différent selon le plan SQL.

**État.** Ouvert. Ajouter un `ORDER BY` stable ou rendre `business_id` obligatoire lorsque plusieurs commerces existent.

### F-15 — Absence de couche repository

**Constat.** Les routes et services utilisent directement SQLAlchemy.

**Analyse.** Ce n'est pas un défaut en soi pour ce MVP. Une couche repository générique ajouterait de l'indirection sans bénéfice mesuré.

**Recommandation.** Ne pas l'introduire. Extraire uniquement des helpers de requêtes ciblés lorsque la duplication est prouvée.

---

## 5. Dette technique restante

1. Découper progressivement `message_processor.py` en sous-modules à responsabilité unique, avec tests de caractérisation.
2. Découper `store.jsx` par domaine et réduire la portée des contextes.
3. Factoriser le scoping des listes multi-tenant.
4. Ajouter request ID, logs structurés et métriques de latence/erreurs.
5. Rendre les tests PostgreSQL obligatoires dans un environnement de test dédié.
6. Ajouter un ordre déterministe au commerce par défaut.
7. Documenter et tester le premier envoi Meta réel.
8. Étudier les index à partir de requêtes réelles, sans ajouter d'index au hasard.
9. Réduire les derniers imports privés entre services si de nouveaux apparaissent.
10. Maintenir le lot 0026 hors du périmètre public.

---

## 6. Risques connus

| Risque | Probabilité | Impact | Mitigation |
|---|---|---|---|
| Régression d'un parcours de confirmation | Moyenne lors d'un futur découpage | Élevé | Tests de caractérisation avant extraction |
| Fuite inter-commerçants par nouvelle route | Faible | Critique | Helper de scoping + tests d'isolation systématiques |
| Double enregistrement WhatsApp | Faible | Élevé | Contrainte d'unicité + `WebhookEvent` déjà en place |
| Écart non calculable transformé en 0 | Faible | Élevé | Conserver `null`, tests dédiés |
| Panne PostgreSQL non détectée | Moyenne | Moyen | `pool_pre_ping`, timeouts, readiness |
| Premier envoi Meta en échec | Moyenne | Moyen | Test sandbox avant production |
| Régression de concurrence non vue en SQLite | Moyenne | Élevé | Suite PostgreSQL en CI |

---

## 7. Recommandations prioritaires

1. **Ne pas réécrire** l'architecture : les couches actuelles sont adaptées.
2. **Commencer par les tests de caractérisation** du pipeline conversationnel avant toute découpe.
3. **Centraliser le scoping des listes** dans un helper unique, sans repository générique.
4. **Ajouter l'observabilité** avant d'optimiser : on ne peut pas améliorer ce qui n'est pas mesuré.
5. **Exécuter la suite PostgreSQL** dans un environnement dédié et la rendre bloquante en CI.
6. **Valider Meta en sandbox** avec un numéro de test, puis documenter la procédure.
7. **Conserver les invariants** : `expected_balance`/`gap` cohérents, `gap = null` si non calculable, confirmation obligatoire, 0026 non exposé.

---

## 8. Conclusion

BizSense AI n'a pas besoin d'une réécriture. Le code possède déjà les bonnes fondations : séparation des responsabilités, calculs financiers serveur, confirmation explicite, isolation tenant et migrations maîtrisées.

Les corrections de cette session suppriment les duplications qui pouvaient le plus facilement diverger et rétablissent la cohérence de deux états frontend. La dette restante est surtout une dette de **taille de modules** et d'**observabilité**, à traiter par petits lots avec des tests de non-régression.
