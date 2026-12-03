# BizSense AI - Demo Day Runbook

**Date :** 1er decembre 2026  
**Statut :** preparation basee sur une validation opérationnelle locale. Aucune production. Aucun service externe. Aucun secret. 
**Reference :** `docs/DEMO_SCENARIO.md`, `docs/PILOT_OPERATIONS_GUIDE.md`, `docs/PILOT_TEST_PLAN.md`, `docs/CAHIER_DES_CHARGES_BIZSENSE_AI.md`, `e2e/pilot-e2e.mjs`.

---

## 1. Prerequis

- Branche `dev`, pas `main`, pas commit/push. 
- `backend/.venv`, `backend/requirements.txt`, `backend/.env.example` non secret. 
- `node`, `npm`, `node_modules`, `npm ci`. 
- `VITE_API_BASE_URL=http://127.0.0.1:8000`, `VITE_API_URL`, `VITE_ADMIN_BASE_PATH=/espace-pilotage`. 
- `backend/.env` ne pas ecraser. No real `.env`. 
- Local `APP_ENV=development`, `DEBUG`, `WHATSAPP_PROVIDER=simulated`, `FINANCIAL_ANALYSIS_PROVIDER=none` pour mode simule. `TRANSCRIPTION_PROVIDER=none`, `SALE_EXTRACTION_PROVIDER=simulated`, `MESSAGE_UNDERSTANDING_PROVIDER=none`, `EMAIL_PROVIDER=console`, `PHONE_VERIFICATION_EXPOSE_CODE=true` seulement local. 
- Base temporaire `/tmp` ou `/dev/shm`, pas `backend/data/bizsense.db` reelle. `DATABASE_URL=sqlite:////tmp/...`. 
- `alembic upgrade head`, `alembic_version` `0028_ai_usage_costs`. No remote migration. 
- `docs/DEMO_SCENARIO.md`, `e2e` + Playwright Chromium local. 

**No secrets in runbook.** No production. No Meta/WhatsApp real. No paid AI. No real user data. 

## 2. Commandes

```bash
cd /home/nestor/Documents/Bizsense\ ai

# Backend
cd backend
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

```bash
# Frontend
cd /home/nestor/Documents/Bizsense\ ai
npm ci
npm run dev
```

```bash
# Demo base local separee
cd backend
DATABASE_URL=sqlite:////tmp/bizsense-demo.db APP_ENV=development alembic upgrade head
DATABASE_URL=sqlite:////tmp/bizsense-demo.db APP_ENV=development python scripts/seed_demo_business.py --reset --database-url sqlite:////tmp/bizsense-demo.db
```

```bash
# Tests
cd backend
BIZ_TEST_DB_PATH=/tmp/bizsense-tests.db .venv/bin/pytest -o addopts='' -q
cd ..
npm test
npm run build
```

```bash
# E2E local isole
cd backend
BIZ_TEST_DB_PATH=/tmp/bizsense-tests.db .venv/bin/pytest ...
cd ..
npm test
```

**E2E existant :** `e2e/run.sh`, `e2e/prepare-fixture.sh`, `e2e/pilot-e2e.mjs`. Pour preserver le repo, ce scenario peut etre lance sur une copie temporaire sans artefacts dans le repo. `e2e/artifacts` est genere; ne pas inclure de secret. `PYTHON`, `E2E_DB_PATH`, `E2E_API_PORT`, `E2E_WEB_PORT`. 

**No `git reset`, no `git checkout .`, no `git clean`.** 

## 3. Compte de demonstration

- Compte local fictif `demo@bizsense.example`, commerce `Boutique Démo Lomé`, Lome. **Aucun mot de passe en clair ici.** 
- Les identifiants locaux de demo sont dans `docs/DEMO_SCENARIO.md`, **uniquement pour base de démonstration, jamais production**, et le script refuse `APP_ENV=production`. 
- `seed_demo_business.py` cree un compte verifie et utilise les services metier reels. 
- Base locale separee. `PHONE_VERIFICATION_EXPOSE_CODE=true` + `WHATSAPP_PROVIDER=simulated` seulement local. No real Meta. 
- `e2e` compte `pilot-admin@bizsense.example` etc. No secret in runbook. 

## 4. Scenario de demonstration

1. Accueil `/`, connexion `#connexion`, e-mail local fictif, logout. 
2. `Boutique Démo Lomé`, dashboard. 
3. Vente espece 15 000 XOF, `payment_method=cash`. 
4. Vente Mobile Money 15 000 XOF, `mobile_money`. 
5. Vente à credit 5 000 XOF, `credit_sale`, `customer_name`, no liquidity. 
6. Remboursement client `customer_repayment`, `cash`/`mobile_money`, reduces receivable + treasury. 
7. Depense 3 000 XOF, `expense`. 
8. Consultation soldes `/api/financial-accounts`. 
9. Rapprochement `/rapprochement`, `GET /api/reconciliations`, `/report`, `GET /api/reports/weekly-summary`, `COMPLET/PARTIEL/INSUFFISANT`. 
10. `transaction.correct`, `transaction.cancel`, `reversal_of_id`, original `confirmed`. 
11. Historique `/transactions`, `GET /api/transactions`. 
12. Analyse IA `/analyses`, `POST /api/ai/explain-reconciliation`, `GET /api/ai/analyses` **seulement si `FINANCIAL_ANALYSIS_PROVIDER=rodium`, `RODIUM_API_KEY`, `RODIUM_MODEL`, `AI_GATEWAY_ALLOWED_MODELS`, `PROXY_SHARED_SECRET`, `RODIUM_API_URL`, `RODIUM_TIMEOUT_SECONDS`, `RODIUM_MAX_OUTPUT_TOKENS`, `RODIUM_JSON_MODE`, `RODIUM_TOKEN_PARAMETER`, `RODIUM_FALLBACK_MODELS`, `RODIUM_FAST_MODEL`, `RODIUM_STT_MODEL`, `MESSAGE_UNDERSTANDING_PROVIDER`, `SALE_EXTRACTION_PROVIDER`, `TRANSCRIPTION_PROVIDER`, `WHATSAPP_PROVIDER`, `SMTP`, `MFA`, `CORS`, `APP_ENV`, `DATABASE_URL`, `AUTH_SECRET_KEY`**. No real call. If not configured, honest `503`/`FinancialAnalysisDisabled`. 
13. Confirmation explicit `PendingConfirmation`, `1/2/3`, `pending_id`, `CONFIRMATION_EXPIRY_MINUTES=30`, idempotence. No write before confirm. 
14. Logout `POST /api/auth/logout`. 

