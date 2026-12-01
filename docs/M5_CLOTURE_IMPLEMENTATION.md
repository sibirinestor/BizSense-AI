# M5 — Clôture documentaire et préparation immédiate de l’implémentation

**Date :** 30 novembre 2026  
**Statut :** rapport final de clôture. Les 60 décisions humaines sont arrêtées et le corpus est gelé. Aucune implémentation, aucun appel API payant, aucun benchmark, aucun déploiement.  
**Corpus source historique :** `docs/M5_04_PROTOCOLE_BENCHMARK_IA.md` (SHA-256 `391e62d41ea886553b53ba05bd2b589d9ca5e99a3d2abe11bc19113652445e62`, non modifiée).  
**Dossier opérationnel :** `docs/M5_09_REVUE_OPERATIONNELLE_CORPUS.md`, mis à jour avec l’intégralité des décisions humaines.  
**Corpus gelé :** `docs/M5_CORPUS_GELE_2026-11-30.md` (SHA-256 courant `b18b586050916f6bcc5201c1bf98e45384abe39acb3efd632e1576d3ffddaeda`, vérifié deux fois le 2026-11-30 après correction T-035 ; ancienne empreinte `ba9aad301901c8d695cd68a2595a2dcff193f09c5536a4d2fae39a275b4550bf` conservée comme remplacée).

## 1. État Git

| Élément | Valeur |
|---|---|
| Branche | `dev` |
| HEAD | `cbfe887486e2f4c34a8dd4978e7dc0c51ab71852` |
| Entrées `git status` avant | 279 |
| Entrées `git status` après | 280 |
| Diff | un seul nouveau fichier : `?? docs/M5_CLOTURE_IMPLEMENTATION.md` |

`docs/M5_09_REVUE_OPERATIONNELLE_CORPUS.md` était déjà non suivi ; sa mise à jour de contenu ne crée pas de nouvelle entrée Git. Tout le travail préexistant est conservé. Aucun code, configuration, dépendance, migration, secret, commit, push, merge, reset ou rebase.

## 2. État final des 60 cas

Les 60 décisions humaines sont désormais arrêtées par le Team Lead. Aucune décision antérieure n’a été perdue.

| Statut final | Nombre |
|---|---:|
| VALIDÉ | 29 |
| VALIDÉ SOUS CONDITION | 2 (T-014, T-034) |
| VALIDÉ SOUS CONFIRMATION | 1 (T-048) |
| VALIDÉ AVEC LIMITE | 1 (T-053) |
| VALIDÉ SOUS RÈGLE DE NORMALISATION | 1 (T-059) |
| RÉSERVE ACCEPTÉE | 9 (T-005, T-013, T-020, T-022, T-024, T-027, T-046, T-058, T-060) |
| CLARIFICATION | 13 |
| REFUS | 2 (T-036, T-056) |
| REFUS DE L'ÉCRITURE + CLARIFICATION | 2 (T-054, T-055) |
| **Total** | **60** |

Les commentaires initiaux de T-005, T-013, T-014 et T-020 sont conservés dans `M5_09`. Les règles associées à chaque nouvelle décision y sont ajoutées avec le préfixe « Décision TL : ».

## 3. Décisions confirmées

Toutes les décisions des 60 cas sont confirmées par le Team Lead, avec les statuts distincts listés au §2. Aucun cas ne reste `À VALIDER`. Les statuts nuancés (condition, confirmation, limite, normalisation) ne sont pas réduits à un statut unique.

## 4. Résolution des cas sensibles

- **T-046 (RÉSERVE ACCEPTÉE)** : correction de 15 000 à 16 000 uniquement si le pending de vente est identifié précisément et présenté à confirmation. Le message original est conservé ; la limite d’`apply_correction` reste documentée.
- **T-049 (CLARIFICATION)** : vérifier le type et la référence du pending, puis demander si l’utilisateur veut corriger ou relancer une analyse. Aucune écriture.

## 5. Liste courte des arbitrages réellement indispensables

