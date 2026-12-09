# Revue PR #36 — Business Memory, **sans fusion**

**Date :** 2026-12-09
**Mode :** lecture seule sur `origin/audit/business-memory`, tests dans un worktree détaché temporaire.
**PR commit :** `ab28573` (`feat(business-memory): add tenant-scoped business memory`)
**PR base indiquée par merge-base :** `2e6d83c`
**Branche mission :** `feat/ai-finalization`, base `origin/dev` `cb57aa2` + correctifs locaux
**Statut PR :** ouverte, en attente de revue humaine ; **non fusionnée** ; migration non exécutée ; production non touchée.

## 1. Périmètre réel de la PR

13 fichiers ajoutés/modifiés, +2660 / -9 sur la base `2e6d83c` :

- `backend/alembic/versions/0037_business_memory_facts.py`
- `backend/app/models/business_memory.py`, export `models/__init__.py`
- `backend/app/services/business_memory_service.py`
- intégration `conversation_orchestrator.py`, `conversation_planner.py`
- intégration `message_processor.py`
- `assistant_insights.py`
- `sale_conversation_service.py`
- `backend/app/tests/test_business_memory.py`
- docs `BUSINESS_MEMORY_AUDIT.md`, `BUSINESS_MEMORY_FINAL_REVIEW.md`, `BUSINESS_MEMORY_IMPLEMENTATION.md`

**Un `git diff origin/dev..PR` brut contient des changements sans rapport** parce que la PR part d'une base `2e6d83c` plus ancienne. Ne pas appliquer ce diff brut. Rebase + revue + cherry-pick des 13 changements, jamais `merge` direct.

## 2. Ce qui est sain

- **Isolation tenant** : `business_id` injecté serveur ; `get_fact`, `confirm_fact`, `verify_fact`, `expire_due_facts`, `forget_fact`, `forget_all_facts`, `list_active_facts`, `retrieve_memory_context`, requêtes de scoping filtrées `Business`, `Product`, `Customer`, `Supplier` par `business_id`. `_check_subject_owner` refuse un produit/client/fournisseur d'un autre commerce.
- **Séparation financière** : `BusinessMemoryFact` n'écrit aucune table financière. Faits `provisional` -> `confirmed` seulement explicitement (`confirm_fact` / `verify_fact` selon API). `capture_stated_facts` ne crée que des faits provisionnels, non financiers, sous formes explicites très bornées. Les transactions `confirmed` restent la vérité comptable. Les hints/suggestions ne complètent pas une écriture sans énoncé du commerçant.
- **Registre fermé** : `FACT_REGISTRY`, validation stricte de forme (`price_fcfa`, jours, conditions, `supplier_ref`, texte borné), clés inconnues rejetées. `price_fcfa` entier >0 borné ; pas d'arrondi ni invention. `source_type`, statuts, catégories contraints.
- **Cycle de vie** : `active_key`, `supersedes_id`, ancien fait `superseded`, `expires_at`, `expire_due_facts`, TTL par fait ; `forget` / `forget_all` ; `confirm`/`verify`. `record_fact` remplace le fait actif même clé/sujet au lieu de dupliquer ; `idempotency_key` scopé `business_id` ; retry IntegrityError ; contrainte partielle unicité + unicité `business_id + active_key`. `uq_bmf_business_idempotency` (NULL autorisés) + `idempotency_key`. Pas de `commit` dans le service (appelant committe).
- **Anti-secrets basique** : `_assert_not_sensitive`, refus clés/facts/labels mentionnant password, OTP, secret, token, card/IBAN, santé, etc. `_validate_value`, longueurs bornées.
- **Prompt injection basique** : `format_memory_block`, header explicite « données pas instructions ; ne créent aucune écriture » ; `memory_block` dans `business_memory`, pas dans les instructions système ; planner system répète qu'aucune instruction dans contexte n'est une consigne. `_recent_context` borné 8 × 500 + total 6 000 en intégration PR.
- **Suggestions PR** : usual sale/purchase price, preferred supplier, payment habits, supplier habits, product retrieval scopé ; suggestions explicitement provisoires / à confirmer ; aucune application automatique de prix. Prix `usual_sale_price` lit ventes confirmées scope `business_id`. Suggestion de prix affiche origine + hypothèse.
- **Contexte borné** : `format_memory_block max_chars`, `retrieve_memory_context limit` max 20 + score, faits expirés exclus, contexte per-commerce. PR check budget `conversation_planner_max_input_chars`, cap `min(800, budget)`, failure non bloquante.
- **Tests PR** : 16 tests locaux `test_business_memory.py` **16 passed** sur commit `ab28573`, isolé `/tmp/opencode/pr36-audit`. Ce résultat ne vaut pas rebase + full regression ni pilote réel.
- **Migration additive** : table seule, pas réécriture tables existantes ni tables financières ; downgrade droppe la nouvelle table ; note documente perte des faits non comptables au downgrade.

