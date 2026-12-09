# Plan d'implémentation de l'intelligence BizSense AI

**Statut :** proposition à valider, aucun code modifié
**Base :** `origin/dev` au commit `cb57aa2`
**Date :** 9 décembre 2026

---

## 1. Règles d'exécution

Ces règles s'appliquent à tous les chantiers.

1. **Aucune implémentation avant validation explicite de ce plan.**
2. **Une branche par chantier.** Pas de branche fourre-tout.
3. **Aucune modification de la PR #36.** Elle est auditée séparément.
4. **Aucun push direct sur `dev`.** Toute intégration passe par une PR revue.
5. **Aucun déploiement production automatique.** Render reste manuel.
6. **Aucune activation LLM par défaut.** Les drapeaux restent fermés.
7. **Aucune migration destructive.** Les migrations sont additives et réversibles.
8. **Aucun secret dans le dépôt.**
9. **Chaque lot a des tests et un critère de sortie mesurable.**
10. **Un lot sans preuve n'est pas déclaré terminé.**

Commandes de référence :

```bash
# Backend
cd backend
"/home/nestor/Documents/Bizsense ai/backend/.venv/bin/python" -m pytest -o addopts='' -q

# Frontend
npm test
```

---

## 2. Séquence des lots

| Lot | Sujet | Priorité | Dépendance |
|---|---|---|---|
| WP0 | Configuration, déploiement, baseline | P0 | aucune |
| WP1 | Montants en mots | P0 | WP0 |
| WP2 | Multi-opérations | P0 | WP1 |
| WP3 | Extraction de vente et champs manquants | P1 | WP1, WP2 |
| WP4 | Paquet de contexte et suivi | P1 | WP1 |
| WP5 | Activation du planificateur et évaluation | P1 | WP4 |
| WP6 | Advisor 1.0 | P1 | WP5 |
| WP7 | Business Memory | P2 | PR #36, WP5 |
| WP8 | Proactivité, voix, langues | P2 | WP6 |

---

## 3. WP0 : configuration, déploiement et baseline

### Objectif

Rendre l'existant visible, configurable et mesurable avant d'ajouter de l'intelligence.

### Tâches

1. **Inventaire de configuration**
   - lister les variables réellement nécessaires ;
   - vérifier `AI_GATEWAY_ALLOWED_MODELS` ;
   - vérifier `conversation_planner_provider` ;
   - vérifier les providers de vente, d'analyse et de transcription ;
   - documenter les valeurs de staging et de production sans secret.

2. **Déploiement**
   - vérifier la procédure Render ;
   - redéployer `dev` sur le backend de production ;
   - vérifier `/health`, une conversation simulée et un parcours de confirmation ;
   - consigner la version déployée.

3. **Corpus gelé**
   - 100 à 200 phrases représentatives ;
   - catégories : vente, dépense, stock, crédit, remboursement, transfert, correction, question, ambiguïté ;
   - anonymisation ;
   - versionnement dans le dépôt ;
   - format lisible et exécutable.

4. **Baseline**
   - exécuter le corpus sur le code actuel ;
   - mesurer montants exacts, opérations correctes, clarifications, replis ;
   - publier les résultats.

5. **Observabilité minimale**
   - compteurs de repli ;
   - latence par étape ;
   - coût par appel ;
   - erreurs provider ;
   - aucune donnée personnelle dans les logs.

### Fichiers concernés

- `backend/app/core/config.py` (documentation seulement)
- `docs/ENVIRONMENT_VARIABLES.md`
- `docs/DEPLOYMENT_PROCEDURE.md`
- nouveau : `backend/app/tests/fixtures/intelligence_corpus.json`
- nouveau : `scripts/evaluate_intelligence.py` ou équivalent
- nouveau : `docs/BIZSENSE_INTELLIGENCE_BASELINE.md`

### Tests

- test de chargement du corpus ;
- test d'exécution du harnais ;
- test de non-régression sur 10 phrases de référence ;
- vérification qu'aucun secret n'est loggé.

### Critère de sortie

- production alignée sur `dev` ;
- baseline publiée ;
- corpus exécutable en une commande ;
- configuration documentée.

