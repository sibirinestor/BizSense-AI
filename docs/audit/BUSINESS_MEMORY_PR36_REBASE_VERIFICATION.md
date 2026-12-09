# PR #36 — vérification technique de rebase sur worktree temporaire

**Date :** 2026-12-09
**Source :** `origin/audit/business-memory` `ab28573`
**Cible temporaire :** `audit/pr36-prepilot-rebase`, worktree `/tmp/opencode/pr36-rebase`
**Cible testée :** `feat/ai-finalization` `a90ac68` + hardening linguistique local non encore commité dans le worktree principal.
**PR #36 originale : non modifiée, non fusionnée. Branche mission : non modifiée. Production : intacte.**

## Conflits observés à la rebase brute

Seuls deux conflits de contenu :

1. `backend/app/services/conversation_orchestrator.py`
2. `backend/app/services/conversation_planner.py`

`assistant_insights`, `message_processor`, `sale_conversation_service`, `models`, tests et autres migrations ont rebasé automatiquement dans cette revue ; cela **ne remplace pas** une revue diff scopé ni full regression sur base rebasée complète.

## Conflit F1 résolu dans le temporaire

Migration originale `0037_business_memory_facts.py` renumérotée `0038_business_memory_facts.py` :

- `revision = "0038_business_memory_facts"`
- `down_revision = "0037_product_image_url"`
- `Revises` docstring mis à jour
- tête actuelle `0037_product_image_url`

Conflit F1 du `docs/audit/BUSINESS_MEMORY_PR36_AUDIT.md` résolu en temporaire, **pas** dans PR #36.

## Conflits planner / orchestrateur résolus dans le temporaire

- conserver `business_context` mission **et** `memory_block` PR36 ;
- `_user_payload`, `plan`, orchestrateur acceptent les deux ;
- contexte et mémoire restent des **données non fiables**, jamais instructions ;
- budget commun `conversation_planner_max_input_chars` partagé avec historique + source + contexte + mémoire ;
- `business_context` bounded + `memory_block` bounded ; `json` importé pour mesure ;
- pas contournement `ConversationPlannerError`, pas contournement isolation.

## Conflit F8 partiellement traité

Budget commun conçu en temporaire ; pas encore preuve token-level avec mémoire + contexte + historique + catalogue système. Le test PR36 + Context Engine sans injection PR36 ne suffit pas. Tests rebase avec PR36 + Context Engine + migration + diagnostic : **59 passed**. Les 16 tests originaux PR36 restent verts sur commit original.

## Findings non résolus — blocage intégration

F2 old base + unrelated reverts, F3 source refs `business_id`, F4 sensitive data, F5 format injection, F6 numeric grounding / confirmation provisional, F7 retention + D1/D4/D5, F9 memory write confirmation semantic. F3 en particulier nécessite vérifier `source_message_id`, `source_transaction_id`, `created_by_user_id`, `product.preferred_supplier.value.supplier_id`, `product_id`, `customer_id`, `supplier_id`, `source_type`. F5 nécessite sanitization/encapsulation. F6 nécessite source + statut + période + calcul backend.

**Décision :** ne pas fusionner. Revue humaine + full regression + backup + policy + security + data retention + explicit authorization restent obligatoires. Pilote non bloqué sur ce temporaire.
