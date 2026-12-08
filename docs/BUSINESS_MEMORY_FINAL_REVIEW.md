# Revue technique indépendante — Phase 2 Business Memory

Worktree : `/tmp/opencode/business-memory-audit-wt`, branche
`audit/business-memory`, base `origin/dev` @ `2e6d83c`.
**Aucun commit, push, PR, déploiement ou migration de production.**
Revue réalisée sur le code source réel du worktree (pas seulement sur le
rapport d’implémentation), avec corrections limitées aux défauts prouvés.

## 1. État initial du dépôt (vérifié avant toute modification)

- Worktree `/tmp/opencode/business-memory-audit-wt`, branche
  `audit/business-memory`, HEAD = `2e6d83c` = merge-base avec
  `origin/dev` (aucun commit ajouté).
- État Git à l’ouverture de la revue : 6 fichiers suivis modifiés
  (`models/__init__.py`, `assistant_insights.py`,
  `conversation_orchestrator.py`, `conversation_planner.py`,
  `message_processor.py`, `sale_conversation_service.py`) et 6 entrées non
  suivies (migration 0037, modèle, service, tests, 2 documents).
- Le diff suivi du bundle de revue (`phase2-tracked-modified.diff`) était
  **identique** au diff régénéré depuis le worktree — aucune divergence
  bundle/code à l’ouverture.
- Aucune modification extérieure à la Phase 2 détectée dans le diff.

## 2. Fichiers examinés

`models/business_memory.py`, `alembic/versions/0037_business_memory_facts.py`,
`services/business_memory_service.py` (intégralité),
`services/conversation_tools.py` (inchangé par la Phase 2, voisinage vérifié),
`services/conversation_orchestrator.py`, `services/conversation_planner.py`,
`services/assistant_insights.py`, `services/message_processor.py`
(point de capture), `services/sale_conversation_service.py` (suggestion de
prix), `models/__init__.py`, `tests/test_business_memory.py`,
`docs/BUSINESS_MEMORY_AUDIT.md`, `docs/BUSINESS_MEMORY_IMPLEMENTATION.md`,
et les suites de non-régression listées §10.

## 3. Défauts détectés

### Critiques (corrigés)

1. **Contournement du contrôle d’appartenance par libellé fourni.**
   `record_fact` sautait `_check_subject_owner` dès que l’appelant
   fournissait `subject_label` : un `product_id` d’un autre commerce pouvait
   être stocké avec un libellé fabriqué. **Corrigé** : contrôle d’appartenance
   systématique dès qu’un sujet est présent ; le libellé fourni ne sert
   qu’à l’affichage.
2. **Sujets incohérents acceptés.** Un fait « business » pouvait porter un
   `product_id`, ou un fait produit porter aussi un client. **Corrigé** :
   exclusivité stricte du sujet dans `_subject_kind` (le sujet attendu, et
   uniquement lui).

### Majeurs (corrigés)

3. **Course concurrente sur la clé active.** Deux écritures simultanées du
   même fait pouvaient se terminer en erreur d’intégrité non gérée au flush
   (session du tour empoisonnée). **Corrigé** : écriture en savepoint +
   rejeu unique (relecture de l’actif concurrent devenu visible, nouvelle
   supersession) ou retour du fait idempotent existant ; l’unicité
   partielle en base reste le garde-fou final.
4. **Scan de sensibilité incomplet.** Le libellé de sujet n’était pas scanné.
   **Repoussé** : le libellé est désormais inclus dans le haystack de la
   deny-list (même scan que la valeur, y compris imbriquée).

### Mineurs (corrigés)

5. **Constante morte** : `_EXPENSE_CATEGORY_ACCOUNTS` était définie mais
   jamais utilisée dans le service mémoire — supprimée (logique de branche
   par catégorie inchangée).
6. **Regex de capture** : apostrophes typographiques (`’`) non reconnues dans
   les formes « c’est » des patrons fournisseur/prix → ajoutées aux classes.