### Risque

Faible techniquement, élevé opérationnellement à cause du déploiement manuel.

---

## 4. WP1 : montants en mots

### Objectif

Corriger le défaut critique « 30 mille » devenu 1 000.

### Cause identifiée

`_extract_amounts` dans `transaction_extraction.py` traite « mille » comme un montant autonome de 1 000 et ignore le nombre qui le précède. `find_word_amounts` et `parse_french_number` existent dans `french_numbers.py` mais ne sont pas correctement branchés sur ce chemin.

### Tâches

1. Analyser les chemins d'appel de `_extract_amounts`.
2. Ajouter une détection des séquences « nombre + mille/million/milliard ».
3. Éviter les doublons entre montant numérique et montant en mots.
4. Gérer :
   - « 30 mille » ;
   - « trente mille » ;
   - « deux mille cinq cents » ;
   - « un million » ;
   - « 1,5 million » si le produit le permet ;
   - les espaces insécables et les virgules.
5. Conserver le comportement actuel sur les montants numériques.
6. Ajouter des tests unitaires et des scénarios de conversation.
7. Vérifier que le montant retenu est cohérent avec le type d'opération.

### Fichiers concernés

- `backend/app/services/french_numbers.py`
- `backend/app/services/transaction_extraction.py`
- `backend/app/tests/test_transaction_extraction.py` ou équivalent
- `backend/app/tests/test_bot_audit_scenarios.py`
- `backend/app/tests/test_voice_channel.py`

### Tests obligatoires

| Phrase | Attendu |
|---|---|
| « J'ai vendu 30 mille » | 30 000 |
| « J'ai vendu trente mille » | 30 000 |
| « J'ai payé 2 mille » | 2 000 |
| « J'ai payé deux mille cinq cents » | 2 500 |
| « J'ai vendu 45 000 francs » | 45 000 |
| « J'ai vendu 1,5 million » | 1 500 000 si accepté |
| « J'ai vendu 30 mille et payé 2 mille » | deux montants distincts |

### Critère de sortie

- 100 % des cas du tableau passent ;
- aucune régression sur les montants numériques ;
- le corpus affiche au moins 95 % de montants exacts.

### Risque

Moyen. Le risque principal est de casser les montants déjà corrects ou de confondre quantité et prix.

---

## 5. WP2 : multi-opérations

### Objectif

Ne plus perdre silencieusement une opération dans un message composé.

### Tâches

1. Cartographier `_split_operations` et ses limites.
2. Découper proprement :
   - vente + dépense ;
   - vente + remboursement ;
   - dépense + transfert ;
   - plusieurs ventes ;
   - plusieurs dépenses.
3. Traiter les connecteurs : « et », « puis », « aussi », virgule, point.
4. Gérer les montants en mots dans chaque fragment.
5. Produire un aperçu unique listant toutes les opérations.
6. Si un fragment est ambigu, demander une clarification ciblée sans perdre les autres.
7. Interdire la perte silencieuse : si un fragment ressemble à une opération et n'est pas traité, le signaler.
8. Ajouter des tests de non-perte.

### Fichiers concernés

- `backend/app/services/transaction_extraction.py`
- `backend/app/services/message_processor.py`
- `backend/app/ai/sale_extraction.py`
- `backend/app/tests/test_phase8_mvp_conversation.py`
- `backend/app/tests/test_bot_audit_scenarios.py`
- nouveau : `backend/app/tests/test_multi_operation_extraction.py`

### Tests obligatoires

| Phrase | Attendu |
|---|---|
| « vendu 2 sacs à 1500 chacun, transport 500 cash » | 2 opérations |
| « vendu 30 mille, transport 2 mille, Koffi a remis 5 mille » | 3 opérations |
| « vendu 10 000 cash et payé 3 000 de transport » | 2 opérations |
| « vendu 5 000 à crédit à Afi et remboursé 2 000 » | vente à crédit + remboursement |
| « j'ai vendu 10 000 » | 1 opération, pas de découpage abusif |

### Critère de sortie