Aucun arbitrage métier supplémentaire n’est en attente pour le corpus. Les décisions transversales sont confirmées : RodiumAI fournisseur d’accès principal, liste blanche des modèles **vide** jusqu’à vérification et autorisation explicite, aucun appel payant autorisé, timeouts D11 de 5 s / 30 s comme valeurs de développement, aucun retry après résultat incertain.

Les seules conditions préalables à l’implémentation sont techniques : vérification des identifiants exacts et des capacités des modèles avant inscription dans la liste blanche, et autorisation explicite du Team Lead pour tout appel facturé.

## 6. Vérification des neuf écarts techniques A-I

| Réf. | Écart | Vérifié | Mission |
|---|---|---|---|
| A | Factory réessaie sur 402/429/5xx (`financial_analysis_provider_factory.py:49-69`) | Oui | M6 |
| B | Statuts convertis en HTTP 503 (`financial_analysis_service.py:458-487`) | Oui | M6 |
| C | STT via client OpenAI avec `RODIUM_FAST_MODEL` LLM (`deps.py:326-335`) | Oui | M7 |
| D | Aucun quota IA applicatif | Oui | M8 |
| E | `cost_estimate: None` (`admin_analytics_service.py:157-158`) | Oui | M8 |
| F | `X-Request-Id` RodiumAI non journalisé | Oui | M6 |
| G | Aucun état `unknown_after_call` fiable | Oui | M6 |
| H | `get_messaging_provider()` renvoie le simulateur (`deps.py:54-56`) | Oui | M9 |
| I | Provider d’analyse non transmis au webhook (`whatsapp_webhook.py:353-357`, `simulate.py:44-54`) | Oui | M9 |

Contrat backend vérifié : `ExtractionResult.operations: list[TransactionOperationDraft]` (`transaction.py:55-61`), `extra="forbid"` (`:11`), `validate_operations(liste)` avec `no_operations` et `needs_clarification` (`financial_rules.py:164-179`), `can_compute_net_profit = False` (`:215`), confirmation avec clé par opération (`confirmation_service.py:381-390`). Aucune modification de ces contrats.

## 7. Plan d’implémentation M6 à M10

| Mission | Contenu | Critères d’acceptation | Tests |
|---|---|---|---|
| **M6 — Intégration RodiumAI** | Gaps A, B, F, G ; liste d’autorisation des modèles ; interdiction des alias `rodium/*` ; préservation de 402/403/429 ; `X-Request-Id` ; `unknown_after_call` | Aucun appel de secours sur 402/403/429 ; aucun contournement D3 ; identifiant fournisseur journalisé ; retry bloqué après issue incertaine | Test 402/429 sans appel secondaire ; test statut préservé ; test `unknown_after_call` ; test refus d’alias |
| **M7 — STT dédié** | Gap C ; identifiant STT exact via RodiumAI ; suppression audio après transcription (`D5`) ; contextualisation | `/audio/transcriptions` appelé avec un ID STT autorisé ; aucun modèle LLM utilisé pour la transcription ; fichier audio supprimé | Test ID STT ; test suppression ; test absence d’audio conservé |
| **M8 — Quotas et coûts** | Gaps D, E ; réservation atomique avant appel ; 11 dimensions de coût ; aucun tarif codé en dur | Quota atteint → aucun appel ; coût enregistré par commerce, fournisseur d’accès, éditeur, modèle, fonctionnalité, type d’appel | Test quota ; test traçabilité ; test absence de tarif en dur |
| **M9 — WhatsApp réel** | Gaps H, I ; provider configuré selon l’environnement ; injection du provider d’analyse ; événements normalisés (`D9`) | Sélection conforme à la configuration ; provider injecté dans le pipeline ; Web testable indépendamment | Test sélection provider ; test injection ; test normalisation des événements |
| **M10 — Bout en bout et production** | Corpus gelé ; benchmark après autorisation ; tests E2E ; validation production | Aucun appel réel avant autorisation ; métriques critiques séparées ; aucune erreur financière critique masquée par une moyenne | E2E Web/WhatsApp ; tests de non-régression T-010 à T-017, T-022 à T-030, T-054 à T-057 ; revue des logs et secrets |

