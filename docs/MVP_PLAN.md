# Plan d'exécution — BizSense AI MVP

**Dernière mise à jour :** 2026-11-25 (Phase 1 — Audit : `docs/MVP_AUDIT_REPORT_2026-11-25.md`).

## Notation

- **P0** : bloquant pour le MVP, risque critique, ou item de conformité.
- **P1** : nécessaire pour le parcours principal.
- **P2** : amélioration importante, acceptable au MVP.
- **P3** : évolution post-Demo Day.

---

## Phase 2 — Priorisation (validée en session du 2026-11-25)

### P0 — Critique (à bloquer le MVP)

| ID | Description | Livrable attendu |
|---|---|---|
| P0-01 | Valider le secret par défaut : changer `auth_secret_key` et `whatsapp_verify_token` dans `config.py` ; documenter la génération d'un secret propre. | Code corrigé + note dans `backend/.env.example`. |
| P0-02 | Dépendances de la qualité métier du parcours principal : endpoint `POST /api/transactions` (création de vente/dépense depuis l'API — complète le modèle). | Route + tests. |

### P1 — Parcours principal (P1 must-have pour un MVP acceptable)

| ID | Description | Livrable attendu |
|---|---|---|
| P1-01 | Formulaire UI « Créer une opération » en mode Live (Pages : Transactions / Overview), appelant `POST /api/sales`, `POST /api/transactions` et affichant l'erreur backend. | Modale + wiring store. |
| P1-02 | Créances clients exposées : UI Crédits live affiche les créances (page existante), endpoint `/api/customers` déjà présent. Validation frontend. | Page OK. |
| P1-03 | Complétude des documents : `docs/ENDPOINTS.md` (généré par FastAPI `/openapi.json`), `docs/DATAMODEL.md`. | Docs. |
| P1-04 | Tests E2E : scénario du 7/10 (inscription → produit → vente → dépense → trésorerie → remboursement → dashboard → IA → rapprochement). | Scénario + correction éventuelle. |
| P1-05 | Adaptation des messages utils encore désuets en français (ArchivedState, type labels). | Nettoyage des textes. |

### P2 — Qualité

| ID | Description | Livrable attendu |
|---|---|---|
| P2-01 | Tokens JWT en `localStorage` (risque XSS) → documented mitigation ; migrationcookie httpOnly optionnelle (P3). | Note dans `SECURITY_AND_ACCESS.md`. |
| P2-02 | Énumération inscription (409 existant) — ajouter : résultat authentique du login / authentification unique par email. | Document. |
| P2-03 | Extension typographique (format.js) nettoyée. | Code. |

### P3 — Post MVP

| ID | Description | Livrable attendu |
|---|---|---|
| P3-01 | Cookies httpOnly Secure / SameSite, CSP. | Code. |
| P3-02 | Rate limit multi-worker (Redis). | Code. |
| P3-03 | Pipelines de monitoring, logs structurés. | Config. |

---

## Phase 3 — Corrections techniques & sécurité (cible : avant fin de la semaine)

1. P0-01 : changer la valeur par défaut de `auth_secret_key` et `whatsapp_verify_token`.
2. Ajouter un validateur : si `APP_ENV=development` et le secret est vide → générer `secrets.token_urlsafe(32)` et l'écrire dans le `.env` (best effort).
3. Mettre à jour `validate_runtime_security()` : sécurité renforcée (documented behaviour).
4. Documentation `docs/SECURITY_AND_ACCESS.md` (déjà présent, à compléter).

---

## Phase 4 — Finalisation business P1 (créances, rapprochement, corrections)

- Vérifier `credits` endpoints frontend → backend.
- Sécuriser les correctifs de `Transactions.jsx` en mode Live.
- Implémenter `docs/MVP_USER_FLOW.md` (déjà partiel).

---

## Phase 5 — IA & WhatsApp fiabilisation

- Documenter tâches/provider/réponses dans `docs/MVP_AI_RODIUMAI.md` (à créer).
- Tests anti-hallucination des analyses.
- Recette Meta (webhook, verify token, phone_number_id, similaire à `docs/INTEGRATIONS_STATUS.md`).

---

## Phase 6 — Design UX

- Améliorer palette et typographie (voir `src/styles/tokens.css`).
- Nettoier les composants UI (`src/components/`).

---

## Phase 7 — Tests backend (décran)

- Suite complète (`backend/app/tests/`) OK avant chaque validation.
- Tests concurrence 2× (SQLite WAL).

---

## Phase 8 — Déploiement (Render)

- Valider `render.yaml` (URL backend publique, secrets sync:false).
- `scripts/verify_production.py` après déploiement.
- HTTPS OK (Render fournit).

---

## Phase 9 — Documentation finale

- README racine.
- `docs/ENDPOINTS.md` — généré via `GET /openapi.json`.
- `docs/DATAMODEL.md`.
- `docs/INTEGRATIONS_STATUS.md` (à mettre à jour 2026-11-25).

---

## Phase 10 — Validation canevas

- Canevas Phase 3 RodiumAI — remplir `docs/MVP_FEATURES_MATRIX.md`, `docs/MVP_TECH_STACK.md`, `docs/MVP_USER_FLOW.md`, `docs/MVP_AI_RODIUMAI.md`, `docs/MVP_ARCHITECTURE.md`, `docs/MVP_HOSTING_SECURITY.md`, `docs/MVP_BUSINESS_MODEL.md`, `docs/MVP_COMPETITION.md`, `docs/MVP_TESTS_PROTOCOL.md`, `docs/MVP_MENTOR_AND_EXPERTS.md`.

---

## Suivi

Suivi détaillé : `docs/MVP_STABILIZATION_REPORT.md` (à compléter) — ouvert 2025-11-24, à récapituler à la fin.