- 90 % de multi-opérations correctes sur le corpus ;
- 0 opération perdue sur les scénarios testés ;
- aperçu lisible avec toutes les opérations.

### Risque

Élevé. Le découpage peut créer de fausses opérations. La prudence impose de préférer une clarification à une écriture fausse.

---

## 6. WP3 : extraction de vente et champs manquants

### Objectif

Rendre le parcours de vente cohérent, surtout quand le provider simulé ou le LLM est utilisé.

### Tâches

1. Comparer l'extracteur déterministe et le provider de vente sur le même corpus.
2. Corriger les cas où le provider produit :
   - un produit « mille » ;
   - une quantité sans prix unitaire ;
   - un `amount_paid` incohérent ;
   - un moyen de paiement inconnu alors qu'il est présent.
3. Renforcer `compute_missing_fields` et `compute_ambiguity`.
4. Ajouter une détection du client et du crédit.
5. Vérifier la cohérence entre `amount_paid`, `payment_method` et `paid_in_full`.
6. Tester les corrections après aperçu.
7. Ne jamais présenter un brouillon de vente comme une opération confirmée.

### Fichiers concernés

- `backend/app/ai/sale_extraction.py`
- `backend/app/services/sale_conversation_service.py`
- `backend/app/services/transaction_extraction.py`
- `backend/app/tests/test_sale_extraction.py`
- `backend/app/tests/test_phase8_mvp_conversation.py`
- `backend/app/tests/test_bot_audit_scenarios.py`

### Critère de sortie

- 95 % de champs obligatoires correctement identifiés sur le corpus de ventes ;
- aucune vente confirmée avec un prix unitaire incohérent ;
- les corrections restent disponibles.

### Risque

Moyen. Le provider simulé est un banc de test, pas une intelligence. Il ne faut pas sur-optimiser pour lui.

---

## 7. WP4 : paquet de contexte et suivi de conversation

### Objectif

Donner au planificateur un contexte métier fiable et améliorer les questions de suivi.

### Tâches

1. Créer un service de contexte, par exemple `backend/app/services/conversation_context_packet.py`.
2. Construire le paquet à partir des services existants :
   - profil ;
   - période ;
   - activité ;
   - trésorerie ;
   - créances ;
   - stock ;
   - qualité ;
   - mémoire validée, si disponible ;
   - session ;
   - politique.
3. Borner la taille et documenter le budget.
4. Marquer les données manquantes ou incertaines.
5. Injecter le paquet dans le planificateur.
6. Étendre `conversation_context.py` pour :
   - « et hier ? » ;
   - « et la semaine dernière ? » ;
   - « et mes dépenses ? » ;
   - « pourquoi ? » ;
   - « et pour ce produit ? ».
7. Tester l'isolation avec deux commerces.
8. Tester l'absence de données personnelles inutiles.

### Fichiers concernés

- `backend/app/ai/conversation_context.py`
- `backend/app/services/conversation_planner.py`
- `backend/app/services/conversation_orchestrator.py`
- `backend/app/services/assistant_insights.py`
- nouveau : `backend/app/services/conversation_context_packet.py`
- nouveau : `backend/app/tests/test_conversation_context_packet.py`

### Critère de sortie

- paquet produit en moins de 100 ms sur les données de test ;
- 0 fuite entre commerces ;
- suivi correct sur au moins 20 questions de suivi ;
- taille sous le budget défini.

### Risque

Moyen. Un contexte trop riche peut augmenter le coût et diluer l'attention du modèle.

---

## 8. WP5 : activation du planificateur et évaluation

### Objectif

Prouver que le planificateur apporte de la valeur avant de l'activer en production.

### Tâches

1. Activer en staging :
   - `conversation_planner_provider = "rodium"` ;
   - `conversation_planner_model = "anthropic/claude-haiku-5-5"` ;
   - `AI_GATEWAY_ALLOWED_MODELS = "rodium:anthropic/claude-haiku-5-5,rodium:google/gemini-3.8-flash"` ;
   - clé API fournie par l'environnement.
