# Mission — Connecter le LLM maître de BizSense AI

Rapport d'exécution — 5 décembre 2026

Périmètre : branche `feature/voice-assistant-upgrade`, worktree isolé
`/tmp/bizsense-voice-upgrade`. Travail commité en `65f443f`, puis
`feature/voice-assistant` fast-forwardée sur ce même commit. Aucun push,
aucun déploiement.

---

## 1. Audit préalable (Phase 0)

### 1.1 État Git

- Branche de travail : `feature/voice-assistant-upgrade`, commit `65f443f`.
- `feature/voice-assistant` : fast-forwardée sur `65f443f` (même commit,
  aucun commit de merge).
- `origin/feature/voice-assistant` : reste à `a2c3957`, non poussé.
- Dépôt principal : `/home/nestor/Documents/Bizsense ai`, branche
  `fix/backup-script-versioning` (`4493971`).
- Worktrees voisins d'autres agents non modifiés.
- Six stashes existants conservés, aucun supprimé.
- Aucun reset, aucun checkout destructif, aucun push.

### 1.2 Architecture conversationnelle avant modification

Le pipeline partagé est `process_inbound_message()` → `_handle_turn()`.
WhatsApp (`channel="whatsapp"`) et Voice (`channel="web_voice"`) l'utilisent
déjà. Avant cette mission :

- aucune décision métier centrale par un LLM ;
- routage par règles déterministes (`assistant_insights`,
  `business_advisor`, `intent_classifier`, `transaction_extraction`) ;
- `message_rewriter` optionnel, désactivé par défaut ;
- `answer_business_question_with_ai` optionnel, désactivé par défaut ;
- analyse financière Rodium optionnelle, désactivée par défaut ;
- seuls les modèles de transcription étaient réellement autorisés.

### 1.3 Configuration observée localement (noms uniquement)

Variables présentes dans `backend/.env` :

- `RODIUM_API_KEY` (présente, valeur non affichée)
- `AI_GATEWAY_ALLOWED_MODELS` (présente)
- `TRANSCRIPTION_PROVIDER` (présente)
- `WHATSAPP_BUSINESS_PHONE_NUMBER`
- `WHATSAPP_PHONE_NUMBER_ID`

Contenu vérifié sans afficher les valeurs :

- la liste blanche contient exactement deux entrées, toutes deux STT :
  Gemini 3.5 Transcribe et Whisper/GPT-4o-mini Transcribe ;
- `anthropic/claude-haiku-5-5` est **absent** de la liste blanche locale ;
- `CONVERSATION_PLANNER_PROVIDER` est **absent** : le planificateur reste
  désactivé ;
- la clé Rodium est présente.

Conclusion : aucun appel LLM ne pouvait passer la passerelle localement
(échec fermé). Aucune vérification Render n'est possible depuis cet
environnement : les variables Render n'ont pas été lues.

### 1.4 Modèles du registre

Modèles vérifiés et disponibles dans `_VERIFIED_MODELS` :

- LLM : `anthropic/claude-haiku-5-5`, `google/gemini-3.8-flash`,
  `google/gemini-3.5-flash-lite`
- STT : `google/gemini-3.5-transcribe`, `openai/gpt-transcribe`,
  `openai/gpt-4o-mini-transcribe`, `whisper-large-v3`,
  `google/gemini-3.5-transcribe-live`, `mistral/voxtral-mini-3b-2507`

Seuls les modèles à la fois vérifiés **et** présents dans
`AI_GATEWAY_ALLOWED_MODELS` peuvent être appelés.

### 1.5 Route Web

Sur la branche `feature/voice-assistant`, l'interface Web ne dispose pas d'une
route texte dédiée : `/api/assistant/voice/turn` traite l'audio et le canal
`web_voice`. Aucun simulateur WhatsApp n'est utilisé.

Après fusion dans `dev`, la route texte Web existe déjà :
`/api/assistant/text/turn`, canal `web_text`. Elle appelle le même
`process_inbound_message` et bénéficie donc automatiquement du planificateur,
sans passer par le simulateur WhatsApp.

---

## 2. Décision d'architecture

Claude Haiku 5.5 via RodiumAI devient le cerveau conversationnel central.
Le branchement respecte l'architecture existante :

- un seul point d'entrée réseau : `execute_http_call` de l'AI Gateway ;
- aucun contournement de la liste blanche, des quotas, des budgets, des
  délais ni de la comptabilité des tokens ;
