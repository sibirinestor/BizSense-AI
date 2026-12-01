# Plan de finalisation — BizSense AI

**Date :** 29 novembre 2026  
**Base :** audit `docs/AUDIT_GLOBAL_BIZSENSE_AI.md`, branche `dev`, HEAD `cbfe887`.  
**Objectif :** rendre le MVP réellement utilisable pour un pilote contrôlé à Lomé, sans reconstruire l’existant.  
**Règle :** une mission ne passe à la suivante que si ses défauts critiques sont corrigés et prouvés. Aucun statut n’est déclaré sans preuve.

> **Mise à jour M5-0.8.** Ce plan intègre la décision du Team Lead (M5-0.7) : RodiumAI est le fournisseur d'accès IA principal. Les missions documentaires M5-0 à M5-0.8 sont terminées. L'implémentation n'a pas commencé. La section 8 ci-dessous fait office d'état de référence unique pour la préparation de l'implémentation.

---

## 1. Tableau de suivi obligatoire

| Chantier | Statut | Preuves | Blocages |
|---|---|---|---|
| Audit global | Testé localement | `docs/AUDIT_GLOBAL_BIZSENSE_AI.md` ; inventaire 114 routes ; état final M4 : 772/17 backend, 176 frontend, 20/20 E2E, 25 PostgreSQL | Documentation d’intégration partiellement périmée |
| Moteur financier | Testé localement | AUD-001 corrigé (M1). M2 : test inter-périodes réconciliation/bilan hebdo (13 passed sur 2 suites ciblées, 705 passed/17 skipped global) ; causes hebdo explicites pour totaux nets négatifs | AUD-002 (`_build_receivables`) latent |
| Conversations | Testé localement | Confirmation, idempotence, verrous, E2E vente/dépense/crédit/remboursement | Pas de test de charge ; WhatsApp réel non testé |
| IA RodiumAI | Orientation validée, intégration à corriger | Fournisseur d'accès principal décidé en M5-0.7 ; écarts A-I à corriger (§8) | Aucun appel réel autorisé à ce stade |
| WhatsApp Meta | Bloqué | Webhook signé, idempotence, reprise, tests simulés | Aucun identifiant Meta ni numéro réel |
| Multilinguisme | À faire | Français seul ; aucune validation Éwé/Mina | Locuteurs et vocabulaire métier à valider |
| Observabilité | Testé localement | M3 : request ID + `X-Request-ID`, logs JSON, 500 générique corrélé, 422 sans valeur refusée, rédaction ; 15 tests, `docs/OBSERVABILITE.md` | Pas de métriques ni d'alertes (O4/O5) ; rétention dépend de l'hébergeur |
| Sécurité | Testé localement | M4 : A01–A12 corrigés/testés ; MFA admin obligatoire, cookies HttpOnly+CSRF, proxy secret, sauvegardes durcies, `pip-audit` 0, `npm audit --omit=dev` 0 ; `docs/AUDIT_SECURITE_M4.md` | Vérification Render/Neon/Pages réelle, CI distante et restauration de production non exécutées |
| Frontend | Testé localement | 176 tests, build Vite, 20/20 E2E, responsive 390/768/1440 | Pas d’E2E en CI ; pas de test d’accessibilité |
| Tests globaux | Testé localement | Suites backend/frontend/E2E/PostgreSQL exécutées le 30/11/2026 ; suite backend finale **772 passed, 17 skipped**, 25 PostgreSQL, 176 frontend, 20/20 E2E | GitHub Actions non exécuté à distance |
| Déploiement | Bloqué | Docker, Render, migrations, rollback et scripts de sauvegarde documentés | Destination de sauvegarde, alerte et restauration réelle absentes |

**Statuts autorisés :** `À faire`, `En cours`, `Bloqué`, `Implémenté`, `Testé localement`, `Validé à distance`, `Prêt pour pilote`.

---

## 2. Ordre d’exécution et dépendances