2. Vérifier que le refus d'un modèle non autorisé reste effectif.
3. Exécuter le corpus de 50 scénarios.
4. Comparer :
   - déterministe seul ;
   - planificateur Claude Haiku 5.5 ;
   - planificateur avec Gemini 3.8 Flash pour la compréhension rapide.
5. Mesurer :
   - réussite ;
   - nombres inventés ;
   - outils choisis ;
   - latence ;
   - coût ;
   - taux de repli.
6. Décider du mode par défaut :
   - `short` pour les consultations simples ;
   - `analysis` pour les explications.
7. Documenter la décision.

### Fichiers concernés

- `backend/app/core/config.py`
- `backend/app/services/conversation_planner.py`
- `backend/app/services/conversation_orchestrator.py`
- `backend/app/services/answer_composer.py`
- `backend/app/services/ai_gateway/registry.py`
- `backend/app/tests/test_conversation_planner.py`
- `backend/app/tests/test_ai_gateway.py`
- nouveau : `docs/BIZSENSE_INTELLIGENCE_STAGING_REPORT.md`

### Critère de sortie

- 90 % de réussite sur 50 scénarios ;
- 0 nombre inventé ;
- coût par conversation documenté ;
- latence p95 sous le seuil ;
- décision écrite : activation ou non.

### Risque

Élevé. C'est le premier contact avec un vrai modèle en conditions proches de la production. Il faut un budget et un plan de repli.

---

## 9. WP6 : Advisor 1.0

### Objectif

Transformer les constats en priorités actionnables, sans sortir de la prudence.

### Tâches

1. Créer un service `backend/app/services/business_advisor_v1.py` ou étendre `business_advisor.py` proprement.
2. Définir les signaux :
   - tendance de ventes ;
   - marge ;
   - trésorerie ;
   - créances ;
   - stock ;
   - qualité des données.
3. Calculer chaque signal côté backend.
4. Classer par impact, urgence, fiabilité et effort.
5. Produire un format structuré.
6. Ajouter un outil `get_business_priorities`.
7. Brancher le planificateur sur cet outil.
8. Ajouter des garde-fous :
   - pas de conseil fiscal ou juridique ;
   - pas de prévision certaine ;
   - pas de donnée manquante inventée ;
   - pas de recommandation si la couverture est trop faible.
9. Tester avec des jeux de données :
   - commerce sain ;
   - trésorerie tendue ;
   - créances anciennes ;
   - stock faible ;
   - données incomplètes.
10. Faire une évaluation humaine sur 20 à 30 recommandations.

### Fichiers concernés

- `backend/app/services/business_advisor.py`
- `backend/app/services/conversation_tools.py`
- `backend/app/services/assistant_insights.py`
- `backend/app/tests/test_business_advisor.py`
- nouveau : `backend/app/tests/test_advisor_v1.py`
- nouveau : `docs/BIZSENSE_ADVISOR_V1_EVALUATION.md`

### Critère de sortie

- 100 % des observations reliées à une preuve ;
- 0 conseil réglementé ;
- 70 % de recommandations jugées utiles ;
- 50 % d'actions appliquées sur le panel ;
- 0 donnée inventée.

### Risque

Élevé. Un mauvais conseil peut coûter de l'argent au commerçant. La prudence prime sur la couverture.

---

## 10. WP7 : Business Memory

### Objectif

Intégrer une mémoire utile, après revue de la PR #36.

### Prérequis

- revue humaine de la PR #36 ;
- décision explicite : fusion, adaptation ou réimplémentation ;
- validation du modèle de données ;
- validation de la politique de conservation.

### Tâches

1. Auditer le code de `origin/audit/business-memory`.
2. Vérifier :
   - isolation tenant ;
   - absence de données sensibles ;
   - source et date ;
   - suppression ;
   - migration ;
   - tests.
3. Décider du mode d'intégration.
4. Ajouter les types de mémoire validés.
5. Ajouter une interface de consultation et suppression.
6. Brancher la mémoire sur le paquet de contexte.
7. Tester :
   - deux commerces ;
   - suppression ;
   - expiration ;
   - donnée contradictoire ;
   - donnée obsolète.
8. Documenter la politique.