- catalogue d'outils **fermé et en lecture seule** : il ne s'agit pas d'un
  tool calling générique, ce qui reste compatible avec la décision
  antérieure documentée dans `docs/AI_MODERNIZATION_2026-11-30.md` ;
- `business_id` toujours injecté côté serveur, jamais fourni par le modèle.

Nouveaux features de passerelle : `conversation_plan` et
`conversation_compose`.

---

## 3. Pipeline final

```text
Utilisateur
→ WhatsApp / Web texte / Voice
→ normalisation + garde-fous déterministes existants
→ planificateur Claude Haiku 5.5 (conversation_plan)
   → intention + outils choisis dans un catalogue fermé
→ validation Pydantic stricte du plan
→ exécution backend des outils avec business_id serveur
→ réponse :
   - mode court : template déterministe ancré sur les résultats ;
   - mode analyse : rédacteur Claude (conversation_compose)
→ contrôle d'ancrage numérique de chaque réponse rédigée
→ réponse affichée / lue
```

En cas d'échec (Rodium indisponible, timeout, JSON invalide, confiance
faible, outil inconnu, réponse non ancrée) : retour `None` et reprise du
pipeline déterministe existant. Aucune opération financière n'est écrite par
le LLM.

---

## 4. Fichiers créés ou modifiés

### Créés

- `backend/app/services/conversation_tools.py` — catalogue fermé de 12 outils
  en lecture seule, schémas d'arguments stricts, exécution déterministe.
- `backend/app/services/conversation_planner.py` — plan JSON strict,
  validation de politique, appel `conversation_plan`.
- `backend/app/services/answer_composer.py` — rédaction ancrée, contrôle
  numérique, template de repli.
- `backend/app/services/conversation_orchestrator.py` — orchestration du tour,
  historique borné, repli.
- `backend/app/tests/test_conversation_planner.py` — 29 tests hors ligne.

### Modifiés

- `backend/app/core/config.py` — bloc de configuration du planificateur.
- `backend/app/services/ai_gateway/contracts.py` — deux nouveaux features.
- `backend/app/services/ai_gateway/registry.py` — Claude Haiku 5.5 autorisé
  pour `conversation_plan` et `conversation_compose`.
- `backend/app/services/ai_gateway/gateway.py` — délais et plafonds de sortie
  des deux features.
- `backend/app/services/business_advisor.py` — fonctions publiques en lecture
  seule exposant les calculs existants.
- `backend/app/services/message_processor.py` — branchement du planificateur
  avant la réponse déterministe, uniquement hors brouillon d'opération.

---

## 5. Outils métier exposés (lecture seule)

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

Aucun outil d'écriture, de confirmation ou d'annulation. Les arguments sont
validés par Pydantic avec `extra="forbid"`. `business_id` est refusé dans les
arguments.

---

## 6. Sécurité financière

- Le LLM ne peut jamais enregistrer une vente, une dépense, un remboursement,
  un crédit ou un mouvement de stock.
- Toute intention d'écriture est renvoyée au flux déterministe existant :
  aperçu puis confirmation explicite, écriture backend seule.
- Le planificateur ne reçoit jamais `business_id` ni accès direct à la base.
- Les montants d'une réponse rédigée doivent tous provenir des résultats
  d'outils ; sinon la réponse est rejetée et remplacée par un template.
- Les erreurs et replis sont journalisés sans clé, sans donnée financière
  sensible et sans conversation complète.

---

## 7. Mémoire conversationnelle

- Fenêtre bornée à 8 messages (`conversation_history_max_messages`).
- Historique strictement limité à la conversation courante.
- Aucune réutilisation d'une confirmation en attente d'une autre
  conversation ou d'un autre canal.
- Les références temporelles (« Et la semaine dernière ? ») sont résolues par
  le planificateur à partir du contexte fourni.

---

## 8. Coûts, performance, observabilité

- Un appel planificateur par tour de consultation.
- Second appel rédacteur **uniquement** en mode `analysis` ; le mode court
  utilise le template déterministe.
- Délais : 20 s planificateur, 15 s rédacteur.
- Plafonds de sortie : 1 500 tokens planificateur, 1 200 tokens rédacteur
  (réservation budgétaire : 2 000 / 1 500).
- Maximum 4 appels d'outils par tour.
- Confiance minimale : 0,55.
- Entrée planificateur plafonnée à 6 000 caractères (limite passerelle :
  12 000).
- Quotas, budgets, latence, tokens et coût estimé restent gérés par l'AI
  Gateway existant.