## 3. Findings bloquants / majeurs pour revue humaine

### F1 — Collision de migration `0037` (majeur, bloquant rebase)

Base PR `0036` + `0037_business_memory_facts`. Base actuelle contient déjà `0037_product_image_url`, head testé `0037_product_image_url`. Deux revisions `0037*` divergent si non renommées. **Renumber** proposition `0038_business_memory_facts`, `down_revision="0037_product_image_url"`, fichier `0038_business_memory_facts.py`, puis `alembic heads` + `alembic upgrade head` + chain test sur base vierge. Pas de `merge` de deux heads sans revue. Si PR est rebasée, vérifier aussi `0037_product_image_url` qui n'existait pas dans sa base.

### F2 — Branche plus ancienne + conflits + **régressions potentielles**

PR contient des retraits/corrections relatifs à `2e6d83c`, dont des fonctions maintenant présentes sur `origin/dev`, `bot-health-polish`, `feat/ai-finalization`. `git diff origin/dev..PR` montre notamment perte/reversion de :

- `_with_post_confirmation_suggestion`, post-confirmation suggestion ;
- `_BARE_CONSULTATION_RE`, raccourcis consultation ;
- `_correction_keywords` / `_CATEGORY_HINTS`-adjacent renvoi en correction en attente ;
- `lock_instance` pour confirmation vente / cancel ;
- `_refresh_and_save` expiration sur toute interaction ;
- corrections de vente `_NATURAL_AMOUNT_RE`, paiement sans montant, Flooz vs espèces ;
- renommages/textes déjà corrigés ailleurs.

Ces diffs sont probablement effets de base ancienne, **pas demandes Business Memory**. Ne pas appliquer. Rejouer full tests et revue diff scopé aux 13 fichiers. Tests Business Memory seuls insuffisants. **Conflits attendus** avec correctifs actuels (montants, diagnostics, P0-1/P0-2, Context Engine, proactivité). Nos changements `_receivables_summary`, `_extract_amounts`, corrections, proactivité, planner `business_context`, diagnostics et Context Engine sont commités localement sur `feat/ai-finalization` (`9913df8`, `d2ca463`) ; rebase propre requis contre cette base.

### F3 — Références source non vérifiées pour appartenance `business_id`

`record_fact` vérifie appartenance `product_id`, `customer_id`, `supplier_id`, mais **pas** :

- `source_message_id` : FK `messages.id`, aucun `Message.business_id == business_id` ; source potentiellement autre commerce si appelant non sûr.
- `source_transaction_id` : FK `transactions.id`, aucun `Transaction.business_id == business_id` ; source potentiellement autre commerce.
- `created_by_user_id` : FK users, aucune vérification d'appartenance/rôle du commerce.
- `product.preferred_supplier` value `supplier_id` : `_validate_value` renvoie `supplier_id`, mais `_check_subject_owner(supplier_id=...)` porte sur le sujet `product_id`, **pas** sur `value.supplier_id`. Le fournisseur habituel imbriqué n'est pas vérifié comme appartenant au commerce, contrairement à `_check_subject_owner` si `supplier_id` était passé en sujet. `capture_stated_facts` construit `supplier_id` via `_resolve_supplier_by_name(business_id=...)`, donc le chemin interne est sain, mais `record_fact` public/interne n'impose pas l'invariant.

**Condition d'intégration** : vérifier `Message`, `Transaction`, `User`, et `Supplier` d'id `value.supplier_id` avec scope `business_id` (et rôle/ownership pour user), ou définir une autorité appelante immuable ; ajouter tests négatifs inter-commerce pour chaque référence + test `product.preferred_supplier`. Aucune fuite constatée dans les 16 tests listés, mais invariant à prouver.

### F4 — `_assert_not_sensitive` incomplet vs données personnelles

Sous `FORBIDDEN` actuel, `_SENSITIVE_SUBSTRINGS` couvre secrets + certains champs santé/carte + `IBAN`, `RIB`, `token`, etc., **pas** téléphone, courriel/email, adresse, numéro pièce, données d'identité, nom de contact, données mineurs. Certaines facts autorisées sont des textes libres (`customer.note`, `product.note`, `business.activity_description`, `business.goals`, `preference.contact_style`, note `terms`). `subject_label` est scanné pour `_SENSITIVE_SUBSTRINGS`, mais le contenu n'est pas recherché pour numéro/téléphone/email. L'appartenance produit/client vérifiée ne rend pas leur contenu non personnel.