### Fichiers concernés

- selon la décision : fichiers de la PR #36 ou nouveau service
- `backend/app/services/conversation_context_packet.py`
- `backend/app/services/conversation_planner.py`
- nouveau : `backend/app/tests/test_business_memory_integration.py`
- nouveau : `docs/BIZSENSE_MEMORY_POLICY.md`

### Critère de sortie

- 0 fuite ;
- 95 % de précision ;
- suppression effective ;
- mémoire utilisée dans 30 % des conversations pilotes ;
- aucune donnée sensible.

### Risque

Élevé. La mémoire est la fonctionnalité qui peut le plus vite devenir intrusive ou fausse.

---

## 11. WP8 : proactivité, voix et langues

### Objectif

Étendre les canaux sans casser la confiance.

### Tâches

1. **Proactivité**
   - politique de fréquence ;
   - plage horaire ;
   - seuil de pertinence ;
   - désinscription ;
   - mesure de l'utilité.

2. **Voix**
   - vérifier la qualité STT sur le corpus ;
   - clarifier les transcriptions ambiguës ;
   - conserver les mêmes garde-fous ;
   - ne pas ajouter de TTS sans validation.

3. **Langues**
   - compléter l'anglais sur les parcours principaux ;
   - préparer l'éwé et le mina avec des locuteurs ;
   - ne jamais annoncer une langue non validée.

### Fichiers concernés

- `backend/app/services/whatsapp_proactive_engine.py`
- `backend/app/services/notification_worker.py`
- `backend/app/api/routes/assistant_voice.py`
- `backend/app/services/voice_turn_service.py`
- `backend/app/ai/assistant_language.py`
- `backend/app/tests/test_voice_channel.py`
- `backend/app/tests/test_ai_language_and_proxy.py`

### Critère de sortie

- désinscription proactif < 5 % ;
- 90 % de transcriptions exploitables ;
- anglais validé sur les parcours principaux ;
- aucune promesse de langue non disponible.

### Risque

Moyen. La voix et les langues sont visibles, donc une régression se remarque vite.

---

## 12. Stratégie de test

### Tests unitaires

- parsing des montants ;
- découpage des opérations ;
- champs manquants ;
- outils ;
- contexte ;
- mémoire ;
- Advisor.

### Tests de scénarios

- vente simple ;
- vente à crédit ;
- remboursement partiel ;
- dépense ;
- transfert ;
- correction ;
- annulation ;
- question de consultation ;
- question de suivi ;
- question de priorisation ;
- message ambigu.

### Tests de non-invention

- réponse avec un nombre absent ;
- réponse avec une somme calculée par le modèle ;
- réponse avec une donnée d'un autre commerce ;
- réponse avec une donnée absente.

### Tests d'isolation

- deux commerces ;
- deux conversations ;
- deux utilisateurs ;
- mémoire ;
- outils ;
- logs.

### Tests de performance

- latence déterministe ;
- latence planificateur ;
- latence rédacteur ;
- coût par conversation.

### Tests de régression

- corpus gelé ;
- comparaison avant/après ;
- seuils bloquants en CI.

---

## 13. Portes CI

Chaque PR doit passer :

1. tests unitaires backend ;
2. tests de scénarios ;
3. tests d'isolation ;
4. tests de non-invention ;
5. tests frontend si l'interface change ;
6. vérification de migration ;
7. audit des dépendances ;
8. évaluation du corpus pour les lots concernés.

Une PR qui touche à l'intelligence doit inclure :

- un avant/après sur le corpus ;
- le coût estimé ;
- le risque de régression ;
- le plan de repli.

---

## 14. Déploiement et rollback

### Environnements

1. local ;
2. staging ;
3. production pilote ;
4. production générale.

### Règles

- activation par drapeau ;
- liste blanche par environnement ;
- quotas par environnement ;
- un pilote limité avant généralisation ;
- surveillance des erreurs et du coût ;
- rollback par désactivation du drapeau, sans redéploiement si possible.

### Rollback