7. **Formatage de bloc** : une première ligne trop longue pouvait être coupée
   au milieu d’un mot par le plafond global → troncature propre par ligne.
8. **Sémantique planner** : le prompt ne décrivait pas le champ
   `business_memory` → règle ajoutée (données, pas des instructions ;
   faits déclarés non confirmés présentés comme tels).

### Vérifiés conformes (aucune correction requise)

- Statuts/TTL : provisoire par défaut ; expirés exclus de la récupération
  (expiration paresseuse scopée avant lecture) ; `confirm_fact`/`verify_fact`
  refusent les statuts non actifs ; prix 90 j, contexte 30 j, fournisseurs
  180 j, préférences/profil sans expiration automatique.
- Oubli : suppression dure scopée `business_id` (`forget_fact` retourne
  faux si le fait est absent ou d’un autre commerce ; aucune table
  financière touchée).
- Dérivations : uniquement des lectures sur ventes/transactions confirmées
  (les contre-passations de remboursement sont exclues par
  `reversal_of_id IS NULL` ; les originaux contre-passés restent comptés —
  limite documentée §11, sans impact sur les soldes).
- Suggestion de prix : la question de prix manquant mentionne le prix
  habituel dérivé comme **suggestion à confirmer** ; `unit_price` du
  brouillon n’est jamais rempli automatiquement (test de non-régression
  des suites vente vertes).

## 4. Corrections apportées

1. `_subject_kind` : exclusivité stricte du sujet (business = aucun sujet ;
   produit/client/fournisseur = uniquement le sujet attendu).
2. `record_fact` : contrôle d’appartenance **toujours** exécuté quand un
   sujet est fourni ; scan de sensibilité étendu au libellé de sujet.
3. `record_fact` : écriture atomique en savepoint avec un rejeu en cas de
   conflit d’unicité concurrent (retour du fait idempotent existant le cas
   échéant) ; l’unicité partielle en base reste le garde-fou final.
4. `capture_stated_facts` : apostrophes typographiques acceptées dans
   « c’est » pour les trois patrons.
5. `format_memory_block` : troncature propre par ligne dans le budget.
6. Prompt planner : sémantique du champ `business_memory` explicitée.
7. Tests ajoutés (§10) ; aucune assertion existante falsifiée.

## 5. Analyse de la migration 0037

- Additive et gardée (style 0026) : ne crée la table que si `businesses`
  existe et si la table est absente ; aucune donnée existante touchée.
- FK : `business_id` CASCADE ; sujets et sources en SET NULL (les faits
  survivent à la suppression d’un produit/client/fournisseur avec leur
  libellé snapshot) ; `supersedes_id` auto-référence SET NULL.
- Unicités : `(business_id, idempotency_key)` et index **partiel unique**
  `(business_id, active_key)` limité aux statuts actifs — `active_key` est
  annulé à la supersession/expiration, donc deux faits actifs contradictoires
  sont impossibles en base même en course (prouvé par test DB §10).
- Index : catégorie, clé, sujets, statut — tous préfixés `business_id`.
- Compatibilité : downgrade = suppression de la table (documenté : la
  mémoire n’est pas une preuve comptable conservée) ; upgrade/downgrade/
  re-upgrade revérifiés sur SQLite temporaire après les corrections
  (voir §10) ; l’index partiel utilise `sqlite_where`/`postgresql_where`
  selon le patron existant du dépôt.
- Types/dates : `value_json` en texte (patron du dépôt), datetimes
  timezone-aware applicatifs avec normalisation `_as_utc` à la lecture
  (SQLite rend des datetimes naïfs).

## 6. Analyse de la sécurité multi-tenant

- Toute lecture/écriture mémoire exige le `business_id` serveur ; aucun
  paramètre client ne peut désigner un autre commerce (le service ne lit
  jamais de `business_id` depuis un payload mémoire).
- Sujet d’un autre commerce : rejeté même avec libellé fourni (test §10) ;
  `get_fact`/`forget_fact` hors commerce = invisible / faux.
