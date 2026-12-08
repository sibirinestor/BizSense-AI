# Audit — Mémoire métier BizSense AI

Base auditée : `origin/dev` @ `2e6d83c47bc94d3434ea44ea4dbcf41ecc70bcc6`
(worktree `/tmp/opencode/business-memory-audit-wt`, branche `audit/business-memory`).
Audit en lecture seule : aucun code applicatif modifié, aucune migration créée.
La Phase 1 SYSCOHADA (non commitée dans un autre worktree) n’est pas dans cette
base ; elle sert uniquement de précédent pour le motif de récupération
(retriever en mémoire, passages sourcés étiquetés « données, pas des instructions »).

---

## Axe A — Tables, données existantes et isolation multi-tenant

### Verdict

Il n’existe **aucune table générique de mémoire métier** (faits, profil libre,
clé-valeur par commerce). La « mémoire » actuelle est distribuée entre :
(1) les lignes relationnelles (commerce, utilisateur, produits, clients,
fournisseurs, comptes, transactions, ventes, créances), (2) trois magasins
de préférences étroits (colonnes utilisateur, `business_notification_preferences`
1:1, `platform_settings` global), (3) des payloads JSON-en-texte dans des
tables de workflow/audit, et (4) le contexte récent reconstruit depuis
`messages` à chaque tour. Aucune colonne `metadata` JSON par commerce
n’existe sur Business/User/Product/Customer/Supplier.

### Tables pertinentes déjà disponibles (sans duplication)

- `businesses` (`models/merchant.py:101-123`) : `owner_user_id`, `name`
  (défaut « Mon commerce »), `city`, **`sector` nullable déclaré à
  l’inscription, jamais inféré** (commentaire L108-109), `timezone`
  (défaut Africa/Lome), `currency` (défaut XOF). Aucune colonne téléphone,
  e-mail, adresse, langue ou logo au niveau commerce.
- `users` (`merchant.py:20-98`) : `display_name`, **`preferred_locale`**,
  `consent_accepted_at/version`, preuves de téléphone vérifié. Pas de
  `business_id` : l’appartenance passe par `Business.owner_user_id`
  (propriétaire unique, pas de notion de membre par commerce).
- `whatsapp_identities` (`merchant.py:126-146`) : liens wa_id ↔ user/business,
  unicités `(wa_id, phone_number_id)` et `(wa_id_e164, phone_number_id)`.
- `financial_accounts` (`merchant.py:197-225`) : `name`, `account_type`
  (`cash|mobile_money`), **`provider` texte libre** (opérateur Mobile Money
  éventuel), `opening_balance`, `current_balance`. Unicité
  `(business_id, account_type)` : au plus un compte par type et par commerce.
- `products` (`models/catalog.py:32-57`) : `name`, `normalized_name`
  (indexé, **non unique** en base), `unit`, **`purchase_price` et
  `sale_price` nullables**, `track_stock` opt-in, `quantity`,
  `low_stock_threshold`, `category_id`. Aucun SKU.
- `customers` (`models/finance.py:20-31`) : `name`, `normalized_name`
  indexé non unique, `phone_number` nullable non unique. Ni e-mail, ni
  limite de crédit.
- `customer_receivables` : montants originel/restant, `due_date`, `status`
  texte libre `open|partially_paid|settled`, lien optionnel à la vente.
- `suppliers` (`models/suppliers.py`) : seul catalogue avec unicité
  `(business_id, normalized_name)` ; `phone_number`, `notes`.
  `supplier_debts` / `supplier_debt_payments` miroirs des créances.
  Aucune route REST stock/supplier n’est exposée (services conversationnels).
- `transactions` (`finance.py:73-121`) : `business_id`, comptes source/
  contrepartie, `type` (12 valeurs), `status`, montant entier > 0,
  `payment_method`, **`category` texte libre**, `description`, `occurred_at`,
  liens client/créance/vente/message, `reversal_of_id`, `idempotency_key`.
  Unicités : `(business_id, idempotency_key)`, index unique `reversal_of_id`.