```text
M0  Audit et état initial                  [fait]
 │
 ├──> M1  Snapshot inter-périodes           [priorité absolue]
 │     │
 │     ├──> M2  Réconciliation et rapports  [dépend de M1]
 │     │
 │     └──> M3  Observabilité minimale      [fait]
 │
 ├──> M4  Sécurité et qualité               [fait]
 │
 ├──> M5  Conversations et idempotence      [déjà solide ; tests de charge ensuite]
 │
 ├──> M6  IA RodiumAI réelle                [bloqué par les accès]
 │
 ├──> M7  WhatsApp Meta réel                [bloqué par les accès]
 │
 ├──> M8  Frontend et accessibilité         [dépend de M1 pour les libellés]
 │
 ├──> M9  Tests globaux et CI distante      [après M1–M8]
 │
 └──> M10 Déploiement et pilote             [après M9]
```

---

## 3. Missions détaillées

### M1 — Corriger le snapshot financier inter-périodes

**Statut :** `Testé localement` (29/11/2026).  
**Priorité :** P0, bloquante.  
**Dépend de :** aucune.  
**Périmètre :**

- ajouter un test de régression dans `backend/app/tests/test_phase5_p0_financial_snapshot.py` :
  - vente cash confirmée dans une période antérieure ;
  - reversal confirmé dans la période courante ;
  - clôture courante avec snapshot demandé ;
  - attendu : snapshot construit, agrégats nets signés, compteurs et détail corrects ;
- faire de même pour une sortie (dépense ou retrait) afin de couvrir `outflow_total` négatif ;
- assouplir uniquement les champs monétaires concernés dans `backend/app/schemas/financial_analysis.py` ;
- conserver `ge=0` sur les compteurs, les montants bruts, les soldes déclarés et les créances ;
- documenter la convention « agrégat net signé » dans `docs/FINANCIAL_RULES.md` ;
- vérifier que les textes générés ne présentent pas une annulation comme une activité nouvelle.

**Critères d’acceptation :**

- le test échoue avant correction et passe après ;
- la suite snapshot complète passe ;
- aucune régression sur les tests IA, réconciliation et rapports ;
- aucun changement de contrat API public non justifié.

**Preuves obtenues :**

- échec reproduit avant correction :
  `pydantic_core.ValidationError: 1 validation error for SnapshotTransactionTypeAggregate` / `Input should be greater than or equal to 0 [input_value=-2000]` ;
- champs assouplis : `SnapshotActivity` (totaux de ventes, remboursements, dépenses,
  achats, paiements fournisseurs, retraits, apports, transferts, entrées/sorties),
  `SnapshotTransactionTypeAggregate.inflow_total/outflow_total`,
  `SnapshotDay.inflow_total/outflow_total` ;
- `ge=0` conservé sur les compteurs, `gross_amount`, soldes, écarts et créances ;
- `app/tests/test_phase5_p0_financial_snapshot.py` : **13 passed** ;
- suite backend complète : **704 passed, 17 skipped** (contre 702 avant M1) ;
- convention documentée dans `docs/FINANCIAL_RULES.md` (« Agrégats nets signés dans le snapshot »).

**Reste hors périmètre M1 :** `_build_receivables` ne signe pas un remboursement
annulé (AUD-002) ; aucun flux d’annulation de remboursement n’existe aujourd’hui,
le défaut reste latent et documenté.

### M2 — Fiabiliser la réconciliation et les rapports

**Statut :** `Testé localement` (29/11/2026).  
**Priorité :** P1.  
**Dépend de :** M1.  
**Périmètre :**

- expliquer les montants nets négatifs issus d’annulations inter-périodes ;
- vérifier statuts `COMPLET`, `PARTIEL`, `INSUFFISANT` après annulation ;
- test de réconciliation avec reversal inter-périodes ;
- total attendu = somme des comptes ;
- transfert interne neutre sur le total ;
- documentation des limites.

**Preuves obtenues :**