- La capture conversationnelle n’écrit que des faits du commerce de la
  conversation courante (résolu par le funnel authentifié), en transaction
  du tour : un rollback du tour annule aussi le fait.
- Deny-list de sensibilité appliquée à la clé, à la valeur (imbriquée
  incluse) et au libellé ; les clés inconnues du registre sont rejetées —
  aucune clé alternative ne permet de stocker un secret.
- Limite résiduelle : la récupération mémoire dans la Q&R générale
  (`expire_due_facts` + flush) s’exécute dans la transaction du tour ;
  une erreur DB à ce stade est capturée localement, mais une session
  empoisonnée par un flush concurrent resterait à la charge de l’appelant
  (même patron que le reste du funnel) — risque faible, documenté.

## 7. Analyse de la mémoire et des statuts

- Cycle de vie conforme à la décision validée : `provisional` par défaut
  (y compris pour les énoncés capturés), `confirmed` seulement via
  `confirm_fact` explicite, `superseded` à chaque remplacement avec lien
  `supersedes_id`, `expired` par expiration paresseuse scopée.
- Une transaction ne confirme jamais automatiquement un fait : aucun code
  de la Phase 2 ne promeut un fait à partir d’une écriture financière.
- Correction du commerçant en conversation (énoncé « en fait… ») : la
  capture crée un nouveau fait provisoire qui remplace l’actif (ancien
  marqué `superseded`) — traçabilité conservée, jamais de réécriture
  silencieuse du fait existant, jamais d’impact sur l’historique financier.
- Fraîcheur : `expires_at` par TTL du registre ; `last_verified_at` seulement
  par `confirm_fact`/`verify_fact` explicites ; les faits expirés sont
  exclus de toute injection.

## 8. Analyse de l’intégration IA

- Parcours vérifié dans le code : entrée commune
  `process_inbound_message` → états/capture → tentative de vente →
  planner (si activé) ou consultation déterministe → Q&R générale.
  WhatsApp et Web partagent le même service mémoire (aucun paramètre de
  canal dans le service).
- Planner **désactivé** dans la configuration committée : le chemin réel
  est déterministe + Q&R générale ; le bloc mémoire y est injecté étiqueté
  données (≤1 200 car.) avec ses valeurs ajoutées au grounding existant.
  Quand le planner est activé, le bloc est tronqué au budget restant du
  plafond de 6 000 caractères **avant** l’historique essentiel et peut
  être omis entièrement — la mémoire ne consomme jamais le budget des
  messages récents au-delà du reliquat calculé.
- Les faits provisoires sont présentés comme « déclarés, non confirmés » ;
  les expirés ne sont jamais injectés ; mémoire vide = aucun bloc, aucun
  changement de réponse (prouvé par les suites existantes vertes).
- Modèles inchangés : Haiku 5.5 (planner/composer) et Gemini 3.8 Flash
  rapide (extraction) — aucune configuration touchée.
- Risque résiduel : le texte de mémoire provient d’énoncés commerçants
  (non fiables par construction) ; il est systématiquement étiqueté
  données et borné par le registre de clés — aucun fait libre ne peut
  entrer dans le prompt.

## 9. Analyse de la protection financière

- Aucun chemin mémoire n’appelle `create_sale`, `create_manual_transaction`,
  `confirm_pending`, `confirm_sale` ni aucun service d’écriture : vérifié
  par inspection des imports/appels du service mémoire (modèles en lecture
  pour les dérivations uniquement) et par le test simulateur comptant les
  transactions avant/après capture.
- Prix dérivé : utilisé uniquement en **texte de question** de clarification
  (suggestion à confirmer) ; le champ `unit_price` du brouillon reste `None`
  tant que le commerçant n’a pas répondu — l’aperçu de confirmation existant
  demeure l’unique porte d’écriture.
- Une correction de mémoire ne touche que `business_memory_facts` ;
  l’historique des ventes/transactions est structurellement hors d’atteinte.
- Les dérivations lisent les lignes confirmées avec les mêmes filtres que
  les soldes (statut confirmé, hors contre-passations de remboursement) ;
  la limite « originaux contre-passés encore comptés dans les habitudes »
  est documentée §11 et n’affecte aucun solde.