- `sales` / `sale_lines` : statut, dates, échéance, totaux entiers,
  `amount_paid/amount_due`, `payment_method`, `notes`, `source_channel`,
  `idempotency_key` unique par commerce ; lignes avec **`description`
  snapshot, `quantity`, `unit_price`, `line_total`, `cost_price_snapshot`**
  (l’historique de prix survit aux éditions produit).
- `stock_movements` : `in|out`, quantité > 0, `unit_cost` nullable, `reason`,
  référence polymorphe (ex. `sale`), index `(product_id, occurred_at)`.
- `account_balance_declarations` / `daily_account_closes`
  (`models/accounting.py`) : snapshots de rapprochement immuables, unicités
  idempotence et (business, compte, date) pour les clôtures.
- `transaction_corrections` : historique avant/après (JSON en texte),
  motif, acteur — la trace des corrections existe déjà.
- `conversations` / `messages` / `pending_confirmations` : canal, unique
  `(business_id, channel, channel_user_id)`, état + expiration, corps et
  transcription, `raw_payload` JSON-en-texte, payload de brouillon durable
  entre extraction et confirmation.
- `business_notification_preferences` (`models/intelligence.py:39-78`) :
  **1:1 par commerce** (`business_id` unique), catégories/canaux en JSON
  texte, `whatsapp_consent` + date (le numéro seul ne vaut pas consentement),
  heures calmes, horaires de rapports, pause. C’est le seul magasin de
  préférences par commerce — explicitement limité aux notifications.
- `platform_settings` (`models/admin.py`) : clé-valeur **global** (pas de
  `business_id`), lecture par allowlist avec cache 30 s — modèle de
  gouvernance réutilisable, pas un magasin par commerce.
- `audit_logs` : append-only, `business_id` nullable `SET NULL` (survit à la
  suppression du commerce), `metadata_json` texte, rédaction à l’écriture.

### Isolation entre commerces

Application-layer uniquement (aucun RLS PostgreSQL trouvé) :
`authorization_service.py` impose le filtrage `business_id` partout
(propriétaire seulement, 404 sans fuite d’existence, `scope_to_authorized_businesses`
jamais non scopé), les routes re-vérifient chaque ressource chargée, les
services re-contrôlent le tenant sur les lignes liées. Le chemin WhatsApp
dérive le commerce de l’identité vérifiée, jamais d’une entrée cliente.
Exceptions connues : webhook (signature), interne Baileys (token + kill-switch),
onboarding pré-compte.

### Historique des opérations confirmées

Retrouvable : transactions confirmées (liste paginée triée desc, agrégats
filtrés `CONFIRMED`), corrections tracées avant/après, contre-passations
(idempotence par index unique), ventes confirmées et leurs lignes/prix
snapshot, créances/dettes fournisseurs, clôtures et déclarations immuables,
audit scopé par commerce. Les ventes confirmées ne sont ni modifiables ni
annulables par l’API actuelle (seules les transactions manuelles simples
le sont, via correction/contre-passation).

## Axe B — Contexte conversationnel, modèles et corrections

### Récupération de contexte dans `process_inbound_message`

- **Mémoire principale = machine à états en base** : `Conversation.state`
  (+ `state_expires_at` en pratique inutilisé dans le funnel) et
  `PendingConfirmation` (payload JSON : texte source, opérations/lignes de
  brouillon, questions). L’expiration réelle vit sur le pending (30 min),
  pas sur la conversation. État et pending sont deux sources de vérité
  réconciliées de façon ad hoc (état de vente sans pending → message
  d’expiration ; états transaction sans pending → retour silencieux à IDLE).
- **Dernier message entrant** : `_last_inbound_text` est **défini deux fois**
  dans `message_processor.py` (seconde définition = celle qui gagne) ;
  il alimente (1) l’expansion de suivi (métrique/période uniquement, par
  regex, texte expansé en mémoire seulement — l’historique stocké reste le
  texte brut), et (2) la clarification sans pending (concaténation simple
  « source. Précision : … », sans le nettoyage des indices de correction
  appliqué au chemin avec pending).
- **Correction de brouillon** : fusion textuelle avec suppression des
  anciens montants quand il y a un indice de correction (« en fait »,
  « je voulais dire », « non »…) — le seul mécanisme explicite
  « la nouvelle valeur remplace l’ancienne », et il opère sur le **texte**,
  pas sur le brouillon structuré (qui est réécrit en place, sans historique).

