# Passation d'équipe - BizSense AI

> Document destiné aux AI Tech Lead et Product Lead qui reprennent le projet après la consolidation
> du Team Lead. Il remplace les connaissances orales : tout ce qui est affirmé ici est vérifiable
> dans le dépôt ou dans les documents cités. Aucune affectation nominative ni échéance n'est
> inventée.

## 1. Contexte

BizSense AI aide un commerçant à comprendre et piloter son argent en une semaine. Le produit
combine :

- un assistant conversationnel WhatsApp (et une interface web) qui comprend une opération en
  français, en montre un aperçu et attend une confirmation explicite ;
- un moteur financier déterministe qui reste la seule source de vérité ;
- un espace Super Admin pour superviser commerces, rôles, audit, quotas et consommation IA.

Le MVP est centré sur le marché togolais, en FCFA (XOF), avec le français comme langue prioritaire.
L'anglais est partiel ; l'éwé et le mina sont deux langues distinctes, non disponibles.

## 2. État du dépôt

| Élément | État |
|---|---|
| Branche de travail et de déploiement | `dev` |
| Branche par défaut du dépôt distant | `main` |
| Remote | `https://github.com/sibirinestor/BizSense-AI.git` |
| Commit de consolidation | Voir `git log -1 --format='%H %s'` sur `dev` |
| Migrations | 28 révisions, tête unique `0028_ai_usage_costs` |
| Secrets | Aucun secret versionné ; `.env` et `backend/.env` ignorés |
| Fichiers protégés | Les 14 documents `docs/M5_*` sont conservés à l'identique (SHA-256 vérifiés) |

Le dépôt contient aussi des rapports de phases historiques. Ils documentent l'évolution du projet
mais ne décrivent pas tous l'état final : se référer à `PROJECT_STATUS.md`.

## 3. Architecture en une page

```
Frontend React/Vite (Cloudflare Pages)
  └─ Function /api/* (secret partagé) ──► Backend FastAPI (Render, Docker)
                                            ├─ API marchande / webhooks WhatsApp
                                            ├─ Moteur financier déterministe ──► PostgreSQL (Neon)
                                            ├─ AI Gateway ──► RodiumAI (LLM, STT)
                                            └─ Espace Super Admin (RBAC, audit)
```

Détails : `TECHNICAL_ARCHITECTURE.md`. Variables : `ENVIRONMENT_CONFIGURATION.md`.

## 4. Décisions techniques à respecter

| Décision | Conséquence pratique |
|---|---|
| Le moteur financier déterministe est la seule vérité | Ne jamais laisser un LLM écrire un montant, un solde ou un moyen de paiement |
| Confirmation explicite obligatoire | Toute écriture issue de l'IA passe par un `PendingConfirmation` actif |
| Une vente à crédit non payée n'est pas une liquidité | Elle crée une créance, pas une entrée de trésorerie |
| Un transfert interne est neutre | Il ne change jamais le total des liquidités |
| AI Gateway unique, sans retry après timeout | Un timeout devient `unknown_after_call` ; ne pas ajouter de reprise automatique |
| Liste blanche IA obligatoire, échec fermé | Modèle vérifié **et** autorisé, sinon refus avant réseau |
| Sessions comptables séparées | Une consommation facturée survit à un rollback métier |
| Aucun tarif inventé | Coût `estimated` avec grille publiée, sinon `unavailable` |
| Migrations appliquées non réécrites | Ajouter une révision additive, jamais modifier l'historique |
| Secrets côté serveur uniquement | Le frontend ne contient aucune clé |

Journal complet : `TECHNICAL_DECISIONS.md`.

## 5. Fonctionnalités existantes

Voir `PROJECT_STATUS.md` pour le détail. En résumé : authentification, onboarding WhatsApp-first,
ventes, dépenses, comptes, créances, rapprochement, rapports, corrections/annulations, assistant
français, catalogue, administration et supervision IA sont opérationnels localement. WhatsApp
Cloud, e-mail SMTP, IA réelle et transcription sont **conditionnels** à une configuration.

## 6. Commandes utiles

```bash
# Backend
cd backend
source .venv/bin/activate
alembic heads
alembic upgrade head
uvicorn app.main:app --reload

# Tests backend complets
.venv/bin/python -m pytest -o addopts='' -q

# Tests ciblés
.venv/bin/python -m pytest -o addopts='' -q app/tests/test_ai_gateway.py
.venv/bin/python -m pytest -o addopts='' -q app/tests/test_migrations_chain.py
.venv/bin/python -m pytest -o addopts='' -q app/tests/test_pagination_lists.py

# Frontend
npm install
npm test
npm run build
npm run dev
```

## 7. Tests de référence

| Fichier | Ce qu'il protège |
|---|---|
| `test_ai_gateway.py` | Échec fermé, tokens, coûts, quotas, aucun retry, sessions comptables |
| `test_ai_usage_service.py` | Report mensuel, libération de quota, tarifs versionnés |
| `test_admin_ai_usage.py` | Supervision : quotas, prix, modèles, permissions |
| `test_admin_roles_settings.py` | RBAC et réglages plateforme |
| `test_migrations_chain.py` | Linéarité, installation neuve, upgrade `0027→0028`, downgrade |
| `test_pagination_lists.py` | Bornes, offsets, recherche client, isolation multi-tenant |
| `test_phase16_multi_tenant_isolation.py` | Accès croisé entre commerces |
| `test_lot2_financial_corrections.py` | Corrections, annulations, soldes, audit |
| `test_pg_financial_concurrency.py` | Concurrence PostgreSQL (job CI dédié) |