- `backend/app/tests/test_lot2_financial_corrections.py::test_inter_period_reversal_keeps_reconciliation_and_summary_consistent` :
  annulation d’une vente antérieure → `expected_total == sum(comptes)`, rapport 200, statut `partial`, bilan hebdo
  `cash_sales_total=-3000`, `net_treasury_delta=-3000`, `expected_cash_total=5000`, et `possible_causes` mentionne
  l’annulation inter-périodes.
- `backend/app/tests/test_mvp_perimeter_realignment.py::test_internal_transfer_never_changes_total_treasury` inchangé.
- `backend/app/services/weekly_summary_service.py` : causes/questions enrichies si un total net signé est négatif.
- Suites ciblées : 13 passed ; suite backend complète : **705 passed, 17 skipped**.

### M3 — Observabilité minimale

**Statut :** `Testé localement` (29/11/2026).  
**Priorité :** P0 avant pilote.  
**Dépend de :** aucune, mais à faire avant M9/M10.  
**Périmètre :**

- middleware `X-Request-ID` avec validation d’un identifiant entrant ;
- logs JSON minimalistes : timestamp, niveau, service, environnement, request ID, méthode, route template, statut, durée ;
- gestionnaire global d’exceptions : réponse générique + identifiant, trace côté serveur ;
- interdiction de journaliser corps, tokens, numéros, noms, montants ou textes de message ;
- réutilisation de la politique de rédaction existante ;
- tests d’absence de fuite et de corrélation ;
- documentation `docs/OBSERVABILITE.md`.

**Preuves obtenues :**

- `backend/app/core/request_context.py`, `backend/app/core/logging_setup.py`,
  `backend/app/core/observability.py` ; branchement dans `backend/app/main.py` ;
  `backend/alembic/env.py` ne remplace plus la configuration de logging.
- `backend/app/tests/test_observability.py` : **15 passed** ; ciblé avec
  `test_phase15_schema_compatibility.py` : 32 passed.
- Suite backend complète : **720 passed, 17 skipped** (705 avant M3, +15 tests).
- E2E : **20/20 parcours réussis** ; frontend inchangé.
- Documentation : `docs/OBSERVABILITE.md` ; rapport `docs/RAPPORT_MISSION_3.md`.

**Contat API :** aucune route, aucun champ existant renommé. Deux évolutions
additives et justifiées par la sécurité :

- 422 : ajout de `request_id`, retrait de `input`/`ctx` (la valeur refusée n'est
  plus renvoyée au client) ;
- exception non gérée : 500 `{"detail": "Internal server error", "request_id": …}`
  au lieu d'une trace (comportement auparavant dépendant de `debug`).

**Critères :** deux requêtes ont des identifiants distincts ; la même requête est traçable de bout en bout ; une exception inattendue ne fuit pas de trace au client. — couverts par les tests ci-dessus.

### M4 — Sécurité et qualité

**Statut :** `Testé localement` (30/11/2026).  
**Priorité :** P1.  
**Dépend de :** aucune.  
**Périmètre :**

- ajouter un audit automatisé des dépendances Python (`pip-audit` ou équivalent) et corriger les alertes réelles ;
- vérifier `FORWARDED_ALLOW_IPS` par environnement ;
- supprimer les origines CORS codées en dur au profit de la configuration ;
- évaluer le passage du jeton de `localStorage` à un cookie `httpOnly` avec protection CSRF ;
- rendre générique la réponse d’inscription sur e-mail existant ;
- conserver les tests RBAC et isolation existants ;
- ne pas ajouter de nouvelle abstraction de sécurité sans besoin prouvé.

**Critères :** aucun secret dans les logs ou le dépôt ; aucune régression d’authentification ; audit de dépendances reproductible.

**Réalisé :**

- A01/A02 : setup MFA avec mot de passe + facteur courant, secret en attente,
  activation par jeton court, révocation des sessions, MFA obligatoire en
  production, jeton d'enrôlement restreint, session admin ramenée à 8 h.