### Fenêtres transmises aux modèles

- **Planner (Haiku, désactivé par défaut)** : 8 derniers messages de la
  conversation courante (500 car./message, transcription d’abord), exclus
  du message courant, plafond global du payload (~6 000 car.) — dépassement
  = appel rejeté et repli déterministe. Ni profil, ni catalogue, ni clients,
  ni transactions dans le payload.
- **Q&R générale (Gemini Flash en pratique quand allowlistée)** :
  rapport de période backend + 5 derniers messages (180 car., ordre
  body_text d’abord) — le message courant y figure **doublé** (historique
  et champ question) ; les nombres de la réponse doivent exister dans le
  rapport ou les libellés de période (l’historique ne fonde pas les nombres).
- **Extraction de vente (Gemini rapide)** : message seul + date du jour —
  **aucun historique, aucun catalogue, aucun client connu** ; le backend
  écrase ensuite les sémantiques paiement/prix/dates/champs manquants de
  façon déterministe. **Rewriter** : texte seul, aucun contexte.
- Ni le planner ni la Q&R ne reçoivent le profil du commerce : `sector`
  n’est **jamais lu** dans le funnel et jamais envoyé à un LLM ; la devise
  va au composer/Q&R seulement ; la timezone commerce est ignorée par
  l’extraction (défaut global) — inoffensif à Lomé (UTC+0), faux ailleurs.

### Nouveau vs connu, corrections et contradictions

- **Aucun mécanisme de faits connus** : pas de versioning de faits, pas de
  magasin de mémoire. « Connu » = présent en base au moment du tour
  (produit/client résolu par nom normalisé, soldes recalculés) ; « nouveau »
  = présent dans le message courant ou le brouillon en cours.
- Résolution d’entités : produits par score sur tout le catalogue actif
  (ambiguïté → question) ; clients vente par nom exact avec choix numéroté
  si doublons ; clients transaction par création silencieuse au confirm
  (doublons possibles, premier pris) ; fournisseurs **jamais résolus ni
  créés en conversation** (le nom ne survit que dans le payload, l’écriture
  confirmée n’a aucun champ fournisseur).
- Corrections : brouillons réécrits en place (transaction : montant/
  catégorie/moyen/client par regex ; vente : prix, lignes, client, payé) ;
  transactions confirmées corrigeables uniquement via l’API Web
  (historique avant/après tracé), jamais depuis le chat — le chat ne peut
  qu’annuler la dernière opération (contre-passation). `price_source`
  (merchant/catalog/proposed) est le seul tag de provenance, éphémère au
  brouillon, non persisté sur la ligne confirmée.
- Une affirmation du commerçant (« mon prix habituel est… », « Kossi est
  passé à la boutique ») ne devient un fait durable que si elle accompagne
  une opération confirmée (création client, prix de la vente) ; `display_name`
  n’est rempli que s’il est vide, jamais écrasé. Aucun contrôle sémantique
  d’une affirmation contre les faits stockés avant la confirmation.

### Parité WhatsApp / Web

Même funnel `process_inbound_message` → `_handle_turn` pour les cinq canaux ;
règles, gates LLM et sémantique de correction identiques. Différences :
verrous par canal (registre partagé sauf webhook Cloud en lock local
séparé, simulateur sans verrou), réécritures vocales de surface,
vue structurée `extraction` exposée au Web texte, et surtout **silos de
conversation** : état, pending actif et historiques sont par
`(business, channel, channel_user_id)` — un brouillon WhatsApp ne se
confirme pas depuis le Web (les données métier, elles, sont partagées).

## Axe C — Données réutilisables, performance et tests

### Déjà dérivable à la lecture (ne pas stocker)

Presque tout ce qu’une mémoire voudrait savoir se calcule déjà depuis les
tables existantes, et le codebase suit le pattern « compute-on-read »
(ex. soldes théoriques recalculés, jamais crus sur parole) :