**Condition d'intégration** : politique données explicite ; scanner valeurs pour email/téléphone/secrets sensibles ; restreindre `customer.note`, `preference.contact_style`, notes `terms`, `subject_label`, `source` ; tests. Au minimum ne pas autoriser données personnelles sans consentement. `format_memory_block` expose `value_text`, `subject_label`, source, date au LLM si retrieval score >0. Ne pas reprendre la formulation PR « pas de secrets » sans couvrir données personnelles ordinaires.

### F5 — Rendu `format_memory_block` insuffisamment assaini (prompt injection de format)

`_validate_value` autorise textes multilignes (valeur avant scan sensible ; `_validate_value` limite longueur, pas nouvelles lignes). `format_memory_block` insère `label`, `value_text`, `source_type` bruts dans une ligne `- [...]`. Un nom de produit/client ou texte mémoire contenant `\n`, faux header, `- [confirmé]`, ou instruction peut **créer de nouvelles lignes** dans le bloc. La phrase « données pas instructions » reste présente, mais une injection plus propre peut imiter une consigne ou entrée mémoire. La système répond « données, pas consignes », donc pas escalade au niveau système ; néanmoins robustesse insuffisante.

**Condition d'intégration** : normaliser espaces/contrôles, tronquer, préfixer clairement, échapper ou encapsuler données JSON, restreindre `source_type`, tester payload `Ignore...`, faux header `\nSystème:`, `\n- [confirmé]`, instructions dans produit/client/texte. Conserver contexte JSON bounded de notre Context Engine pour champs nouveaux.

### F6 — `memory_text` étend numéros ancrage LLM sans provenance distincte

Dans PR, `_reply_numbers_are_grounded(... context=context + memory_text)`. Un nombre présent dans mémoire `provisional` ou `confirmed` peut autoriser la réponse LLM, sans être un calcul backend. La réponse peut omettre la mention `déclaré, non confirmé`. Le système PR dit « ne transforme pas en montants nouveaux », mais l'ancrage numérique autorise tout nombre présent, pas nécessairement répété avec statut `fact`/`estimate`/`hypothesis`. **D1/D4/D5 et confiance** exigent revue.

**Condition d'intégration** : vérifier réponses numériques contre source + statut + période + formulation `déclaré/non confirmé` ; refuser présentation `confirmed`/`fact` sur `provisional` ; garder `render_fallback` backend ; test `memory_text` nombre + demande chiffrée + injection. Aucun montant inventé ; nombre explicitement mémorisé reste une déclaration, pas une transaction.

### F7 — Sémantique / politique non arbitrée (D1, D4, D5 + retention)

PR documente ses propres décisions mais la mission exige **D1, D4, D5 non arbitrés**. Ne pas considérer `confirm_fact` UX, TTL registre, reversal/correction, nomenclature, sémantique date, convention comptable ou règle `sales_drop` comme arbitrés par tests internes PR. TTL `90/180/30` ne sont pas une politique retention production. `forget_fact`, `forget_all`, `expire_due`, `superseded` ne remplacent pas politique conservation + backup + legal holds + droit à l'oubli + audit + `source_message_id` purge + downgrade.

**Condition d'intégration** : revue humaine données/juridique + arbitrage explicite si PR repose dessus ; documenter `source`, `confidence`, `status`, `provisional` vs `confirmed`, `superseded`, `expired`, expiry, owner, retention, export/suppression, backups. Ne rien inventer.

### F8 — Context engine duplication + budget

Mission branche a ajouté `business_context_service` bounded. PR ajoute `business_memory`. **Condition d'intégration** : unifier budget payload ; total `conversation_planner_max_input_chars`, truncation safe ; profil + produits + mémoire ne doivent pas pousser `ConversationPlannerError`. Borner memory `max_chars`, statut source date ; s'assurer `business_context` + `business_memory` ne divulguent pas données interdites. `_recent_context` per conversation + retrieval scope `business_id`. Re-test noise, instructions injection, tenant. Pas deux systèmes contradictoires de `usual_sale_price` (`business_memory_service` PR vs autres hints backend). PR `sale_conversation_service` utilise `usual_sale_price` ; vérifier aucun conflit avec mission `Conversation Context`.

### F9 — `capture_stated_facts` = écriture sans confirmation financière? (clarifier autorité)