- A04 : `PROXY_SHARED_SECRET` obligatoire en production, Function Pages
  authenticante, appels directs refusés, résolution d'IP unifiée.
- A05 : cookies `HttpOnly`/`Secure`/`SameSite`, CSRF double soumission,
  suppression de l'usage navigateur de `localStorage` ; Bearer conservé pour
  les clients API.
- A03 : script de sauvegarde durci (`umask 077`, répertoire temporaire privé,
  passphrase hors archives, vérification de restauration, publication 600) ;
  dump clair historique en quarantaine sans suppression.
- A06 : dépendances Python montées (FastAPI 0.165/Starlette 1.10/PyJWT 2.15),
  `pip-audit` 0 ; npm production 0, avis Vite/esbuild dev documentés.
- A07–A12 : TLS PostgreSQL obligatoire, e-mail console interdit en production,
  téléphone complet retiré, docs API cachées, CORS uniquement configuré,
  permissions locales corrigées.

**Preuves :** **772 passed, 17 skipped** (backend SQLite), **25 passed**
PostgreSQL, **176** frontend, **20/20** E2E, `pip-audit` 0, `npm audit
--omit=dev` 0. Détails : `docs/AUDIT_SECURITE_M4.md` et
`docs/RAPPORT_MISSION_4.md`.

**Limites :** secret de proxy à recopier sur Cloudflare Pages, TLS Neon à
vérifier, restauration de sauvegarde réelle non rejouée, CI distante et
intégrations réelles non exécutées. Vite 8 reste à planifier pour le lot
frontend.

### M5 — Conversations et idempotence à plus grande échelle

**Priorité :** P1.  
**Dépend de :** M1 pour les montants.  
**Périmètre :**

- ajouter des tests de messages répétés, confirmations simultanées et reprises après expiration ;
- vérifier qu’un message Meta rejoué ne crée ni réponse ni transaction en double ;
- vérifier qu’une confirmation expirée ne peut pas être confirmée ;
- vérifier le comportement après redémarrage du processus ;
- documenter les limites de la reprise en mémoire.

**Critères :** aucune double écriture dans les scénarios testés ; les erreurs restent compréhensibles pour le commerçant.

### M6 — Corriger l'intégration RodiumAI selon l'orientation validée

**Priorité :** P0 avant pilote.  
**Dépend de :** validation humaine du corpus (M5-0.7) et autorisation explicite du Team Lead.  
**Périmètre :**

- le fournisseur d'accès IA principal est désormais décidé : RodiumAI (M5-0.7) ;
- corriger les écarts A à I recensés dans la section 8 ;
- implémenter le registre des modèles autorisés (D1-D12) ;
- implémenter la réservation de quota atomique avant appel ;
- implémenter le suivi des coûts réels par commerce/fournisseur/fonctionnalité ;
- préserver les statuts 402/403/429 comme terminaux, sans contournement ;
- implémenter l'adaptateur STT dédié avec identifiant exact via RodiumAI ;
- aucun appel réel avant autorisation explicite.

**Critères :** les écarts A-I sont corrigés et prouvés par les tests d'acceptation de la section 8 ; aucun appel facturé n'est effectué avant autorisation.

### M7 — Revalider WhatsApp Meta en réel

**Priorité :** P0 avant pilote, bloquée par les accès.  
**Dépend de :** compte Meta, numéro de test, URL HTTPS publique.  
**Périmètre :**

- suivre la recette en 11 étapes de `docs/INTEGRATIONS_STATUS.md` ;
- vérifier la poignée de main du webhook, la signature, le filtrage du numéro ;
- envoyer un texte, un vocal, une image, un doublon ;
- vérifier qu’aucune transaction n’est écrite avant confirmation ;
- vérifier les statuts de remise et la reprise après redémarrage ;
- consigner les preuves sans contenu de message ni secret.

**Critères :** un message réel produit une réponse réelle et une transaction confirmée une seule fois. Sans cela, le statut reste **Bloqué**.

### M8 — Frontend, accessibilité et libellés