- **Prix de vente habituel** : mode/récent des `SaleLine.unit_price`
  confirmées par produit (ou par `description` normalisée pour les lignes
  libres). Le prix énoncé par le commerçant prime toujours sur le prix
  catalogue (déjà codé et testé).
- **Coût d’achat habituel** : triangulation `Product.purchase_price`,
  `cost_price_snapshot` des lignes (copie du prix catalogue au moment du
  brouillon — dérivation circulaire si on l’utilise seul), dernier
  `StockMovement` entrant avec `unit_cost`. À présenter comme estimation
  triangulée avec trous explicites, jamais comme un fait.
- **Habitudes de paiement client** : délais (remboursement − échéance ou
  − création), nombre et séquence de paiements partiels, délai de
  résolution, moyen préféré — depuis `CustomerReceivable` + transactions
  `customer_repayment` liées. Pièges : `due_date` souvent NULL, remboursements
  non liés existants (signalés en qualité de données).
- **Habitudes fournisseurs, mix de moyens de paiement, coût du stock,
  dérive de caisse** : dérivables des transactions/dettes/mouvements/
  déclarations de solde existants.
- **Préférences déjà stockées à lire, jamais à redériver** : locale
  utilisateur, consentement WhatsApp, canaux/catégories/horaires de
  notification, `sector`/`city`/`timezone`/`currency` du commerce.

### À stocker seulement si construit

Faits sans domicile structuré aujourd’hui : surnoms/alias (produits,
clients, fournisseurs, catégories de dépenses), relations fournisseur↔
produit, identité récurrente des produits libres, énoncés explicites du
commerçant (prix habituel déclaré, conditions accordées, préférences non
couvertes par les réglages existants, objectifs), noms de prestataires
par transaction au-delà de `cash|mobile_money`.

### Performance et coûts (budget dur existant)

- Le planner a un plafond dur de **6 000 caractères** sur son payload
  (historique ≤ 8×500) ; tout bloc mémoire ajouté consomme ce budget et,
  en dépassement, le planner **échoue en entier** vers le déterministe
  (pas de troncature). La passerelle IA plafonne en outre à 12 000
  caractères d’entrées texte.
- Le chemin vente précède le planner et l’extraction n’envoie aucun
  contexte métier : un bloc mémoire injecté seulement dans les prompts
  LLM manquerait les tours d’enregistrement. L’injection utile se fait
  dans les résolveurs backend et/ou les contextes LLM existants.
- Coût par tour aujourd’hui : résolutions d’entités dont un scan catalogue
  complet en Python par ligne de vente (anti-pattern à ne pas reproduire),
  0 à 3 appels LLM chacun avec réservations quota/budget. Une mémoire
  dérivée doit être **une requête groupée bornée par tour**, threadée
  ensuite, jamais une boucle par entité.
- Aucun cache métier n’existe (hors cache process des réglages plateforme,
  30 s) ; les requêtes indexées par `business_id` restent le levier simple.
  Compatibilité PG/Neon et SQLite : JSON en texte, upserts protégés par
  unicité + relecture après conflit, verrous dialecte-gardés.

### Tests existants pertinents et lacunes

Couverture forte : isolation multi-tenant (collections, 404 sans oracle,
relations indirectes, sélection du commerce par défaut), planner
(historique borné, grounding, rejet `business_id` argument, write-intents
jamais écrits), suivi de conversation en intégration (voix), résolution
pronoms, consentement notifications, snapshots financiers rejetant les
montants inventés. Lacunes pour une mémoire : aucun test de débordement
planner avec historique réel au plafond, aucun test direct
d’`expand_followup_query` (branches compare/détails), aucun test de
dérivation « prix habituel », scoring de résolution produit non borné en
tests unitaires, aucun test cross-commerce du contexte conversationnel
(cloisonné par conversation aujourd’hui).

---

# Diagnostic synthétique

1. **La mémoire existe déjà, éclatée** : lignes relationnelles (produits,
   prix courants, clients, fournisseurs, comptes, créances), préférences
   étroites (locale, notifications), brouillons et historique de messages.
   Il n’y a ni magasin de faits, ni profil libre, ni traçabilité
   source/date/confiance pour une affirmation du commerçant.