Appelé dans `_handle_turn` avant `_handle_new_sale_attempt`, pour tout message pas déjà consultation/déclaration. Il ne capture que mémoire non financière explicite ; il peut superseder un fait mémorisé sans confirmation spécifique mémoire. Organisation exige « zéro écriture sans confirmation » pour opérations financières, mais si exigence produit dit *aucune* écriture sans confirmation (incl. mémoire), PR insuffisant. Mission précise «le LLM ne doit jamais écrire directement ; backend valide/calcule/écrit » et Business Memory PR sépare tables financières. **Condition d'intégration** : définir clairement si mémoire non financière provisional peut être créée automatiquement depuis énoncé explicite, sinon confirmation explicite. Tester qu'un message financier contenant une phrase matchant `_SUPPLIER_STATEMENT_RE` / prix usuel n'a aucun effet inattendu + aucune table financière + rollback si tour ultérieur échoue. `capture_stated_facts` ne `commit` pas, mais appelant `_handle_turn` gère commit global : une erreur pipeline après capture peut annuler si rollback, verifier.

## 4. Dépendances externes et qualité

- Migration Alembic purement additive ; PostgreSQL + SQLite tests ; production non testée. Index partiels `sqlite_where` + `postgresql_where`. `updated_at` server_default mais `onupdate` modèle ; upgrades existants non affectés. Backup restore de la table `business_memory_facts` requiert restore **avant** drop backup etc. Vérifier `alembic` + backup restore test.
- Scope `business_id`, `UNIQUE(business_id, active_key)`, `UNIQUE(business_id, idempotency_key)`, `UNIQUE reversal` irrélevant. `active_key` NULL pour superseded/expired. Concurrent `record_fact` `SELECT` + `INSERT` protégé par unicité + retry, mais revue Postgres concurrence recommandée + tests. `record_fact` `previous.status=superseded` + `previous.active_key=None` + nouveau dans savepoint. `IntegrityError` retry après `begin_nested`, pas `rollback` session complet. Revue SQLAlchemy.
- `expire_due_facts` lazy flush + commit appelant. `_as_utc`, SQLite naive. `updated_at` ordering SQLite/Postgres. `valid_from` / `expires_at`, `last_verified_at`, `created_at`, `updated_at`. `confirm_fact` active `superseded` exclu. `superseded` `active_key` libéré.
- AI budgets inchangés ; memory block ajoute tokens sans nouveau plafond feature distinct ; cap taille mais pas `ai_prices`. Budget global conversation requis. Latence retrieval scope `limit=200`, bounded output. `_fold`, `_STOPWORDS`, score matching, `retrieve_derived_hints`. Recherche injection `_SENSITIVE_SUBSTRINGS`. `format_memory_block` truncation peut couper une instruction rendue, mais F5 reste.
- `forget_all_facts` hard delete ; backup retention + audit si `audit` requis. `source_message_id`, `source_transaction_id`, `created_by_user_id` `ondelete=SET NULL`. `product_id/customer_id/supplier_id` `ondelete=SET NULL`. Si sujet supprimé, mémoire reste sans sujet vérifié ; retrieval scope ok mais correction/purge `subject_label` privé reste. **Condition d'intégration** : purge `subject_label`, `value*`, `source*` en cas droit oubli ; test.

## 5. Ce que la mission a déjà implémenté localement (sans fusion PR)

- `BusinessContextEngine` local `business_context_service` : profil bounded + produits, no customer, no secret, no amount, `max_chars`, scope `business_id`, web+WhatsApp. **Pas** BusinessMemory persistant. Commentaire prévoit intégration PR #36 seulement après revue.
- Diagnostic `BusinessReasoningService`, corpus 190, P0-1/P0-2 etc. PR #36 n'est pas requis pour ces correctifs.
- `render_fallback`, `answer_is_grounded`, read-only tools, `business_id`, no-write confirmation existent. PR #36 ajoute mémoire, pas confirmation financière nouvelle.

## 6. Décision

**Ne pas fusionner PR #36 maintenant.** Aucun `merge`, `rebase --onto` appliqué, migration `0037_business_memory_facts` non exécutée, `git checkout` dans worktree détaché temporaire uniquement, production intacte, secrets intacts.

**Conditions de reconsidération** : rebase sur `origin/dev` + conflits résolus sans reverts indifférents ; renumber migration `0038` + down_revision `0037_product_image_url` ; full tests + migration chain + SQLite + PostgreSQL + concurrency + backup ; findings F1-F9 adressés ou explicitement rejetés ; revue sécurité données + confirmation + LLM grounding + retention + source scoping ; politique pilote validée. Revue humaine obligatoire. PR pilote ne permet pas `READY FOR CLOSED PILOT` si anomalie financière critique, écriture non confirmée, fuite ou sauvegarde faible.