**Priorité :** P1/P2.  
**Dépend de :** M1 pour les libellés d’annulation.  
**Périmètre :**

- expliquer les montants nets négatifs dans les écrans de rapport et d’analyse ;
- vérifier les états vides, chargement, erreur et indisponible ;
- ajouter un contrôle d’accessibilité de base (contrastes, focus, labels, navigation clavier) ;
- conserver le responsive et les parcours existants ;
- ne pas reconstruire l’interface.

**Critères :** aucun parcours cassé ; les textes ne présentent pas une annulation comme une vente.

### M9 — Tests globaux et CI distante

**Priorité :** P0 avant pilote.  
**Dépend de :** M1–M8.  
**Périmètre :**

- rejouer backend complet, frontend, build, E2E et PostgreSQL ;
- exécuter la CI sur GitHub après push autorisé ;
- ajouter si possible un job E2E isolé ;
- vérifier la migration `0026` et la readiness ;
- consigner les résultats et les skips légitimes.

**Critères :** toutes les suites passent ; la CI distante est verte ; les skips sont expliqués.

### M10 — Déploiement et pilote contrôlé

**Priorité :** P0, en dernier.  
**Dépend de :** M3, M6, M7, M9 et des garanties de sauvegarde.  
**Périmètre :**

- configurer les variables de production sans secret versionné ;
- exécuter les migrations avant bascule ;
- configurer une sauvegarde chiffrée hors site et une alerte ;
- rejouer une restauration sur une base isolée ;
- vérifier `/health/ready` et les intégrations ;
- préparer le guide administrateur et le guide utilisateur ;
- définir la procédure de rollback ;
- ouvrir le pilote à un nombre limité de commerçants avec support.

**Critères :** les 10 points de la définition de terminé sont prouvés ; aucun statut « Prêt pour pilote » n’est utilisé avant.

---

## 4. Definition of done — état actuel

| Critère | État | Preuve / blocage |
|---|---|---|
| Fonctionnalités essentielles du MVP opérationnelles | Partiel | Cœur financier et frontend testés ; canaux externes non validés |
| Calculs financiers validés par tests | Oui localement | AUD-001 corrigé et testé ; AUD-002 latent documenté |
| Opérations conversationnelles fiables et confirmées | Partiel | Tests et E2E ; WhatsApp réel absent |
| Isolation multi-tenant vérifiée | Oui | Tests dédiés et revue des routes |
| Intégrations utilisées réellement testées | Non | Meta et Rodium non testés dans cette session |
| Frontend et backend passent leurs validations | Oui localement | 176 frontend, 704 backend, build, 20 E2E |
| Migrations maîtrisées | Oui localement | Tête unique `0026`, 35 tables PostgreSQL |
| Erreurs observables | Oui | M3 : 500 générique + `request_id`, trace serveur corrélée, sans fuite au client |
| Documentation à jour | Partiel | Audit et plan créés ; intégrations à mettre à jour |
| Limites connues documentées | Oui | Audit, rapports et statuts d’intégration |

---

## 5. Décisions de périmètre

1. **Pas de reconstruction.** Les modules existants sont conservés ; les corrections sont ciblées.
2. **Pas de nouvelle migration pour M1.** Le défaut est un contrat de schéma Pydantic, pas un schéma de base.
3. **Pas de fournisseur d’observabilité payant.** Logs standard et métriques dérivées de la base.
4. **Pas de traduction Éwé/Mina sans validation de locuteurs.** Le français reste la référence.
5. **Pas de déclaration d’intégration validée sans test réel.** Un test simulé est nommé comme tel.
6. **Pas de déploiement automatique.** Toute mise en production reste une décision humaine autorisée.
7. **Pas de commit ni de push dans cette mission.** Les modifications restent dans l’arbre de travail.

## 6. Journal des missions

### M1 — Snapshot inter-périodes : terminée, testée localement

