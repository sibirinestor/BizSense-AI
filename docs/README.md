# Documentation BizSense AI

Index de la documentation du dépôt. Les documents **courants** décrivent l'état
réel du code en décembre 2026. Les documents **historiques** (audits, rapports
de mission, plans) sont conservés pour la traçabilité : ils peuvent décrire une
version antérieure. En cas de contradiction, le code et les documents courants
priment.

## Commencer ici

| Document | À lire quand… |
|---|---|
| [`../README.md`](../README.md) | première découverte, installation rapide |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | vue d'ensemble du système et invariants |
| [`DEVELOPER_GUIDE.md`](DEVELOPER_GUIDE.md) | prise en main, commandes, conventions, extension |
| [`WEB_MODES.md`](WEB_MODES.md) | modes Classique / Vocal et parcours vocal |
| [`TTS.md`](TTS.md) | synthèse navigateur, TTS serveur, ElevenLabs |
| [`BOT_ARCHITECTURE.md`](BOT_ARCHITECTURE.md) | canaux conversationnels, états, confirmations |

## Architecture et contrats

| Document | Contenu |
|---|---|
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | architecture actuelle (frontend, backend, données, sécurité, déploiement) |
| [`BOT_ARCHITECTURE.md`](BOT_ARCHITECTURE.md) | pipeline conversationnel, WhatsApp, web, idempotence |
| [`AI_IO_ARCHITECTURE.md`](AI_IO_ARCHITECTURE.md) | entrées/sorties IA, passerelle, garde-fous |
| [`ASSISTANT_ACTION_CATALOG.md`](ASSISTANT_ACTION_CATALOG.md) | actions et intentions de l'assistant |
| [`ENDPOINTS.md`](ENDPOINTS.md) | routes HTTP et contrats |
| [`DATAMODEL.md`](DATAMODEL.md) | tables, relations et invariants |
| [`FINANCIAL_RULES.md`](FINANCIAL_RULES.md) | règles de calcul et décisions financières |
| [`BIZSENSE_FINANCIAL_DECISIONS_PENDING.md`](BIZSENSE_FINANCIAL_DECISIONS_PENDING.md) | arbitrages financiers encore ouverts |

## Développement

| Document | Contenu |
|---|---|
| [`DEVELOPER_GUIDE.md`](DEVELOPER_GUIDE.md) | environnement, tests, conventions, points d'extension |
| [`DEVELOPER_SETUP.md`](DEVELOPER_SETUP.md) | guide d'installation daté (30 nov. 2026), complément historique |
| [`ENVIRONMENT_VARIABLES.md`](ENVIRONMENT_VARIABLES.md) | toutes les variables d'environnement |
| [`OTP_VERIFICATION.md`](OTP_VERIFICATION.md) | vérification OTP e-mail / WhatsApp |
| [`PWA_ARCHITECTURE.md`](PWA_ARCHITECTURE.md) | fonctionnement PWA |

## Bases de données et exploitation

| Document | Contenu |
|---|---|
| [`POSTGRESQL.md`](POSTGRESQL.md) | PostgreSQL 16, pool, Alembic, migration |
| [`BACKUP_AND_RESTORE.md`](BACKUP_AND_RESTORE.md) | sauvegarde, restauration, RPO/RTO |
| [`DEPLOYMENT.md`](DEPLOYMENT.md) | déploiement, rollback, checklist |
| [`PRODUCTION_ARCHITECTURE.md`](PRODUCTION_ARCHITECTURE.md) | architecture cible et variantes |
| [`CLOUDFLARE_PAGES.md`](CLOUDFLARE_PAGES.md) | Pages, proxy `/api`, en-têtes, cache |
| [`GO_LIVE.md`](GO_LIVE.md) | conditions de mise en production |
| [`PREPRODUCTION_CHECKLIST.md`](PREPRODUCTION_CHECKLIST.md) | checklist de préproduction |
| [`SECURITY_AND_ACCESS.md`](SECURITY_AND_ACCESS.md) | sécurité et contrôle d'accès |

## WhatsApp et pilote terrain

| Document | Contenu |
|---|---|
| [`WHATSAPP_SETUP.md`](WHATSAPP_SETUP.md) | configuration Meta WhatsApp pas à pas |
| [`WHATSAPP_WEB_COMPARATIVE_AUDIT.md`](WHATSAPP_WEB_COMPARATIVE_AUDIT.md) | comparaison canal WhatsApp / web |
| [`DEMO_SCENARIO.md`](DEMO_SCENARIO.md) | scénario de démonstration et montants attendus |
| [`PILOT_OPERATIONS_GUIDE.md`](PILOT_OPERATIONS_GUIDE.md) | opérations du pilote terrain |
| [`PILOT_TEST_PLAN.md`](PILOT_TEST_PLAN.md) | plan de test du pilote |

## Historique et archives

Ces documents sont datés et ne décrivent pas nécessairement l'état courant :

- [`ARCHITECTURE_REFERENCE.md`](ARCHITECTURE_REFERENCE.md) — architecture au
  30 novembre 2026 (bannière de contexte en tête) ;
- [`ARCHITECTURE_DECISIONS.md`](ARCHITECTURE_DECISIONS.md) — décisions
  historiques ;
- [`TEAM_HANDOVER.md`](TEAM_HANDOVER.md) — passation d'équipe ;
- [`PROJECT_STATUS.md`](PROJECT_STATUS.md) — état de projet daté ;
- dossiers [`audit/`](audit/), [`admin-finalization/`](admin-finalization/),
  [`reference/`](reference/), [`validation/`](validation/),
  [`pilot-lome-10-15/`](pilot-lome-10-15/), [`superpowers/`](superpowers/) ;
- rapports `*_REPORT.md`, `MISSION_*`, `ADMIN_PHASE_*`, `MVP_*`, `LOT*` à la
  racine de `docs/`.

## Mettre à jour la documentation

- Nouvelle route → `ENDPOINTS.md`.
- Changement de schéma → `DATAMODEL.md` + migration Alembic.
- Nouvelle variable → `backend/.env.example` + `ENVIRONMENT_VARIABLES.md`.
- Changement d'architecture → `ARCHITECTURE.md` (et `BOT_ARCHITECTURE.md` si le
  pipeline conversationnel est concerné).
- Changement des modes web ou du TTS → `WEB_MODES.md` / `TTS.md`.

Ne jamais écrire de secret, de token ou de donnée personnelle réelle dans la
documentation.