- Aucun prompt ni message utilisateur n'est journalisé.

---

## 9. Résultats des tests

Exécution hors ligne, sans appel RodiumAI payant.

| Suite | Tests | Résultat |
|---|---:|---|
| Planificateur (contrat, outils, HTTP simulé, scénarios) | 29 | 29 réussis |
| Voice (canal, intelligence, pending, ventes, finalisation) | 93 | 93 réussis |
| Conversation / ventes | 75 | 75 réussis |
| Migrations / readiness | 16 | 14 réussis, 2 ignorés |
| AI Gateway / budgets / usage | 122 | 122 réussis |
| Suite backend complète | 1 224 | 1 223 réussis, 1 échec d'environnement |

L'unique échec de la suite complète est
`test_m4_backup_script.py` : le script `backups/backup_prod.sh` existe dans le
dépôt principal mais n'est pas suivi par Git et n'était pas présent dans le
worktree. Le test passe dès que ce fichier opérationnel est présent. Aucun
lien avec les changements de cette mission.

Les tests du planificateur couvrent notamment :

- les dix énoncés demandés ;
- l'absence de chiffres inventés ;
- l'absence d'écriture sans confirmation ;
- l'isolation entre commerces ;
- l'isolation entre conversations et l'historique borné ;
- la résistance à une injection de prompt ;
- le rejet des outils inconnus ;
- le repli déterministe ;
- le parsing d'une réponse RodiumAI simulée et le rejet d'un JSON invalide ;
- la vérification que l'appel porte bien `provider=rodium`,
  `model=anthropic/claude-haiku-5-5`, `feature=conversation_plan` ou
  `conversation_compose`.

### Tests non exécutés et raisons

- **Appel RodiumAI réel** : non exécuté, aucun appel payant autorisé dans
  cette phase et aucune vérification de facturation disponible.
- **Vérification Render** : impossible sans accès à la console Render.
- **Parcours texte Web de bout en bout** : la route existe sur `dev`
  (`/api/assistant/text/turn`) et est couverte par la suite backend ; aucun
  test manuel d'interface n'a été effectué dans cette phase.
- **Déploiement production** : hors périmètre, aucun déploiement effectué.
- **WhatsApp réel** : les tests utilisent le fournisseur simulé existant ;
  aucun message WhatsApp réel n'a été envoyé.

---

## 10. Ce qui est réellement actif

| Élément | État |
|---|---|
| Code du planificateur et du rédacteur | implémenté |
| Catalogue d'outils fermé | implémenté et testé hors ligne |
| Branchement dans le pipeline partagé | implémenté et testé hors ligne |
| Appel réel RodiumAI | **non exécuté** (aucun appel payant) |
| `CONVERSATION_PLANNER_PROVIDER=rodium` | **non configuré localement** |
| `anthropic/claude-haiku-5-5` dans la liste blanche | **non configuré localement** |
| Configuration Render | **non vérifiée** (aucun accès) |
| Déploiement production | **non effectué** |

Tant que la liste blanche ne contient pas
`rodium:anthropic/claude-haiku-5-5` et que
`CONVERSATION_PLANNER_PROVIDER` ne vaut pas `rodium`, le planificateur reste
inactif et le pipeline déterministe fonctionne à l'identique.

---

## 11. Procédure d'activation contrôlée sur Render

À exécuter par un opérateur disposant de l'accès Render, sans recréer les
variables existantes :

1. Vérifier que `RODIUM_API_KEY` existe déjà.
2. Dans `AI_GATEWAY_ALLOWED_MODELS`, **ajouter** l'entrée
   `rodium:anthropic/claude-haiku-5-5` sans supprimer les entrées STT
   existantes.
3. Ajouter `CONVERSATION_PLANNER_PROVIDER=rodium`.
4. Laisser `CONVERSATION_COMPOSER_ENABLED=true` (valeur par défaut) ou la
   désactiver pour n'utiliser que le template déterministe.
5. Redéployer, puis vérifier dans les journaux qu'aucun
   `conversation_plan_fallback` ni `answer_composer_fallback` ne se répète.
6. Tester un tour réel : « Combien ai-je vendu cette semaine ? », puis
   « Et la semaine dernière ? », puis une question d'analyse.
7. En cas d'anomalie, remettre `CONVERSATION_PLANNER_PROVIDER=none` : le
   pipeline déterministe reprend immédiatement.

---

## 12. Limites et étapes restantes