| Étape | Résultat |
|---|---|
| Constat statique | `_build_activity` signe les reversals ; les schémas refusaient les négatifs |
| Test de régression vente | Échec reproduit : `SnapshotTransactionTypeAggregate` refuse `-2000` |
| Test de régression dépense | Échec reproduit sur `outflow_total` négatif |
| Correction | Contraintes retirées uniquement sur les agrégats monétaires nets signés |
| Vérification ciblée | 13 passed sur `test_phase5_p0_financial_snapshot.py` |
| Vérification globale | 704 passed, 17 skipped sur la suite backend SQLite |
| Documentation | `docs/FINANCIAL_RULES.md` mis à jour |

Aucun contrat API public modifié : seules des contraintes de validation internes
au snapshot ont été assouplies, sans changer les noms ni les types de champs.

### M2 — Réconciliation et rapports : terminée, testée localement

| Étape | Résultat |
|---|---|
| Réconciliation | Test inter-périodes : `expected_total == somme comptes`, statut `partial`, déclaration solde illustrée |
| Bilan hebdo | `cash_sales_total=-3000`, `net_treasury_delta=-3000` explicité par `possible_causes` |
| Transferts internes | Test existant `test_internal_transfer_never_changes_total_treasury` non régressé |
| Vérification ciblée | 13 passed (`test_lot2_financial_corrections`, `test_financial_mvp_finalization`) |
| Vérification globale | 705 passed, 17 skipped sur la suite backend SQLite |

### M3 — Observabilité minimale : terminée, testée localement

| Étape | Résultat |
|---|---|
| Request ID | UUID par requête, en-tête entrant validé `^[A-Za-z0-9._-]{8,64}$`, réponse `X-Request-ID` |
| Logs | JSON sur stdout, champs service/environnement/route template/statut/durée |
| Erreurs | 500 générique + request ID, trace serveur rédigée ; 422 sans `input`/`ctx` |
| Rédaction | Secrets, jetons, numéros, contenus privés et financiers masqués ou omis |
| Tests ciblés | 15 passed (`test_observability.py`), 32 passed avec la compatibilité de schéma |
| Tests globaux | 720 passed, 17 skipped (backend SQLite) |
| E2E | 20/20 |
| Limites | Pas de métriques ni d'alertes ; rétention par l'hébergeur |

## 7. Prochaine action

Se reporter à la **section 8 « État de référence M5-0.8 »** : elle est l'état de
référence unique pour la préparation de l'implémentation. La prochaine action
est la **validation humaine du corpus documentaire M5-0.7** par le Team Lead,
puis l'autorisation explicite des points listés en section 8. Aucune
implémentation automatique n'est déclenchée par ce plan : les corrections
d'écarts, les intégrations réelles et le déploiement ne démarrent qu'après
cette validation.

---

## 8. État de référence M5-0.8

Cette section fait office d'état de référence unique pour la préparation de
l'implémentation. Elle consolide les décisions validées, les missions
documentaires terminées et les écarts techniques à corriger avant tout appel
réel. Aucune implémentation n'a commencé.

### Décisions validées

| Décision | Détail |
|---|---|
| Fournisseur d'accès IA principal | RodiumAI, décision du Team Lead en M5-0.7 |
| Rôle d'Anthropic | Fournisseur spécialisé, distinct du fournisseur d'accès principal |
| Arbitrages D1-D12 | Validés par le Team Lead (registre `docs/REVUE_ET_VALIDATION_M5.md` §15), applicables à l'intégration |
| Synthèse vocale (TTS) | Désactivée ; la réponse textuelle reste toujours disponible |
| Basculement automatique | Aucun basculement automatique autorisé ; D3 reste bloquante (quota atteint → aucun appel de contournement) |
| Contrat de sortie | `ExtractionResult.operations` est le contrat structuré de référence |

### Missions terminées

