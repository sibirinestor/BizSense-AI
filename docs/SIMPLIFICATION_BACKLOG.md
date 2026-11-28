# Backlog de simplification — BizSense AI

**Date :** 2026-11-23  
**Portée :** propositions uniquement. Aucun code, test, migration, configuration ou dépendance n'a été modifié.  
**Références :** `docs/COMPLEXITY_AUDIT.md`, `docs/MVP_CODE_MAP.md`.

## Règles d'utilisation

- Priorités : **P0** immédiat/risque critique, **P1** avant lancement, **P2** utile non urgent, **P3** facultatif.
- Gains estimés : **Faible / Moyen / Élevé** (qualitatifs). Aucune économie de lignes n'est prétendue mesurée.
- Ne pas simplifier en sacrifiant la sécurité, l'isolation tenant, l'idempotence, l'audit ou la cohérence financière.
- Toute suppression de code "mort" doit être confirmée par recherche statique et, si pertinent, recherche dynamique.

## Backlog priorisé

| ID | Problème | Fichiers / modules | Simplification proposée | Gain estimé | Risque | Priorité |
|---|---|---|---|---|---|---|
| S-01 | Composants frontend morts | `src/components/FormScreen.jsx`, `src/components/forms/TransactionForm.jsx`, `src/components/PeriodSelect.jsx` | Vérifier absence d'imports dynamiques, puis supprimer ou archiver hors `src`. | Faible | Faible | P0 |
| S-02 | Docs/UI stales sur capacités réelles | `README.md`, `docs/MVP_AUDIT.md`, `src/pages/Insights.jsx`, docs d'audit | Aligner le statut réel : backend présent / frontend absent / post-MVP. Ne pas présenter IA/rapprochement/comptes comme inexistants si le backend existe. | Moyen | Faible | P0 |
| S-03 | Période démo/archivage incohérente | `src/lib/store.jsx:761`, `src/components/AppShell.jsx`, `Overview.jsx`, `Transactions.jsx`, `Credits.jsx`, `Insights.jsx`, `Reconciliation.jsx`, `Reports.jsx` | Décision produit : soit implémenter `isCurrentWeek` réel, soit retirer sélection d'archive et branches mortes. Recommandation MVP : retirer. | Élevé | Moyen | P0 |
| S-04 | Double mode démo/live dans le même arbre | `src/lib/store.jsx`, `src/data/demo.js`, pages, composants | Isoler la démo derrière route `/demo` ou flag de build, ou réduire la démo à un jeu de données séparé. Éviter les `isLive` dans les pages cœur. | Élevé | Moyen | P1 |
| S-05 | Duplication du scope tenant dans les routes | 8 routers avec `_resolve_business_id`; `authorization_service.py` | Créer une dépendance FastAPI centrale pour résoudre `business_id`, vérifier l'accès et supporter l'agrégation multi-commerce. Migrer route par route. | Élevé | Moyen/Élevé | P1 |
| S-06 | Perte de sémantique des types backend dans l'UI | `src/lib/adapters.js`, pages Transactions/Overview/Reports | Garder `backendType` comme contrat primaire ; mapper vers labels UI explicites (stock, fournisseur, retrait, déclarations). | Moyen | Moyen | P1 |
| S-07 | Pile IA non consommée par le frontend | `backend/app/api/routes/ai_analyses.py`, `financial_analysis_service.py`, `financial_snapshot_service.py`, `financial_analysis_provider*`, `schemas/financial_analysis.py`, tests IA | Geler l'extension : feature flag/documentation "post-MVP", pas de nouveaux endpoints. Ne câbler au frontend qu'après décision produit. Retrait seulement après arbitrage. | Élevé | Moyen | P1 |
| S-08 | Helpers privés partagés entre services | `sale_service.py`, `sale_conversation_service.py`, `confirmation_service.py` | Extraire primitives domaine publiques (`sale_math.py`, `account_mutations.py`) ou renommer/exporter explicitement. | Moyen | Moyen | P1 |
| S-09 | Utilitaires/constantes dupliqués | `financial_rules.py`, `financial_integrity.py`, `financial_snapshot_service.py`, `products.py`, `confirmation_service.py`, extraction, core time | Centraliser types inflow/outflow, `utcnow`, `_as_utc`, normalisation noms, parsing montants. | Moyen | Moyen | P2 |
| S-10 | Store frontend trop large | `src/lib/store.jsx` | Découper en contextes `Auth`, `LiveData`, `Demo`, `UI`; mémoïser les valeurs; extraire sélecteurs purs. | Moyen | Moyen | P2 |
| S-11 | Pages frontend volumineuses | `Reconciliation.jsx`, `Overview.jsx`, `Credits.jsx`, `WhatsApp.jsx`, `Settings.jsx`, `Catalogue.jsx` | Extraire panneaux/formulaires/hooks quand on touche ces fichiers. Pas de refactor cosmétique global. | Moyen | Faible/Moyen | P2 |
| S-12 | RBAC partiel / modèle d'autorisation ambigu | `backend/app/core/rbac.py`, routes | Choisir et documenter : RBAC complet, ou modèle simple merchant-owner + tenant scope. Appliquer de façon cohérente. | Moyen | Moyen | P2 |
| S-13 | `WebhookEvent` orphelin | `backend/app/models/conversation.py`, `models/__init__.py`, migrations | Décider : retirer le modèle mort ou le formaliser avec migration/commentaire "post-MVP". | Faible | Faible/Moyen | P2 |
| S-14 | Couverture frontend minimale | `src/lib/__tests__/*` | Ajouter tests ciblés sur store/adapters et 1-2 flux critiques avant gros refactor frontend. | Moyen | Faible | P2 |
| S-15 | Tests tenant-scope route-par-route manquants | `backend/app/tests/*`, routers | Ajouter tests d'accès inter-tenant avant centralisation du scope (prérequis de S-05). | Élevé | Faible | P1 |
| S-16 | Chemin IA sync-over-async | `backend/app/services/financial_analysis_service.py:609` | Si IA conservée : rendre endpoint/service entièrement async. Si gelée : ne pas étendre. | Faible/Moyen | Moyen | P3 |
| S-17 | CSS volumineux avec risque de classes mortes | `src/styles/pages.css`, `base.css`, `layout.css` | Audit outillé des sélecteurs avant suppression. Ne supprimer que classes prouvées inutilisées. | Faible | Moyen | P3 |
| S-18 | Deux pipelines de confirmation | `confirmation_service.py`, `sale_conversation_service.py`, `message_processor.py` | Documenter la frontière, ajouter tests d'intégration croisés, ne fusionner qu'avec preuve de gain. | Moyen | Élevé | P3 |

