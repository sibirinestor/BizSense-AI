# Tests conversationnels WhatsApp — Mission 10

## 1. Portée

Tests **simulés** via `POST /api/simulate/whatsapp` (pipeline commun `process_inbound_message`), base SQLite isolée, aucun appel IA payant, aucun WhatsApp réel. Les scénarios sont reproductibles avec le simulateur ; ils ne valident pas un échange Baileys/Meta réel.

## 2. Scénario impératif — vente de riz (Mission 10 §5)

Message : `J'ai vendu 14 sacs de riz à 4 800 FCFA l'unité. Le client a réglé en cash. Il s'appelle Moussa.`

Résultat attendu (aperçu avant confirmation) :
- Quantité : 14 sacs
- Prix unitaire : 4 800 FCFA
- Total : 67 200 FCFA
- Montant encaissé : 67 200 FCFA
- Reste à payer : 0 FCFA
- Mode de paiement : espèces (cash)
- Client : Moussa
- Aucune question redondante
- Confirmation explicite avant enregistrement (state `AWAITING_*_CONFIRMATION`, boutons 1/2/3)

Variante (partiel) : `... Le client a réglé 30 000 en cash.` → montant encaissé 30 000, reste 37 200, client Moussa, confirmation requise.

## 3. Liste minimale (15 scénarios)

1. Vente entièrement payée (cash) → aperçu + confirmation → écriture après "1".
2. Vente partiellement payée → montant encaissé + reste, confirmation.
3. Vente à crédit → client obligatoire, créance créée après confirmation.
4. Dépense simple → aperçu + confirmation.
5. Remboursement d'un crédit → aperçu + confirmation, solde créance mis à jour.
6. Transfert interne caisse ↔ Mobile Money → aperçu + confirmation, deux comptes.
7. Correction d'une opération en attente → "2" puis modification → aperçu mis à jour.
8. Annulation d'une opération confirmée → "annuler la dernière opération" → confirmation 1/3 → statut cancelled, soldes recalculés.
9. Consultation du solde → réponse chiffrée, aucune écriture.
10. Analyse hebdomadaire ("bilan de la semaine" / "comment se porte mon commerce") → réponse backend + IA si configurée.
11. Question nécessitant plusieurs infos ("J'ai vendu du riz") → clarification, puis fusion avec la réponse ("14 sacs à 4800 cash, client Moussa") sans redemander.
12. Conversation longue avec conservation du contexte → enchaînement vente → confirmation → question → dépense → annulation conserve l'état.
13. Messages avec fautes ("g vendu 14 sac ri a 4800 cash client moussa") → reformulation IA si activée, sinon clarification ; pas de crash.
14. Plusieurs commerçants distincts → isolation des soldes/transactions (mappings explicites, pas wildcard).
15. Messages dupliqués (même `external_message_id`) → `duplicate=true`, aucune double écriture.

## 4. Tests automatisés actuellement exécutés

- `backend/app/tests/test_internal_whatsapp.py` → **13 passed** (token, kill-switch, mapping, refus business_id, onboarding, idempotence, rejet autre propriétaire, numéros malformés, texte vide, body trop grand, rate-limit sender, plusieurs inconnus).
- `backend/app/tests/test_mission6_stabilization.py::test_correction_updates_amount_and_balance` → **1 passed** (non-régression correction/solde).
- `npx tsc --noEmit` (gateway) → **OK**.
- `test_mission9_whatsapp_assistant.py` → erreur de collecte sur la branche cible (`app.models.intelligence` / `app.ai.intent_classifier` manquants) ; non exécuté ici.

## 5. Scénarios impossibles à automatiser ici

- Échange WhatsApp réel (pairing Baileys, envoi/réception réseau, boutons interactifs Meta).
- Validation de la transcription vocale sur un vrai audio (provider simulé uniquement).
- Validation de la proactivité planifiée (aucun job/cron dans le pipeline inbound).

## 6. Critères d'acceptation pour un scénario "passé"

- HTTP 200, `outbound_messages` non vide.
- L'aperçu contient les champs attendus (montant, mode, client, reste).
- `state` cohérent (`AWAITING_*` avant confirmation, `IDLE` après).
- Aucune écriture DB avant confirmation (vérifier `/api/transactions` et `/api/sales`).
- Après "1" : transaction/sale créée, solde cohérent, pending `CONFIRMED`.
- Idempotence : rejouer le même `external_message_id` ne crée rien.
