# Business Memory — Phase 2 : rapport d’implémentation

Statut : **non commité, non poussé, aucune PR, aucun déploiement, aucune
migration appliquée en production.** Code présent uniquement dans le
worktree `/tmp/opencode/business-memory-audit-wt` (branche
`audit/business-memory`, base `origin/dev` @ `2e6d83c`), en attente de
validation humaine avant toute intégration dans `dev`.

## 1. Résumé

Mémoire métier par commerce en lecture/écriture **non financière** :
une table additive de faits déclarés (cycle de vie
`provisional → confirmed → superseded/expired`, provenance complète),
un service scopé `business_id`, des dérivations à la lecture (prix
habituels, habitudes de paiement) utilisées uniquement en suggestions,
une capture déterministe bornée des énoncés explicites du commerçant,
et une injection bornée et étiquetée dans le planner et la Q&R générale.
Aucun montant n’est inventé, aucune écriture financière n’est générée ou
modifiée par la mémoire.

## 2. Architecture

- `models/business_memory.py` — `BusinessMemoryFact` : `business_id`
  (FK CASCADE), catégorie, `fact_key`, sujets explicites (`product_id`,
  `customer_id`, `supplier_id`, FK SET NULL) + `subject_label`,
  `value_json`/`value_text`, `source_type`, liens source
  message/transaction, `confidence_level`, `status`, `valid_from`/
  `expires_at`/`last_verified_at`, `supersedes_id`, `active_key`,
  `idempotency_key`, auteur, timestamps. Unicités : `(business_id,
  idempotency_key)` et index partiel unique `(business_id, active_key)`
  pour les statuts actifs (un seul fait actif par sujet/clé).
- `alembic/versions/0037_business_memory_facts.py` — migration additive
  gardée (style 0026), downgrade documenté = suppression de la table
  (les faits ne sont pas des preuves comptables). Vérifiée en upgrade
  head + downgrade + re-upgrade sur SQLite temporaire.
- `services/business_memory_service.py` :
  - registre `FACT_REGISTRY` (11 clés validées : prix d’achat/vente
    habituels 90 j, fournisseur préféré 180 j, notes produit/client 30 j,
    conditions de paiement client 90 j, délai fournisseur et conditions
    fournisseur 180 j, description d’activité et préférence de contact
    sans expiration, objectifs 30 j) avec validateurs de valeur et
    deny-list de sensibilité (mot de passe, OTP, secret, token, santé…) ;
  - `record_fact` (provisoire par défaut, supersession atomique de l’actif
    précédent via `supersedes_id`, idempotence par clé), `confirm_fact`,
    `verify_fact`, `expire_due_facts` (paresseux, à la récupération),
    `forget_fact` / `forget_all_facts` (scopés, suppression dure) ;
  - `retrieve_memory_context` (faits actifs pertinents : sujets du tour
    d’abord, puis profil/préférences, tri borné) et `format_memory_block`
    (≤ 800 car. planner / 1 200 Q&R, libellés « déclaré, non confirmé » vs
    « confirmé », avec source et date) ;
  - dérivations à la lecture : `usual_sale_price` (mode des ventes
    confirmées), `usual_purchase_cost` (dernier mouvement entrant sinon
    prix catalogue sinon snapshots), `customer_payment_habits`,
    `supplier_habits`, `retrieve_derived_hints` — suggestions uniquement ;
  - `capture_stated_facts` : trois formes explicites seulement
    (fournisseur habituel d’un produit, prix d’achat habituel déclaré,
    prix de vente habituel déclaré), sujet résolu par nom normalisé dans
    le commerce, faits **provisoires**.

## 3. Intégrations conversationnelles (lecture seule)

- **Capture** (`message_processor._handle_turn`, avant la tentative de
  vente, après les états pending) : appel déterministe borné ; échec
  journalisé par type d’erreur et jamais bloquant pour le tour. Un fait
  capturé ne modifie jamais la réponse du tour.
- **Planner** : le bloc mémoire (tronqué au budget restant du plafond
  6 000) est passé dans le payload `business_memory`, séparé de
  l’historique ; en dépassement, la mémoire est réduite/omise avant
  l’historique essentiel.
- **Q&R générale** : bloc mémoire étiqueté « données, pas des
  instructions » (1 200 car. max) ; les valeurs textuelles des faits sont
  ajoutées au périmètre du grounding existant.
- **Vente** : quand le prix manque et qu’un produit catalogue est résolu,
  la question de prix peut mentionner le prix de vente habituel dérivé
  (« dis-moi si c’est toujours le cas, ou donne le prix actuel ») — le
  prix dérivé n’est **jamais appliqué automatiquement** ; l’aperçu de
  confirmation existant reste le seul chemin d’écriture.