- Vérifier la configuration Render réelle (liste blanche, provider, clé).
- Exécuter un premier appel RodiumAI réel encadré et vérifier le coût, la
  latence et la conformité de la réponse.
- Vérifier la cohérence du parcours texte Web sur `dev`
  (`/api/assistant/text/turn`, canal `web_text`) après activation du
  planificateur.
- Faire valider par le Team Lead le libellé exact du modèle
  `anthropic/claude-haiku-5-5` auprès de RodiumAI avant activation.
- Surveiller les quotas `conversation_plan` et `conversation_compose` via
  l'administration IA existante.

---

## 13. Corrections issues des retours mentor (2026-12-06)

Trois défauts signalés après le test du site déployé.

### 13.1 Enregistrement vocal : « 0 minute » et capture vide

- Le chronomètre d'enregistrement ne tournait que si un `AudioContext`
  existait. Sur les navigateurs où il échoue, l'interface restait bloquée sur
  `0:00` alors que la capture continuait. Le chronomètre est désormais
  indépendant de l'analyseur.
- Le lecteur `<audio>` affichait `0:00` parce qu'un WebM produit par
  `MediaRecorder` ne porte pas de durée dans ses métadonnées. Un composant
  `VoiceAudio` force le calcul de la durée et affiche la durée réellement
  mesurée à côté du lecteur.
- `recorder.requestData()` est appelé avant l'arrêt pour livrer le dernier
  morceau audio : certains navigateurs ne le fournissaient qu'à ce moment.
- Le seuil de détection de parole passe de `0,015` à `0,008` et la parole
  minimale de `250 ms` à `180 ms` : une voix calme n'est plus prise pour du
  silence. Un arrêt volontaire est toujours envoyé, même sous le seuil.

### 13.2 Compréhension : la vente s'ouvre avec le bon montant et la bonne date

- Un aperçu de vente expose des **lignes** (`quantity`, `unit_price`,
  `line_total_hint`) et une date au niveau de l'aperçu (`sale_date`), pas une
  opération avec `amount` et `occurred_at`. Le formulaire lisait la forme
  « transaction » : le champ Montant restait vide et la date était remplacée
  par celle du jour.
- Les conversions sont centralisées dans `src/lib/draftMapping.js` et
  couvertes par `draftMapping.test.js`.
- Le formulaire de vente envoie une correction de **ligne** (`lines`) et non
  une opération financière ; la date d'un aperçu de vente n'est plus modifiable
  dans ce formulaire, pour ne pas laisser croire qu'elle sera appliquée.
- `GET /api/assistant/text/turn` expose désormais `sale_date`,
  `payment_method` et `customer_name` au niveau de l'extraction.

### 13.3 Déploiement

Le backend Render observé pointait encore sur `c6abbc1`, antérieur au
planificateur conversationnel. Les corrections ci-dessus et le planificateur
ne seront visibles qu'après redéploiement du backend et du frontend sur la
tête de `dev`. La compréhension orale dépend en outre de
`TRANSCRIPTION_PROVIDER` (`rodium` ou `openai`) et de sa clé : sans
transcription configurée, le message reste « non compris » quel que soit le
planificateur.

### 13.4 Boucle de clarification et transcription (2026-12-06)

Un test réel a montré des tours vocaux transcrits « ... » suivis de la même
question répétée, et un aperçu pollué par `Précision: ... Précision: ...`.

- Le texte transcrit est désormais refusé s'il ne contient ni lettre ni
  chiffre : la réponse est « Je n'ai pas pu comprendre… », aucun tour n'est
  créé.
- Une réponse inexploitable pendant une clarification ne modifie plus
  l'aperçu : le bot redemande l'information (cash / mobile money, client,
  montant, comptes) et conserve l'aperçu intact.
- Le blob `MediaRecorder` est converti en WAV PCM mono 16 kHz avant l'envoi
  (`src/lib/wav.js`). Le WAV est décodé de façon fiable par tous les
  fournisseurs STT, possède une durée connue et élimine les ellipses dues au
  conteneur WebM. En cas d'échec de conversion, le blob d'origine est conservé.
- La synthèse vocale attend le chargement des voix, appelle `resume()`, est
  débloquée par un premier geste utilisateur (`prime()`) et signale
  honnêtement « Voix indisponible » quand l'appareil n'a aucune voix.
- L'écoute automatique attend 350 ms après la fin de la lecture pour éviter de
  capter l'écho de la synthèse.