Le cœur financier déterministe reste la seule source de vérité (`D7`). Aucune écriture ne précède la confirmation utilisateur. Aucun mock ni simulation n’est présenté comme un test réel.

## 8. Tests d’acceptation prioritaires

1. Un `402` ou `429` ne déclenche aucun appel de secours (A, D3).
2. Le code d’erreur d’origine est préservé dans la réponse (B).
3. La transcription utilise un identifiant STT autorisé (C).
4. Un quota atteint bloque l’appel avant toute requête réseau (D).
5. Un coût réel est enregistré avec les onze dimensions (E).
6. `X-Request-Id` figure dans les métadonnées d’appel (F).
7. Une issue incertaine bloque le retry tant que l’état n’est pas vérifié (G).
8. Le provider WhatsApp est sélectionné selon la configuration, pas figé sur le simulateur (H).
9. Le provider d’analyse est transmis au webhook et au pipeline (I).
10. Toute opération propose un aperçu et attend une confirmation explicite avant écriture (D7).
11. Un transfert interne laisse le total de trésorerie inchangé (T-028, T-029). Pour T-035, le transfert interne est neutre mais la vente Mobile Money de 6 000 FCFA produit un effet net de **+6 000 FCFA** sur la trésorerie totale.
12. Une vente à crédit n’augmente pas la trésorerie (T-010, T-011, T-031, T-034).

## 9. Gel du corpus — exécuté

1. Les 60 décisions humaines sont arrêtées et portées dans `docs/M5_09_REVUE_OPERATIONNELLE_CORPUS.md`.
2. La source historique `docs/M5_04_PROTOCOLE_BENCHMARK_IA.md` n’est pas modifiée ; son hash reste `391e62d41ea886553b53ba05bd2b589d9ca5e99a3d2abe11bc19113652445e62`.
3. La copie gelée est `docs/M5_CORPUS_GELE_2026-11-30.md`. Elle contient les 60 cas, messages originaux, résultats attendus, statuts finaux et marqueurs de référence LLM.
4. Commande exécutée deux fois : `sha256sum docs/M5_CORPUS_GELE_2026-11-30.md`.
5. **Ancienne empreinte, remplacée** le 2026-11-30 après correction de l’effet net de T-035 : `ba9aad301901c8d695cd68a2595a2dcff193f09c5536a4d2fae39a275b4550bf`. Elle est conservée dans l’historique et ne s’applique plus au fichier courant.
6. **Hash complet courant** (identique lors des deux vérifications indépendantes du 2026-11-30) : `b18b586050916f6bcc5201c1bf98e45384abe39acb3efd632e1576d3ffddaeda`.
7. Date initiale du gel : 2026-11-30. Date de correction T-035 et de nouveau gel : 2026-11-30. Branche : `dev`. HEAD : `cbfe887486e2f4c34a8dd4978e7dc0c51ab71852`. Validateur : Team Lead.
8. Réserves acceptées consignées : T-005, T-013, T-020, T-022, T-024, T-027, T-046, T-058, T-060.
9. Toute modification ultérieure imposera une nouvelle version datée et un nouveau hash.
10. Aucun appel facturé ni benchmark n’est autorisé ; la liste blanche RodiumAI reste vide.

## 10. État des appels et du code

Aucun appel API, aucun benchmark, aucune intégration simulée présentée comme réelle, aucun secret, aucune modification de code ou de configuration, aucun commit, push, merge, reset, rebase ou déploiement. Le rapport Git avant/après est au §1.

*Fin du document. M5 est documentairement clôturé et le corpus est gelé. L’implémentation M6 à M10 n’a pas commencé et nécessite la vérification des modèles autorisés ainsi qu’une autorisation explicite pour tout appel facturé.*