## 8. Configuration nécessaire avant une mise en ligne

1. `DATABASE_URL` PostgreSQL avec TLS (`sslmode=require`).
2. `AUTH_SECRET_KEY` forte (32 caractères minimum), `DEBUG=false`.
3. `CORS_ORIGINS` explicite et `PROXY_SHARED_SECRET` identique entre Render et Cloudflare.
4. WhatsApp Cloud : jeton, `phone_number_id`, secret d'application, jeton de vérification.
5. SMTP réel et `PRIVACY_CONTACT_EMAIL`.
6. RodiumAI : clé, modèles vérifiés, `AI_GATEWAY_ALLOWED_MODELS` cohérent.
7. Grille tarifaire publiée si un coût doit être affiché.
8. `preDeployCommand: python -m scripts.migrate` avant bascule du trafic.

## 9. Risques connus

| Risque | Impact | Mitigation actuelle | Suite |
|---|---|---|---|
| Allowlist IA absente en production | Toutes les fonctions IA refusent | Échec fermé + configuration `render.yaml` | Vérifier `GET /api/admin/ai-models` après déploiement |
| Coût réel indisponible | Pilotage budgétaire incomplet | Coût estimé ou « indisponible », jamais inventé | Ingérer une source de facturation fiable |
| Verrou WhatsApp mono-processus | Ordre non garanti entre deux messages d'un même expéditeur sur plusieurs instances | Déduplication en base du même message | Verrou partagé si multi-instance |
| SQLite en tests | Garanties de verrouillage limitées | Job PostgreSQL dédié en CI | Étendre les tests concurrents |
| `store.jsx` volumineux | Maintenance plus difficile | Aucun refactoring massif | Découper seulement avec un bénéfice mesuré |
| Documentation historique multiple | Risque de suivre un état obsolète | Documents de passation actuels | Archiver les rapports de phase |

## 10. Plan de reprise par priorité

### P0 - Sécuriser la mise en ligne

1. Valider la configuration Render/Cloudflare sur un environnement de recette.
2. Vérifier `GET /health/ready` (révision Alembic) et `GET /api/admin/ai-models`.
3. Exécuter un parcours marchand complet avec WhatsApp Cloud réel et un compte de test.
4. Vérifier qu'aucun secret n'apparaît dans les logs ni dans le frontend.

### P1 - Fiabiliser l'IA et les coûts

1. Valider les identifiants de modèles et les délais par un appel contrôlé.
2. Publier une grille tarifaire versionnée validée par le Product Lead.
3. Décider de la source de coût réel (`actual_cost`).
4. Compléter `access_provider` / `model_provider` et les secondes audio si le pilotage l'exige.

### P2 - Compléter l'expérience produit

1. Pagination visible côté web (boutons, total) sur les listes déjà bornées.
2. Poursuivre l'anglais (écritures et clarifications) avec validation produit.
3. Étudier TTS uniquement si une décision explicite est prise.
4. Documenter un parcours de démonstration commercial.

### P3 - Industrialiser

1. Verrou WhatsApp inter-instances si le déploiement devient multi-instance.
2. Tests de charge et mesure de latence réelle.
3. Nettoyage progressif de `store.jsx`, sans refactoring massif non justifié.

## 11. Responsabilités à confirmer

Les rôles sont décrits fonctionnellement, sans nomination :

- **AI Tech Lead** : architecture IA, passerelle, registre, quotas, coûts, providers, STT/TTS,
  sécurité IA, dette technique IA, priorisation P1.
- **Product Lead** : proposition de valeur, cible, parcours, périmètre MVP, limites acceptées,
  validation des langues, priorités produit, critères d'acceptation.
- **Team Lead / coordination** : état global, branche et commit, documentation, risques,
  dépendances, arbitrages restants et échéances à fixer collectivement.

Les noms, affectations et dates restent à confirmer par l'organisation. Ne pas les inventer.

## 12. Où chercher quoi

| Besoin | Document |
|---|---|
| Vision, périmètre, règles métier, critères d'acceptation | `CAHIER_DES_CHARGES_BIZSENSE_AI.md` |
| Architecture, flux, sécurité, déploiement | `TECHNICAL_ARCHITECTURE.md` |
| Installation et commandes | `DEVELOPER_SETUP.md` |
| Variables et secrets | `ENVIRONMENT_CONFIGURATION.md` |
| État réel des fonctionnalités | `PROJECT_STATUS.md` |
| Décisions et arbitrages | `TECHNICAL_DECISIONS.md` |
| Contrats HTTP | `ENDPOINTS.md` |
| Règles financières détaillées | `FINANCIAL_RULES.md` |
| Déploiement | `DEPLOYMENT.md`, `GO_LIVE.md` |
| Corpus et décisions M5 | `docs/M5_*.md` (protégés, non modifiés) |