## Top 5 à lancer en premier

1. **S-02** — aligner docs/UI (faible risque, fort gain de clarté).
2. **S-01** — supprimer composants morts confirmés.
3. **S-03** — trancher la période démo/archive (`isCurrentWeek`).
4. **S-15 + S-05** — sécuriser puis centraliser le scope tenant.
5. **S-07** — geler formellement la pile IA non consommée.

## Séquencement recommandé

| Horizon | Actions | Objectif |
|---|---|---|
| Semaine 1 | S-01, S-02, décision S-03/S-04/S-07 | Réduire le bruit et cadrer le MVP |
| Semaines 2-3 | S-15, S-05, S-06 | Sécurité maintenable et cohérence UI |
| Semaines 4-6 | S-08, S-09, S-10, S-14 | Réduire duplication et dette frontend |
| Plus tard | S-11, S-12, S-13, S-16, S-17, S-18 | Simplifications structurelles à risque maîtrisé |

## Critères d'acceptation d'une simplification

- Les tests existants pertinents passent.
- Aucun invariant financier, tenant isolation, idempotence ou audit n'est affaibli.
- Le comportement utilisateur MVP est inchangé, sauf décision produit explicite documentée.
- Le gain est décrit honnêtement (faible/moyen/élevé), sans chiffre inventé.
- Le statut MVP/post-MVP du module touché est mis à jour dans la documentation.