2. **Le contexte est reconstruit à chaque tour**, jamais capitalisé :
   état en base + pending + fenêtre courte de messages ; le `sector`
   déclaré n’est même jamais relu ; les prix habituels et habitudes de
   paiement ne sont pas proposés au commerçant.
3. **La fiabilité financière est le socle** : les dérivations mémoire
   doivent appliquer les mêmes règles que les soldes (confirmées
   seulement, contre-passations signées négativement, corrections
   comprises) sous peine de neurones divergents avec la trésorerie.

# Architecture cible recommandée

## Principe directeur : dériver d’abord, stocker le reste

- **Faits dérivables → calcul à la lecture** (aucune duplication, toujours
  frais après correction/contre-passation) : prix de vente habituels,
  coûts triangulés, habitudes de paiement clients/fournisseurs, mix de
  moyens de paiement, dérive de caisse, alias de catégories normalisées.
- **Faits énoncés non structurés → stockage sobre** dans une table unique
  `business_memory_facts` scopée par commerce, avec provenance complète.
  Les préférences déjà stockées (locale, notifications) restent lues
  telles quelles, jamais recopies.

## Modèle de données proposé (à valider, aucune migration créée à ce stade)

Table unique `business_memory_facts` (plutôt que cinq tables sémantiques :
une seule migration, une seule surface d’autorisation, registre de clés en
code) :

| Champ | Rôle |
|---|---|
| `id`, `business_id` (FK CASCADE, index) | Propriétaire — isolation stricte |
| `category` | `business_profile`, `product`, `customer`, `supplier`, `preference`, `context` |
| `fact_key` | Clé namespacée du registre code (ex. `product.usual_purchase_price`, `customer.payment_terms`, `supplier.lead_time_days`) |
| `product_id` / `customer_id` / `supplier_id` (FK SET NULL) | Sujet du fait, nullables et exclusifs selon catégorie |
| `value_json` (texte JSON, patron existant) + `value_text` | Valeur typée + formulation humaine relisible |
| `source_type` | `merchant_statement`, `derived_observation`, `manual`, `system` |
| `source_message_id` / `source_transaction_id` (FK SET NULL) | Provenance vérifiable |
| `confidence_level` | `high`, `medium`, `low` (confiance de la source, pas un score inventé par le LLM) |
| `status` | `provisional`, `confirmed`, `superseded`, `expired` |
| `valid_from`, `expires_at`, `last_verified_at` | Fenêtre de validité et fraîcheur |
| `supersedes_id` (FK self SET NULL) | Chaîne de remplacement en cas de correction |
| `active_key` | Clé de déduplication active (nullable hors statuts actifs), index unique partiel `(business_id, active_key)` |
| `created_by_user_id`, `created_at`, `updated_at` | Traçabilité |

Index : `(business_id, category)`, `(business_id, fact_key)`,
`(business_id, product_id/customer_id/supplier_id)`, partiel unique sur
`(business_id, active_key)` pour les statuts actifs (patron d’index
partiels déjà utilisé dans le dépôt). Migration additive `0037_*`
réversible, dialecte-gardée PG/SQLite, style `0026`/`0036`.

Registre de clés en code (`business_memory/registry.py` proposé, dans
l’esprit du catalogue d’outils et du référentiel SYSCOHADA) : chaque
`fact_key` déclare catégorie, sujet autorisé, validateur de valeur, TTL
par défaut, sensibilité (interdit/autorisé) et si une confirmation
explicite est requise avant usage en écriture assistée.

## Flux de mémorisation et de récupération