### Transfert interne

- `internal_transfer`, `source_account`, `destination_account`, `PaymentMethod`, total neutre. `test_phase4`, `test_pg`. 

### Frais Mobile Money

- `expense` + `frais mobile money`, `FRAIS_MOBILE_MONEY`, `FRAIS_MOMO`, separate. 

### Admin

- `/espace-pilotage`, `super_admin`, `RBAC`, `MFA`, `SUPPORT`, `test_admin`. 

## 5. Resultats attendus verifies

- `docs/DEMO_SCENARIO.md` local seed : `tresorerie_caisse 54000`, `ventes_encaissees 15000`, `chiffre_affaires_total 20000`, `charges 3000`, `creances_restantes 3000`, `benefice_net null`, `apport_initial_hors_ca 50000`. 
- **Mission final local seed reproduced : same numbers.**
- **E2E local on temp copy : `20/20 parcours réussis`.** `M1`,`M2`,`M3`,`M4`,`M5`,`M8`,`P1`,`P2`,`P3`,`P4`,`P5`,`P6`,`P7`,`P8`,`M6`,`M7`,`A1`,`A2`,`A3`,`A4`. 
- Backend full `874 passed,17 skipped`. Frontend `176 passed`. `npm run build`. 
- **No `net profit`, no `COGS`, no `TVA`, no invented amount.** 

## 6. Secours

- **IA indisponible :** `FINANCIAL_ANALYSIS_PROVIDER=none`, no `RODIUM_API_KEY`, `AI_GATEWAY_ALLOWED_MODELS`, `503`, `FinancialAnalysisDisabled`, no real call, backend financial still works. 
- **WhatsApp simule indisponible :** `WHATSAPP_PROVIDER=simulated`, no Meta, no real message, `/api/simulate/whatsapp`, `WHATSAPP_PROVIDER=cloud` not. 
- **Base indisponible :** `/health`, `/health/ready`, no claim, restart local. 
- **SMTP indisponible :** `EMAIL_PROVIDER=console`, no production. 
- **MFA/admin indisponible :** no bypass, no security disable. 

## 7. Remise à zéro des données de démonstration

**Only safe local/temp demo DB.** `seed_demo_business.py --reset` + local `DATABASE_URL`, `APP_ENV=development`, not production, `--reset` only `Boutique Démo Lomé` in temp, no real data, no remote. `e2e/run.sh` uses `prepare-fixture.sh` which `rm -f` only `E2E_DB_PATH`. **Do not use `git clean`, `git reset`, delete repo files, or real DB.** No backup real. 

## 8. Limitations a annoncer

- Local only; no production. 
- MobileMoney sale validated by backend tests + seeded MMO + E2E transfer, but no Meta real. 
- IA simulated/unavailable; no real provider, no invented cost. 
- `en` partial; `ewe/mina` unavailable; `fr`; UI `fr`. 
- no TTS, no proactive, no stock/supplier, no `MERCHANT_MEMBER`, no production, `npm audit` dev-only esbuild/Vite not applied, `X-BizSense-Session-Mode`, `SameSite=lax`, `CSP`, `legacy JWT`, `FORWARDED_ALLOW_IPS`, `origin/main`, `C5`, `C13`, `admin_analytics`, `M5`. 
- `docs/DEMO_SCENARIO.md` includes local-only demo credentials; not in this runbook. 