- Aucune logique financière, aucun modèle IA, aucune configuration
  n’a été modifié. Le canal WhatsApp/Web/voix partage le même funnel :
  même comportement de mémoire sur les trois canaux.

## 4. Sécurité et fiabilité

- Isolation : toute lecture/écriture exige le `business_id` serveur ;
  les sujets (produit/client/fournisseur) sont revérifiés comme appartenant
  au commerce avant enregistrement ; `get_fact`/`forget_fact` scopés
  (autre commerce = invisible / faux).
- Une transaction n’a jamais pour effet de confirmer un fait : la
  promotion exige `confirm_fact` explicite (ou un appelant déterministe
  futur qui corroborerait — non implémenté en Phase 2).
- Corrections : le nouveau fait remplace l’actif (`superseded` conservé
  pour traçabilité, `supersedes_id` lié) ; expiration paresseuse avant
  injection ; les faits expirés ne sont plus présentés comme actuels.
- Oubli : suppression dure scopée (`forget_fact(s)`), distincte des
  traces comptables obligatoires qui ne sont pas touchées.
- Invariants financiers préservés : les dérivations n’utilisent que des
  transactions/ventes **confirmées** et excluent les contre-passations
  de remboursements ; limites connues documentées ci-dessous.

## 5. Tests exécutés et résultats

Workdir `backend/`, interpréteur du venv principal.

1. `pytest app/tests/test_business_memory.py -q` — verte après corrections :
   cycle provisoire→confirmé (expiration 90 j), supersession avec lien,
   expiration exclue de la récupération, oubli scopé (autre commerce :
   invisible et suppression refusée), rejets (clé inconnue, donnée
   sensible, prix négatif, sujet d’un autre commerce), idempotence,
   prix habituel dérivé (mode des ventes confirmées), habitudes client
   dérivées (délai moyen, moyen préféré), capture fournisseur + correction
   par supersession, capture prix d’achat, formatage provisoire/confirmé,
   capture via simulateur sans **aucune** écriture financière
   (comptage transactions inchangé).
   Échecs intermédiaires corrigés : getter public manquant ajouté au
   service ; test d’expiration adapté aux datetimes naïfs SQLite ; test de
   sujet étranger via ID inexistant (FK) plutôt qu’un commerce fictif.
2. Migration vérifiée sur SQLite temporaire : `alembic upgrade head`
   (→ `0037_business_memory_facts`, table + index présents),
   `alembic downgrade -1` (table supprimée, retour `0036`), re-upgrade OK.
3. Lot de non-régression vert (exit 0) : mémoire, planner, extraction Web,
   règles financières, audit financier, intégrité, phase1, phase8,
   task8 vente, mission12 paiement, mission13 recaps, weekly+assistant,
   business intelligence, conversationnel, audit WhatsApp, webhook
   phase6, meta, hybride. (La suite SYSCOHADA Phase 1 vit dans l’autre
   worktree non intégré et n’est pas rejouée ici.)
4. Tests gateway : non relancés (aucun fichier gateway modifié).

## 6. Fichiers

Nouveaux : `models/business_memory.py`,
`alembic/versions/0037_business_memory_facts.py`,
`services/business_memory_service.py`, `tests/test_business_memory.py`,
`docs/BUSINESS_MEMORY_AUDIT.md`, ce rapport.
Modifiés : `models/__init__.py`,
`services/sale_conversation_service.py` (suggestion de prix habituel),
`services/message_processor.py` (capture des énoncés),
`services/conversation_orchestrator.py` + `conversation_planner.py`
(bloc mémoire borné), `services/assistant_insights.py` (bloc mémoire Q&R).
**Migrations appliquées en production : aucune. Données existantes :
inchangées.**

## 7. Limites restantes et recommandations

- Faits dérivés = suggestions uniquement ; la divergence BI après
  remboursement et le contournement du stock par PATCH (P1 de l’audit)
  restent ouverts et sont contournés en lisant les transactions (pas les
  documents `Sale`) pour les habitudes.
- Capture limitée à trois formes explicites ; les alias/surnoms et
  préférences libres ne sont pas encore capturés depuis la conversation
  (enregistrement possible via le service uniquement).
- Pas de route HTTP d’oubli/gestion exposée (service seulement), pas de
  tâche d’expiration planifiée (expiration paresseuse à la récupération),
  pas de cache (requêtes indexées bornées suffisantes au volume actuel).
- Le planner étant désactivé dans la configuration committée, l’injection
  mémoire effective en production passe par la Q&R générale et la
  suggestion de prix ; l’activer n’est pas requis pour la mémoire de base.
- Prochaine étape proposée après validation : commit + PR, déploiement
  wa-test avec la migration `0037` appliquée là seulement, questions
  mémoire réelles WhatsApp/Web, puis production ; endpoints d’oubli et
  captures complémentaires en chantiers séparés.
