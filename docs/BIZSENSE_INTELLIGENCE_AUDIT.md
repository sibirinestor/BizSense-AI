# Audit d'intelligence BizSense AI

**Base auditée :** `origin/dev` au commit `cb57aa2` (merge PR #50, jeton QR gateway)
**Date :** 9 décembre 2026
**Nature :** audit en lecture seule, sans modification de code, sans appel fournisseur réel, sans accès aux données de production
**Worktree :** `tmp/worktrees/intelligence-audit` en detached HEAD sur `cb57aa2`

---

## 1. Objet et méthode

La question posée est simple : quelle intelligence BizSense AI apporte-t-il réellement aujourd'hui, et quelle part relève de la promesse, de la conception ou d'un code non activé ?

Cet audit croise quatre types de preuves :

1. **Le code exécuté sur `dev`** : routage, planificateur, catalogue d'outils, rédacteur, consultations, rapports, proactivité, voix, mémoire, passerelle IA.
2. **Les tests automatisés** : 120 fichiers de test côté backend, dont 45 touchant directement l'intelligence conversationnelle. 37 tests ciblés ont été exécutés pendant l'audit et passent.
3. **Des sondes en mémoire** : extraction déterministe, classificateur d'intention, extracteur de vente simulé, sans écriture en base ni appel réseau.
4. **Les documents existants** : architecture, règles financières, catalogue d'actions, statut multilingue, audit WhatsApp, rapports de fiabilité.

Cet audit ne prouve pas le comportement en production. Il décrit ce que le code de `dev` sait faire, ce qu'il ne sait pas faire, et ce qui reste conditionnel à une configuration ou à une fusion.

---

## 2. Verdict en une page

BizSense AI n'est pas un « chatbot IA » posé sur une base de données. C'est d'abord un **assistant de gestion déterministe**, avec une couche de langage conditionnelle.

Le socle réellement livré :

- extraction d'opérations à partir de phrases françaises courantes ;
- confirmation explicite avant toute écriture ;
- calculs financiers côté backend ;
- consultations cadrées sur les ventes, dépenses, soldes, créances, stock, santé ;
- rapports quotidien, hebdomadaire et mensuel ;
- alertes et relances, sous consentement ;
- passerelle IA avec quotas, liste blanche et contrôle des nombres.

La couche IA existe dans le code, mais elle est **éteinte par défaut** :

- `conversation_planner_provider = "none"` ;
- `financial_analysis_provider = "none"` ;
- `message_understanding_provider = "none"` ;
- `ai_gateway_allowed_models = ""`, donc `resolve_model` renvoie `None` et `execute_http_call` refuse tout modèle non autorisé.

Autrement dit : le code atteint un niveau « assistant augmenté par LLM avec outils en lecture seule », mais la configuration par défaut le ramène à un niveau « assistant déterministe fiable ». Les deux niveaux ne doivent pas être confondus dans le discours produit.

### Tableau de synthèse

| Capacité | État réel sur `dev` | Preuve |
|---|---|---|
| Extraction déterministe d'opérations | Livrée | `transaction_extraction.py`, tests scénarios |
| Confirmation explicite avant écriture | Livrée | `confirmation_service.py`, états de conversation |
| Calculs financiers backend | Livrés | `business_intelligence_service.py`, `activity_aggregator.py` |
| Consultations ventes, dépenses, soldes, créances, stock | Livrées | `assistant_insights.py`, `business_advisor.py` |
| Rapports quotidien, hebdomadaire, mensuel | Livrés | `build_daily_report`, `build_weekly_report`, `build_monthly_report` |
| Planificateur conversationnel Claude Haiku 5.5 | Implémenté, désactivé par défaut | `conversation_planner.py`, `config.py` |
| Outils métier en lecture seule | 12 outils, livrés | `conversation_tools.py` |
| Rédacteur ancré sur les résultats d'outils | Implémenté, conditionnel | `answer_composer.py` |
| Advisor santé, tendances, créances, stock, trésorerie | Partiellement livré, descriptif | `business_advisor.py` |
| Mémoire métier durable | Absente de `dev` | uniquement sur `origin/audit/business-memory`, PR #36 |
| Proactivité WhatsApp | Implémentée, sous consentement | `whatsapp_proactive_engine.py` |
| Voix entrante | STT conditionnel, pas de synthèse vocale | `assistant_voice.py`, `voice_turn_service.py` |
| Anglais | Partiel | `ASSISTANT_MULTILINGUAL_STATUS.md`, tests |
| Éwé et mina | Préférence stockée, parcours indisponible | tests de langue |
| Preuve en production | Non établie | backend Render non redéployé depuis les fusions |

**Conclusion courte :** sur `dev`, BizSense AI est un bon assistant de gestion déterministe, avec une intelligence conversationnelle avancée prête mais non activée. Le niveau perçu par un commerçant dépend donc presque entièrement de la configuration déployée, pas seulement du code.

---

## 3. Architecture réellement exécutée

### 3.1 Un point d'entrée unique

Tous les canaux passent par `backend/app/services/message_processor.py`, fonction `_handle_turn`. WhatsApp, web texte et voix partagent le même moteur. C'est un point fort : une correction bénéficie à tous les canaux.

L'ordre réel du routage est déterministe avant d'être intelligent :

1. contrôles d'identité, de permission et de conversation ;
2. commandes de langue, menu, aide, salutations, remerciements ;
3. confirmation ou correction d'une opération en attente ;
4. commandes de proactivité ;
5. demande de lien du site ;
6. présentation courte en cas de découverte ;
7. extraction d'opération déterministe ;
8. extraction de vente via provider ;
9. consultations et réponses métier ;
10. planificateur conversationnel puis orchestrateur ;
11. repli déterministe.

Le LLM n'est donc pas le point d'entrée. C'est une branche parmi d'autres, appelée seulement quand les parcours déterministes n'ont pas conclu. Ce choix est sain pour la fiabilité, mais il explique aussi pourquoi une phrase mal comprise peut être captée par l'extracteur avant que le planificateur n'ait la parole.

### 3.2 Le socle déterministe

Le socle couvre :

- la détection du type d'opération : vente cash, vente mobile money, dépense, achat de stock, remboursement, transfert interne ;
- la lecture des montants numériques et de certaines formes verbales ;
- la détection du moyen de paiement ;
- la ventilation multi-opérations dans certains cas ;
- la création d'un aperçu soumis à confirmation ;
- l'annulation par écriture inverse liée, avec unicité ;
- le calcul des soldes, marges, créances et alertes.

Ce socle est la vraie force du produit. Il ne dépend ni d'un modèle, ni d'une connexion réseau, ni d'un quota.

### 3.3 Le planificateur conversationnel

Le planificateur est dans `backend/app/services/conversation_planner.py`. Il reçoit la question, un historique borné et un catalogue fermé d'outils. Il retourne un contrat JSON strict :

- intention ;
- appels d'outils, quatre maximum ;
- besoin de clarification ;
- question de clarification ;
- confiance entre 0 et 1 ;
- mode de réponse : `short` ou `analysis`.

Le prompt interdit explicitement au modèle de calculer un montant, d'inventer un chiffre ou d'écrire une opération. Le backend demande ensuite une confirmation explicite pour toute écriture.

Paramètres par défaut :

| Paramètre | Valeur |
|---|---|
| Provider | `none` |
| Modèle | `anthropic/claude-haiku-5-5` |
| Timeout | 20 s |
| Sortie maximale | 1 500 tokens |
| Appels d'outils maximum | 4 |
| Confiance minimale | 0,55 |
| Entrée maximale | 6 000 caractères |
| Historique | 8 messages |

Le planificateur est donc implémenté, mais **inactif** sans `conversation_planner_provider = "rodium"` ou `"auto"`, sans clé API, et sans modèle présent dans `AI_GATEWAY_ALLOWED_MODELS`.

### 3.4 Le catalogue d'outils

Le catalogue contient 12 outils en lecture seule :

1. `get_sales_summary`
2. `get_expenses_summary`
3. `get_cash_flow`
4. `get_account_balances`
5. `get_receivables`
6. `get_top_products`
7. `get_top_expenses`
8. `compare_periods`
9. `get_stock_alerts`
10. `get_data_quality`
11. `get_cash_gap`
12. `get_business_health`

Chaque outil reçoit un identifiant de commerce injecté depuis la session authentifiée, jamais depuis le modèle. Les arguments sont validés par Pydantic. Aucun outil d'écriture financière n'est exposé.

C'est un point de sécurité majeur : même si le modèle hallucine un nom d'outil ou un argument, l'exécution échoue proprement.

### 3.5 Le rédacteur ancré

`backend/app/services/answer_composer.py` rédige la réponse finale à partir des résultats d'outils. Sa règle centrale : tout nombre présent dans la réponse doit apparaître dans les résultats. Un premier contrôle rejette les nombres inventés. Une seule reprise stricte est tentée, puis un template déterministe prend le relais.

Ce mécanisme protège contre le risque le plus grave : un chiffre faux présenté comme vrai. Il ne garantit pas la pertinence sémantique de la réponse, ni la qualité de l'explication. Il garantit seulement que les chiffres cités sont traçables.

### 3.6 Les consultations déterministes

`backend/app/services/assistant_insights.py` reconnaît des thèmes et des périodes :

- ventes ;
- dépenses ;
- solde, caisse, trésorerie, mobile money ;
- créances ;
- stock ;
- santé du commerce ;
- comparaison de périodes ;
- produits les plus vendus ;
- qualité des données ;
- écart de caisse.

Ces consultations ne dépendent pas du LLM. Elles produisent des réponses factuelles et reproductibles.

### 3.7 Les rapports et l'Advisor

`business_intelligence_service.py` construit les rapports quotidien, hebdomadaire et mensuel. Il calcule :

- le chiffre d'affaires confirmé ;
- les encaissements cash et mobile money ;
- les ventes à crédit ;
- les dépenses ;
- les remboursements ;
- les transferts internes ;
- la marge si les coûts d'achat existent ;
- l'écart de caisse si tous les soldes sont déclarés ;
- les alertes stock, créances, ventes, dépenses et caisse, avec déduplication.

`business_advisor.py` répond à des questions de santé, tendance, créances, stock et trésorerie. Il produit des constats chiffrés et des conseils courts. Il ne fait pas de diagnostic causal profond, ne simule pas de scénario et ne classe pas les actions par impact.

### 3.8 La proactivité

`whatsapp_proactive_engine.py` gère :

- le consentement WhatsApp, `False` par défaut ;
- les préférences de notification ;
- les suggestions de stock faible, créances, ventes, dépenses, caisse ;
- les récapitulatifs quotidien et hebdomadaire ;
- la déduplication par clé ;
- une suggestion contextuelle après confirmation.

Les récapitulatifs sont activés par défaut dans la configuration, mais restent bloqués par le consentement. Aucune notification ne crée d'écriture financière.

### 3.9 La voix et les langues

La voix entrante passe par `assistant_voice.py`. La transcription est conditionnelle à un provider STT configuré via la passerelle. Le texte transcrit entre ensuite dans le même moteur conversationnel que WhatsApp et le web.

Il n'y a pas de synthèse vocale. Les réponses vocales sont des textes, pas des audio.

L'état multilingue est honnête :

- français : parcours validé ;
- anglais : aide, menu, confirmations et consultations en lecture seule partiellement couverts ;
- éwé et mina : préférence stockée, mais parcours non disponible, sans fausse promesse.

---

## 4. Configuration et activation

Le code contient une passerelle IA centralisée avec :

- liste blanche de modèles ;
- quotas par marchand et par fonctionnalité ;
- quota global ;
- estimation de coût ;
- enregistrement d'usage ;
- timeouts par fonctionnalité ;
- refus avant appel réseau si le modèle n'est pas autorisé.

Le défaut est un échec fermé. C'est le bon choix de sécurité. Mais cela signifie aussi que **toutes les capacités LLM sont invisibles tant que la configuration n'est pas faite**.

Modèles déclarés dans le registre :

| Modèle | Rôle | Fonctionnalités |
|---|---|---|
| `anthropic/claude-haiku-5-5` | Principal | compréhension, analyse financière, planification, rédaction |
| `google/gemini-3.8-flash` | Rapide | compréhension, extraction de vente, analyse financière |
| `google/gemini-3.5-transcribe` | Transcription | audio |

La présence dans le registre est documentaire. Elle ne vaut pas activation. Il faut aussi :

- une clé API ;
- un provider explicitement choisi ;
- le modèle dans `AI_GATEWAY_ALLOWED_MODELS` ;
- des quotas disponibles.

---

## 5. Comportements observés sur des phrases réelles

Les sondes suivantes ont été exécutées en mémoire, sans écriture en base et sans appel réseau.

### 5.1 Phrase multi-opérations

> « Hier j'ai vendu 30 mille, j'ai payé le transport 2 mille et Koffi m'a remis 5 mille sur ce qu'il me devait. »

Résultat observé :

- intention : vente ;
- une seule opération produite ;
- type : vente cash ;
- montant : 1 000 ;
- catégorie : transport ;
- moyen de paiement : inconnu ;
- question : « Cette vente a été encaissée en cash ou en mobile money ? »

La phrase contient pourtant trois opérations : une vente de 30 000, une dépense de transport de 2 000 et un remboursement de 5 000. Le moteur en perd deux et transforme la troisième en vente de 1 000.

Cause principale : `_extract_amounts` lit « mille » comme 1 000 sans récupérer le nombre qui le précède. « 30 mille » devient donc 1 000, et « 2 mille » devient aussi 1 000. Le découpage multi-opérations existe, mais l'extraction des montants en mots n'est pas branchée correctement sur ce chemin.

### 5.2 Vente simple avec « mille »

> « J'ai vendu 30 mille »

Résultat : vente cash de 1 000, moyen de paiement inconnu.

C'est le même défaut. Il est critique, car « mille » est une formulation courante chez un commerçant.

### 5.3 Vente avec montant numérique

> « Aujourd'hui, j'ai vendu pour 45 000 francs. »

Résultat : vente cash de 45 000 détectée, mais moyen de paiement à clarifier.

Le montant est correct. Le parcours demande une précision utile avant confirmation. C'est un comportement acceptable, à condition que la question soit claire et que l'utilisateur puisse répondre « cash » ou « mobile money ».

### 5.4 Message multi-opérations avec montants numériques

> « J'ai vendu 2 sacs à 1500 chacun, transport 500 cash »

Résultat : les deux opérations sont prévisualisées ensemble. Un test dédié existe et passe.

Le découpage fonctionne donc quand les montants sont numériques. Le problème est spécifique aux montants en mots et à certaines formes implicites.

### 5.5 Extracteur de vente simulé

Sur la phrase multi-opérations, le provider de vente simulé produit :

- une ligne produit « mille » ;
- une quantité de 30 ;
- aucun prix unitaire ;
- un `amount_paid` de 5 ;
- un moyen de paiement inconnu.

Ce résultat n'est pas exploitable tel quel. Il montre que le provider simulé n'est pas un modèle de compréhension robuste : c'est un banc de test déterministe. Il ne faut pas le confondre avec une intelligence de production.

### 5.6 Questions de consultation

| Question | Résultat |
|---|---|
| « Quels clients me doivent encore de l'argent ? » | thème créances reconnu |
| « Comment se porte mon commerce cette semaine ? » | thème santé reconnu |
| « Qu'est-ce que je dois surveiller demain ? » | ni thème ni extracteur ne le reconnaissent |

La troisième question est révélatrice. Elle est pourtant centrale pour un advisor. Le système sait répondre à des questions déjà cadrées, mais pas encore à une demande de priorisation ouverte.

---

## 6. Les cinq limites principales

### Limite 1 : la compréhension des montants et des phrases composées

Le défaut « 30 mille » devenu 1 000 est bloquant. Il touche des phrases ordinaires, pas des cas extrêmes. Tant qu'il existe, toute intelligence conversationnelle au-dessus devient suspecte, car le modèle peut raisonner juste sur des données fausses.

Le découpage multi-opérations est partiel. Il fonctionne avec des montants numériques, pas avec toutes les formes verbales. Une opération peut être silencieusement perdue, ce qui est plus grave qu'une erreur visible.

### Limite 2 : le contexte et la mémoire

Le planificateur reçoit au maximum 8 messages et 6 000 caractères. Le résolveur de suivi (`conversation_context.py`) gère quelques formes courtes : « et hier ? », « et mes dépenses ? ». Au-delà, le système oublie.

La mémoire métier durable n'est pas sur `dev`. Elle vit sur `origin/audit/business-memory` et dans la PR #36, non fusionnée. Un commerçant ne peut donc pas encore dire « souviens-toi que je paie mon loyer le 5 » ou « mon fournisseur habituel, c'est Koffi » et retrouver cette information plus tard.

### Limite 3 : l'Advisor reste descriptif

Le système sait dire ce qui s'est passé. Il sait moins dire pourquoi, ce qui compte le plus, et quoi faire ensuite.

Il manque :

- un diagnostic causal prudent ;
- un classement des priorités ;
- une explication des écarts ;
- des scénarios simples (« si je réduis cette dépense », « si je relance ce client ») ;
- un plan d'action hebdomadaire.

L'Advisor 1.0 n'est donc pas encore un produit fini. C'est une brique de constats.

### Limite 4 : la proactivité, la voix et les langues sont partielles

La proactivité existe, mais elle est sous consentement et sans politique de fréquence fine. La voix entrante existe, mais sans synthèse vocale. L'anglais est partiel. L'éwé et le mina sont annoncés comme non disponibles, ce qui est honnête, mais ne constitue pas encore une différenciation.

### Limite 5 : l'activation et la preuve terrain

Les fonctions IA sont désactivées par défaut. La liste blanche est vide. Le backend de production n'a pas été redéployé depuis les dernières fusions. Il n'existe pas de tableau de bord qualité, coût et latence par conversation.

Conséquence : personne ne peut affirmer aujourd'hui, preuves en main, que l'assistant IA fonctionne en production sur un corpus réel de commerçants. Le code le permet, la preuve manque.

---

## 7. Fiabilité financière et sécurité

Points solides vérifiés :

- calculs financiers côté backend ;
- confirmation explicite avant écriture ;
- expiration des confirmations en attente ;
- idempotence des tours ;
- écritures inverses liées et uniques ;
- outils LLM en lecture seule ;
- identifiant de commerce injecté depuis la session ;
- contrôle des nombres dans la réponse ;
- quotas et liste blanche ;
- journalisation sans prompt ni secret ;
- P0-1/D3 fusionné : `is_open_receivable` centralise l'ouverture des créances, y compris les alias legacy en lecture.

Points encore ouverts :

- P0-2 : les signes des écritures inverses ne sont pas encore harmonisés dans toutes les ventilations et dans le snapshot ;
- les incohérences de créances exclues ne produisent pas d'alerte agrégée ;
- les volumes réels de lignes `partial` ou incohérentes ne sont pas mesurés ;
- la configuration de production n'est pas auditable depuis le dépôt ;
- le déploiement Render reste manuel sur plan gratuit.

---

## 8. Documentation et preuves manquantes

Quatre documents cités dans les échanges ou les rapports sont introuvables dans les refs consultés :

- `docs/BIZSENSE_ADVISOR_AUDIT.md`
- `docs/BIZSENSE_FINANCIAL_CONSISTENCY_PLAN.md`
- `docs/BIZSENSE_FINANCIAL_DECISIONS.md`
- `docs/SYSCOHADA_PHASE1_FINAL.md`

Ils ne doivent pas être utilisés comme preuve d'un travail livré. S'ils existent ailleurs, ils doivent être rattachés à un commit ou à une PR vérifiable.

Les documents Business Memory existent uniquement sur `origin/audit/business-memory` :

- `docs/BUSINESS_MEMORY_AUDIT.md`
- `docs/BUSINESS_MEMORY_IMPLEMENTATION.md`
- `docs/BUSINESS_MEMORY_FINAL_REVIEW.md`

Ils décrivent une conception et une implémentation candidates, pas une capacité disponible sur `dev`.

---

## 9. Couverture de test

- 120 fichiers de test backend.
- 45 fichiers liés à l'intelligence, la conversation, la voix, la proactivité ou les rapports.
- 37 tests ciblés exécutés pendant l'audit : planificateur, intelligence conversationnelle, scénarios d'audit bot. Résultat : 37 passés.

Les tests couvrent bien :

- le contrat du planificateur ;
- le refus des modèles non autorisés ;
- l'ancrage des nombres ;
- l'isolation des conversations ;
- les scénarios de vente, dépense, crédit, remboursement, correction ;
- la proactivité et les récapitulatifs ;
- la transcription et les langues.

Ils ne couvrent pas encore :

- un corpus massif de phrases réelles de commerçants ;
- les montants en mots dans tous les chemins ;
- la qualité perçue des réponses de l'Advisor ;
- la latence et le coût en conditions réelles ;
- les scénarios de production avec données volumineuses.

---

## 10. Ce qui est réellement différenciant aujourd'hui

1. **La confiance financière.** Les chiffres viennent du backend, pas du modèle. C'est rare dans les assistants IA.
2. **La confirmation explicite.** Aucune écriture silencieuse. Le commerçant garde le contrôle.
3. **Le contexte local.** FCFA, cash, mobile money, crédit client, stock, français courant.
4. **La traçabilité.** Chaque réponse analytique peut être reliée à des résultats d'outils.
5. **La dégradation propre.** Si le LLM tombe, le déterministe continue.

Ce n'est pas encore la différenciation d'un « advisor intelligent ». C'est la fondation indispensable pour y arriver sans mentir au commerçant.

---

## 11. Recommandation d'audit

Ne pas ajouter de nouvelle couche de modèle avant d'avoir corrigé et mesuré les fondations.

Ordre recommandé :

1. corriger les montants en mots et le découpage multi-opérations ;
2. instrumenter la qualité, la latence et le coût ;
3. activer le planificateur en staging sur un corpus gelé ;
4. construire l'Advisor 1.0 au-dessus des calculs existants ;
5. intégrer Business Memory après validation de la PR #36 ;
6. étendre la proactivité, la voix et les langues.

Le détail est dans `BIZSENSE_INTELLIGENCE_ARCHITECTURE.md`, `BIZSENSE_INTELLIGENCE_ROADMAP.md` et `BIZSENSE_INTELLIGENCE_IMPLEMENTATION_PLAN.md`.