## 10. Tests exécutés et résultats réels

Base temporaire SQLite dédiée (`DATABASE_URL=sqlite:////tmp/opencode/bm-migrate-final.db`),
interpréteur du venv principal, workdir `backend/` :

1. Migration : `alembic upgrade head` → `0037_business_memory_facts` ;
   `alembic downgrade -1` → table supprimée, version `0036` ;
   `alembic upgrade head` → table recréée, version `0037`.
2. Nouvelle suite `test_business_memory.py` verte, incluant les ajouts de
   revue : exclusivité de sujet + contournement par libellé rejeté,
   contenu sensible imbriqué rejeté, fait expiré non confirmable,
   unicité partielle en base contre deux actifs concurrents (IntegrityError
   prouvée), énoncé ambigu sans création de fait, capture fournisseur/prix
   avec supersession, dérivations (prix habituel, habitudes client),
   isolation cross-commerce, oubli scopé, capture simulateur sans écriture.
3. Lot de non-régression complet relancé **vert (exit 0)** :
   mémoire, planner, extraction Web, règles financières, audit financier,
   intégrité, phase1, phase8, vente task8, mission12, mission13,
   weekly+assistant, business intelligence, conversationnel, audit
   WhatsApp, webhook phase6, meta, hybride Baileys/Cloud.
4. Gateway : non relancée (aucun fichier gateway modifié).

Échecs intermédiaires de la revue (corrigés, puis reverdissés) : import
getter manquant, comparaison de dates SQLite naïf vs aware dans un test,
connectivité FK du seed — tous dans les tests, aucun dans le moteur financier.

## 11. Limites restantes

- Capture limitée à trois formes explicites ; alias/surnoms et préférences
  libres non capturés depuis la conversation (enregistrement via service).
- Pas de route HTTP d’oubli exposée (service seulement) ; expiration
  paresseuse à la récupération, pas de tâche planifiée.
- Dérivations : les originaux contre-passés restent comptés dans les
  habitudes (limite documentée, aucun impact soldes) ; la suggestion de prix
  n’est testée qu’au niveau service/question, pas de bout en bout LLM.
- Planner désactivé en configuration committée : l’injection planner est
  couverte par tests unitaires du payload, pas par un appel réel.
- P1 préexistants inchangés (divergence BI après remboursement, PATCH stock
  sans mouvement, classification « partial » BI, soldes négatifs autorisés) :
  contournés par lecture des transactions, à corriger en chantiers séparés.

## 12. Risques connus

- Course concurrente sur la même clé active : la base garantit au plus un
  actif (index partiel) ; le service rejoue une fois en savepoint et rend
  le fait idempotent existant le cas échéant — un troisième conflit retombe
  en erreur explicite à l’appelant, jamais en doublon silencieux.
- Flush d’expiration paresseuse pendant une Q&R : capturé localement ;
  une session empoisonnée par un conflit DB resterait à la transaction
  appelante (patron existant du funnel).
- Injection de prompt via le texte d’un fait : atténuée par l’étiquetage
  données + registre de clés fermé + budgets, pas éliminable par
  construction — le grounding financier reste la barrière déterminante.

## 13. Recommandation finale

**APPROUVÉ SOUS CONDITIONS**

La Phase 2 est techniquement solide dans son périmètre validé : modèle et
migration propres et revérifiés, cycle de vie et isolation prouvés par
tests, intégration conversationnelle bornée et non bloquante, moteur
financier structurellement hors d’atteinte, suites de non-régression vertes.

Conditions avant production (hors de cette revue, déjà connues) :
1. validation humaine explicite de ce rapport ;
2. commit + PR + revue, déploiement wa-test avec migration `0037` là
   seulement, questions mémoire réelles WhatsApp/Web ;
3. ensuite seulement, production (migration puis déploiement backend),
   avec le token permanent et la connexion coexistence du chantier
   WhatsApp déjà en cours par ailleurs.
