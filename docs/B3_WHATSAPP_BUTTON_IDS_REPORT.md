# Lot B3 — Sécurisation des identifiants des boutons WhatsApp

**Branche isolée :** `fix/b3-whatsapp-button-ids`  \
**Base :** `3b04d87` (`backport/whatsapp-menu-interactive`)  \
**Worktree :** `/home/nestor/.local/share/opencode/worktree/327d04/b3-whatsapp-button-ids`  \
**Date :** 2026-11-26T04:11Z

---

## Rapport avant intervention

- Worktree principal : `dev` à `0b26374`, **152 entrées non commitées** (C4, identité, landing, etc.) — laissé intact.
- Worktree backport existant : `/tmp/backport-wa-menu`, branche `backport/whatsapp-menu-interactive` à `3b04d87`, propre — laissé intact.
- Nouveau worktree créé à partir de `3b04d87`, branche dédiée `fix/b3-whatsapp-button-ids`, propre.
- Défaut confirmé lors de la revue finale : les boutons `confirm`/`modify`/`cancel` étaient génériques et non liés au `pending.id`. Reproduction : un ancien bouton `confirm` cliqué sur un nouvel aperçu a produit une **seconde transaction**.
- Périmètre du lot : uniquement les identifiants de boutons de confirmation/annulation et leurs tests. Aucun autre lot mélangé.

## Corrections appliquées

| Fichier | Modification |
|---|---|
| `backend/app/services/message_processor.py` | Remplacement des constantes `CONFIRM_BUTTONS`/`CANCEL_BUTTONS` par `build_confirmation_buttons(pending_id)` / `build_cancellation_buttons(pending_id)` ; nouveaux identifiants `confirm:<pending>:confirm|modify|cancel` et `cancel:<pending>:confirm|cancel` ; regex `_INTERACTIVE_ACTION_RE` ; contrôle d’appartenance au pending courant avant de ramener l’action aux chiffres historiques 1/2/3 ; rejet des anciens identifiants génériques reçus sur le canal interactif ; les mots tapés au clavier restent acceptés. |
| `backend/app/api/routes/whatsapp_webhook.py` | Docstring de `interactive_reply_text` mise à jour avec les identifiants réels. |
| `backend/app/tests/test_phase1_simulation.py` | Test de périmètre des boutons adapté ; 3 nouveaux tests : bouton namespaced lié au pending courant, stale bouton rejeté, ancien identifiant interactif générique rejeté alors que le texte tapé fonctionne toujours. |

Aucun fichier d’identité, migration, frontend ou `transaction_extraction.py` modifié. Aucun commit, push, rebase, reset, migration ou déploiement.

## Rapport après intervention

### Tests réellement exécutés

- `test_phase1_simulation.py` + `test_phase6_whatsapp_cloud.py` : **40 réussis, 0 échec**.
- Suite backend complète : **434 réussis, 3 échecs** — les 3 échecs sont les tests de migration qui appellent `backend/.venv/bin/alembic`, absent du worktree isolé ; aucun lien avec la correction. Aucune dépendance installée.
- `git diff --check` : exit 0.
- `git diff --stat` : 3 fichiers, 149 insertions, 15 suppressions.

### Comportements vérifiés

- `menu:1` … `menu:7` restent protégés par le garde existant.
- Un bouton `confirm:<pending>:confirm` confirme uniquement son pending.
- Un bouton d’un pending précédent, reçu alors qu’un nouvel aperçu est en attente, est refusé avec « plus actif » ; aucune transaction supplémentaire.
- Les actions `modify` et `cancel` namespacées agissent uniquement sur le pending courant.
- Un ancien identifiant générique `confirm` reçu sur le canal **interactive** est refusé ; le même mot tapé en texte reste accepté.
- Aucun token, secret ou numéro complet ajouté dans le code ou les logs.

### Risques restants

- Le risque transactionnel hérité « envoi WhatsApp avant `db.commit()` » reste ouvert ; il n’entre pas dans le périmètre B3 et sera traité au lot 3.
- La concurrence backend suspension/réactivation et le risque `/admin-actions` restent documentés pour le lot 3.
- Aucun commit : les changements sont locaux au worktree `fix/b3-whatsapp-button-ids`.

**Verdict B3 : terminé.** Arrêt avant le lot 2, en attente de validation explicite.