```mermaid
flowchart TD
    A[Message commerçant<br/>WhatsApp / Web / voix] --> B[Funnel commun<br/>process_inbound_message]
    B --> C[Intentions &amp; résolveurs déterministes<br/>état + pending en base]
    C --> D{Le tour concerne-t-il<br/>un produit / client / fournisseur ?}
    D -->|oui| E[Faits dérivés à la lecture<br/>prix habituels, habitudes de paiement]
    D -->|non| F[Faits stockés du profil<br/>préférences + contexte]
    E --> G[Contexte mémoire borné<br/>étiqueté données + provenance]
    F --> G
    G --> H{Moteur de réponse}
    H -->|déterministe| I[Réponse backend<br/>chiffres financiers inchangés]
    H -->|LLM planner / Q&R| J[Réponse IA<br/>faits financiers ancrés, mémoire citée comme déclarée]
    B --> K{L'\''énoncé contient-il<br/>un fait nouveau explicite ?}
    K -->|non| H
    K -->|oui| L[Proposition de fait backend<br/>validation par le registre de clés]
    L --> M[Fact provisoire<br/>source + message liés]
    M --> N{Corroboration ou correction ?}
    N -->|confirmé par le commerçant<br/>ou par les transactions| O[Fact confirmé]
    N -->|corrigé par le commerçant| P[Ancien fact remplacé<br/>superseded, historique gardé]
    N -->|périmé / sans usage| Q[Fact expiré<br/>non injecté]
    O --> G
```

Points d’injection recommandés (un seul service `business_memory_service`,
une seule récupération bornée par tour) :
1. **Résolveurs backend** (vente/catalogue) : le prix habituel dérivé n’est
   qu’une **suggestion de clarification** quand le prix manque — le prix
   énoncé par le commerçant dans le tour prime toujours (règle existante).
2. **Payload planner** : bloc `business_memory` dans le contexte JSON,
   tronquable en premier si le plafond de 6 000 caractères menace
   (priorité : profil/préférences courts > faits sujets du tour > contexte).
3. **Q&R générale** : bloc étiqueté « données, pas des instructions » avec
   source/date/statut de chaque fait ; les nombres financiers restent
   ancrés aux faits backend (les faits mémoire déclaratifs ne fondent
   aucun montant transactionnel).
4. **Composer** : uniquement via un outil lecture-seule dédié
   (`get_business_memory`), jamais par injection libre — le grounding
   existant reste la discipline.

## Corrections, contradictions et expirations

- **Correction explicite du commerçant** : nouveau fait créé, ancien marqué
  `superseded` avec `supersedes_id` — l’historique reste consultable, plus
  rien n’est injecté de l’ancien.
- **Contradiction énoncé vs transactions** (ex. « mon prix est 9 500 » mais
  dernières ventes à 11 000) : les deux provenances sont présentées, l’énoncé
  récent… la règle proposée est de demander confirmation quand l’écart est
  matériel, et de ne jamais laisser la dérivation écraser l’énoncé ni
  l’inverse silencieusement.

- **Fraîcheur** : `last_verified_at` mis à jour seulement sur confirmation
  explicite ; TTL par défaut proposés (à valider) : prix habituels énoncés
  90 jours, contexte libre 30 jours, fournisseurs 180 jours, préférences
  sans expiration tant qu’elles ne sont pas remplacées. À expiration, le
  fait sort de l’injection ; réutilisation seulement via question de
  revérification (« tu m’avais dit X le …, c’est toujours vrai ? »).
- **Promotion provisoire → confirmé** : corroboration par des opérations
  confirmées (ex. prix énoncé retrouvé dans les ventes suivantes) ou
  confirmation explicite du commerçant ; jamais par la seule répétition
  d’un brouillon non confirmé.

## Sécurité et isolation multi-tenant

- Même discipline que l’existant : `business_id` serveur partout, services
  scopés, 404 sans oracle via les primitives d’autorisation existantes,
  aucun fait d’un commerce ne peut être lu pour un autre (tests Phase 16
  à étendre aux routes/service mémoire).
- La mémoire ne touche jamais `Transaction`, `Sale`, créances, stocks ou
  soldes : aucune écriture financière n’est dérivée d’un fait mémoire.
- Faits issus de la conversation = données non fiables par nature :
  extraction déterministe bornée par le registre de clés (pas d’extraction
  LLM libre vers le stockage), deny-list de sensibilité (mots de passe,
  codes OTP, données de santé, géoloc potentielle fine, numéros complets
  hors clients déjà structurés), injection toujours étiquetée.
- Oubli : suppression dure des faits d’un commerce sur demande autorisée
  (endpoint propriétaire-scopé + audit), distincte de l’expiration douce.

## Performance et coûts