- planificateur : repasser `conversation_planner_provider` à `none` ;
- rédacteur : désactiver `conversation_composer_enabled` ;
- mémoire : désactiver la lecture de mémoire ;
- Advisor : retirer l'outil du catalogue ;
- proactivité : couper le drapeau et le consentement.

Le socle déterministe doit rester opérationnel dans tous les cas.

---

## 15. Observabilité

### Journaux

- identifiant de corrélation ;
- fonctionnalité ;
- modèle ;
- latence ;
- statut ;
- coût estimé ;
- raison de repli.

Jamais :

- prompt ;
- réponse brute ;
- secret ;
- donnée personnelle inutile.

### Métriques

- taux de succès ;
- taux de clarification ;
- taux de correction ;
- taux de repli ;
- nombres inventés ;
- latence ;
- coût ;
- erreurs provider ;
- fuites détectées.

### Alertes

- chute du taux de succès ;
- hausse du taux de repli ;
- dépassement de quota ;
- coût anormal ;
- erreur d'isolation.

---

## 16. Sécurité et conformité

Checklist avant chaque mise en production :

- [ ] aucune donnée d'un autre commerce ;
- [ ] aucun outil d'écriture exposé au modèle ;
- [ ] confirmation obligatoire ;
- [ ] liste blanche fermée ;
- [ ] quotas actifs ;
- [ ] logs sans contenu ;
- [ ] secrets hors dépôt ;
- [ ] migration réversible ;
- [ ] suppression de mémoire testée ;
- [ ] politique de conservation documentée.

---

## 17. Branches et commits

Format proposé :

- `feat/intelligence-wp0-baseline`
- `fix/intelligence-wp1-word-amounts`
- `feat/intelligence-wp2-multi-operations`
- `fix/intelligence-wp3-sale-fields`
- `feat/intelligence-wp4-context-packet`
- `feat/intelligence-wp5-planner-staging`
- `feat/intelligence-wp6-advisor-v1`
- `feat/intelligence-wp7-memory`
- `feat/intelligence-wp8-proactivity-voice`

Chaque branche part de `dev` à jour. Une PR par lot. Revue obligatoire. Pas de merge automatique.

---

## 18. Définition de terminé

Un lot est terminé quand :

1. le code est revu ;
2. les tests passent ;
3. le corpus avant/après est publié ;
4. les seuils sont atteints ;
5. la documentation est à jour ;
6. le rollback est documenté ;
7. aucune régression n'est constatée ;
8. la validation humaine est explicite.

---

## 19. Décisions humaines nécessaires avant de commencer

1. Valider ce plan.
2. Choisir le périmètre du pilote.
3. Fixer le budget IA.
4. Trancher D1, D4 et D5.
5. Planifier P0-2.
6. Décider du sort de la PR #36.
7. Valider la politique de mémoire.
8. Valider le niveau de conseil autorisé dans Advisor 1.0.
9. Confirmer que le backend Render peut être redéployé.
10. Confirmer que le bot WhatsApp peut être appairé pour les tests terrain.

---

## 20. Ordre recommandé

1. WP0, sans toucher au produit.
2. WP1 et WP2, corrigent les erreurs financières.
3. WP3, stabilise la vente.
4. WP4, prépare le contexte.
5. WP5, prouve la valeur du planificateur.
6. WP6, construit la différenciation.
7. WP7, ajoute la continuité après revue de la PR #36.
8. WP8, étend les canaux.

Les lots WP1 et WP2 peuvent être menés en parallèle si les fichiers touchés ne se chevauchent pas trop. Les autres sont séquentiels.

---

## 21. Livrables attendus

- code et tests pour chaque lot ;
- rapport de baseline ;
- rapport de staging ;
- rapport d'évaluation Advisor ;
- politique de mémoire ;
- tableau de bord ;
- documentation de configuration ;
- note de décision pour chaque activation.

---

## 22. Point de validation

Ce plan n'autorise aucune implémentation. Il doit être validé, amendé ou rejeté avant la création de la première branche.

Une fois validé, le premier travail est WP0, pas WP6. La tentation de construire l'Advisor avant de corriger les montants doit être refusée : elle produirait des conseils brillants sur des chiffres faux.