| Mission | Résultat |
|---|---|
| M5-0 | Douze arbitrages D1-D12 validés par le Team Lead et intégrés comme référence unique dans le plan M5. |
| M5-0.1 | Étude des fournisseurs IA, comparatif des tarifs publics datés et décisions techniques proposées, sans appel facturé. |
| M5-0.2 | Arbitrage technique des fournisseurs consolidé en recommandations soumises au Team Lead, sans sélection définitive. |
| M5-0.3 | Politique de coûts, quotas et contrôle budgétaire cadrée, sans seuil ni tarif inventé. |
| M5-0.4 | Protocole de benchmark établi avec 60 cas synthétiques `T-001` à `T-060`, sans benchmark exécuté. |
| M5-0.5 | Audit documentaire du corpus : cohérence des cas, des règles comptables et des statuts vérifiée sans modifier les vérités terrain. |
| M5-0.6 | Protocole et corpus corrigés (58 `VALIDE`, 2 `VALIDE_AVEC_RESERVE`), sans validation humaine effectuée. |
| M5-0.7 | Décision Team Lead intégrée : RodiumAI fournisseur d'accès principal ; architecture cible et dossier de validation humaine préparés. |
| M5-0.8 | État de référence unique consolidé : décisions, missions terminées, écarts A-I et validations restantes recensés. |

### Écarts techniques à corriger

| Réf. | Fichier concerné | Comportement observé | Comportement attendu | Risque | Mission de correction recommandée | Test d'acceptation attendu |
|---|---|---|---|---|---|---|
| A | `backend/app/services/financial_analysis_provider_factory.py:49-69` | Le factory réessaie un autre modèle sur 402/429/5xx | 402/403/429 sont terminaux ; aucun contournement de D3 | Contournement de quota | M6 | Un 402 ou 429 ne déclenche aucun appel de secours |
| B | `backend/app/services/financial_analysis_service.py:458-487` | Les statuts sont convertis en HTTP 503 | Statuts différenciés et préservés | Perte de signification | M6 | Le code d'erreur d'origine est préservé dans la réponse |
| C | `backend/app/api/deps.py:326-335` | Transcription via le client OpenAI avec `RODIUM_FAST_MODEL` (LLM) | Identifiant STT exact via RodiumAI | Modèle non STT utilisé | Mission STT | `/audio/transcriptions` appelé avec un ID STT autorisé |
| D | Absence de quota IA applicatif | Aucune réservation avant l'appel | Réservation atomique avant appel | Dépassement de quota | Mission quotas | Quota atteint → aucun appel effectué |
| E | `backend/app/services/admin_analytics_service.py:157-158` | `cost_estimate: None` | Coût réel tracé | Budget non maîtrisé | Mission coûts | Coût enregistré par commerce/fournisseur/fonctionnalité |
| F | Client Rodium | Ne journalise pas `X-Request-Id` | Traçabilité fournisseur assurée | Audit impossible | M6 | L'identifiant est présent dans les métadonnées |
| G | État `unknown_after_call` | Absence d'état fiable | Vérification avant retry | Double facturation | M6 | Retry bloqué après une issue incertaine |
| H | `backend/app/api/deps.py:54-56` | `get_messaging_provider()` renvoie le simulateur | Provider configuré selon l'environnement | Canal non réel | Mission WhatsApp | Sélection conforme à la configuration |
| I | `backend/app/api/routes/whatsapp_webhook.py:353-357` et `simulate.py:44-54` | Provider d'analyse non transmis au webhook | Injection explicite du provider | Chemin IA non exercé | Mission WhatsApp | Provider injecté dans le pipeline |

### Missions documentaires restantes / validations

- Validation humaine du corpus documentaire (M5-0.7) par le Team Lead.
- Liste d'autorisation des modèles (registre des modèles autorisés).
- Seuils numériques D11 (timeouts et délais maximums, sans valeur inventée).
- Volumes réels (remplacent les hypothèses de dimensionnement).
- Taux de change (aucune conversion RODI/USD inventée).
- Régime de confidentialité (consentement et rétention des transcriptions).
- Autorisation d'appels facturés.

L'implémentation ne démarre qu'après validation humaine du corpus et autorisation explicite du Team Lead.