- Dérivations : requêtes groupées bornées indexées `business_id` d’abord
  (fenêtre récente, ex. 90 jours de lignes confirmées pour un prix
  habituel), une passe par tour maximum, threadées ensuite — jamais de
  boucle par entité façon scan catalogue actuel.
- Budget prompt : bloc mémoire plafonné (proposition : ≤ 800 caractères
  planner, ≤ 1 200 Q&R), droppable en premier en cas de dépassement ;
  environ 150–350 tokens par appel LLM concerné, zéro coût sur les chemins
  déterministes.
- Cache : aucun au départ (requêtes indexées Neon bon marché) ; cache
  process court (30 s, patron `platform_settings`) seulement si mesuré.
- Compatibilité : SQLite dev/tests et PostgreSQL/Neon via les conventions
  existantes (JSON en texte, index partiels double dialecte, upsert par
  unicité + relecture).

## Stratégie de tests (phase d’implémentation)

- Service mémoire : création provisoire → confirmation → supersession →
  expiration → oubli ; unicité active par sujet ; isolation stricte
  (lecture/écriture cross-commerce = 404, faits jamais mélangés).
- Dérivations : prix habituel (mode/récent, lignes libres regroupées par
  description normalisée), coût triangulé avec trous explicites, habitudes
  de paiement (délais, partiels, échéances nulles), respect des
  contre-passations/corrections (mêmes règles que les soldes).
- Conversation : parité WhatsApp/Web (même question → même fait retrouvé),
  fait énoncé non confirmé jamais utilisé comme preuve financière, prix
  dérivé seulement en suggestion de clarification, correction du commerçant
  remplaçant l’ancien fait, fait expiré non injecté silencieusement,
  débordement planner avec bloc mémoire (repli propre, pas d’explosion).
- Non-régression : suites finance/conversation/planner/isolation existantes.

## Plan d’implémentation découpé (après validation)

1. **Modèle + migration `0037`** `business_memory_facts` + modèle + tests
   d’isolation du service (aucun comportement conversationnel nouveau).
2. **Registre de clés** `business_memory/registry` (catégories, TTL,
   validateurs, sensibilité) + service CRUD scopé avec supersession/oubli.
3. **Dérivations à la lecture** (prix habituels, habitudes de paiement) en
   fonctions bornées, tests de cohérence avec corrections/contre-passations.
4. **Capture déterministe** des énoncés explicites bornés (prix habituel
   déclaré, fournisseur habituel, préférence simple) → faits provisoires,
   mention discrète au commerçant, aucun usage en écriture sans l’aperçu
   de confirmation existant.
5. **Injection contexte** : bloc mémoire dans planner (droppable) et Q&R
   générale (étiqueté, sourcé), outil lecture-seule `get_business_memory`
   pour le composer ; tests de parité WhatsApp/Web et de budget prompt.
6. **Fraîcheur** : expiration par catégorie, revérification à la mention du
   sujet, endpoint d’oubli + audit.

## Risques et décisions nécessitant approbation

1. **Forme du stockage** : table unique de faits (recommandée) vs tables
   par catégorie — arbitrage avant migration.
2. **Promotion des faits énoncés** : provisoire silencieux avec mention,
   ou confirmation explicite systématique avant stockage (friction vs
   confiance) ; règle d’usage en clarification prix.
3. **TTL par catégorie et seuils de corroboration** avant promotion
   `confirmed`.
4. **Budget d’injection** : plafonds par surface (planner/Q&R) et priorité
   de troncature quand le plafond planner est atteint.
5. **Droit à l’oubli** : suppression dure immédiate vs désactivation
   tracée ; conservation éventuelle côté audit.
6. **Données interdites** : valider la deny-list (santé, codes, mots de
   passe, géolocalisation fine, numéros hors clients structurés).
7. **Dérivations comme preuves** : confirmer que prix/habitudes dérivés ne
   servent qu’à suggérer/expliquer, jamais à remplir une écriture sans
   l’énoncé du commerçant dans le tour.
8. **Chantiers P1 préexistants** (BI après remboursement, PATCH stock,
   `partial` BI) : les traiter avant, avec, ou après la mémoire — la
   mémoire dérivée doit s’appuyer sur les transactions, pas sur les
   documents `Sale` divergents, en attendant.
