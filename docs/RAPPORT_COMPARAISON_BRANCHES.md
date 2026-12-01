# Rapport de comparaison des branches — 29 novembre 2026

## Méthode réellement appliquée

1. Cartographie des 14 worktrees et de toutes les branches (`git worktree list --porcelain`, `git branch -vv --no-abbrev`).
2. Comparaison d'arbres `git diff dev <branche>` (comparaison de contenu, valable malgré l'absence d'ancêtre commun).
3. Comparaison des empreintes blob de chaque branche avec les fichiers de l'arbre de travail de `dev` (485 fichiers hachés).
4. Recherche des fichiers présents dans une branche et absents de `dev` : **0 fichier absent dans les cinq branches prioritaires**.
5. Ouverture ciblée des rares fichiers où la branche est plus longue que `dev`, afin de distinguer un vrai delta d'une différence historique.

## 1. Différence historique vs différence de contenu

`git merge-base dev <branche>` est vide pour toutes les branches prioritaires : `dev` appartient à l'historique réécrit (`3309305` → … → `cbfe887`), les branches descendent de l'historique archivé `60f729a`. Les écarts de type « 25 commits en avance » sont donc des **différences d'historique**, pas des fonctionnalités manquantes.

Les comparaisons de contenu donnent :

| Branche | Fichiers communs | Contenu identique | Divergents | `dev` plus long | Branche plus longue |
|---|---:|---:|---:|---:|---:|
| `integration/admin-ui-lot5` | 326 | 195 | 131 | 120 | 2 |
| `feat/admin-ui-polish` | 324 | 189 | 135 | 125 | 2 |
| `integration/mvp-frontend-lot5` | 338 | 206 | 132 | 119 | 4 |
| `release/mvp-pilot-2026-11-26` | 262 | 158 | 104 | 94 | 3 |
| `integration/whatsapp-rodium` | 215 | 112 | 103 | 92 | 3 |

Dans l'immense majorité des cas, c'est `dev` qui contient la version la plus aboutie. Les cas où la branche est plus longue ont été ouverts un par un : il s'agit de versions **anciennes** (`functions/api/[[path]].js` inline avant refactorisation vers `_lib/apiProxy.js`), de corrections **déjà remplacées** dans `dev` (rapprochement en UTC avant `financial_calendar`, `json.loads` avant `sanitize_audit_metadata`, libellés de navigation avant renommage), ou de documentation **dépassée** (`/admin/*` avant `/espace-pilotage/*`).

## 2. Tableau fonctionnalité / fichier / état / delta utile / risque

| Fonctionnalité | Fichier(s) | État dans `dev` | État dans la branche | Delta utile | Risque si repris tel quel |
|---|---|---|---|---|---|
| Menu WhatsApp interactif et boutons liés au `pending` | `message_processor.py`, `whatsapp_webhook.py`, tests | Correctif B3 complet **+ 280 lignes** d'onboarding, audit et règles financières | Version B3/antérieure (1 118–1 502 lignes contre 1 670) | **Aucun** | Perte du hardening WhatsApp-first et financier |
| Administration (pages, routeur, styles) | `src/admin/**`, `admin.css`, `adminRoutes.js` | Pages enrichies (ex. `AdminRoles.jsx` 429 lignes contre 192) | Version initiale du lot 5 | **Aucun** | Perte des filtres, MFA, support, monitoring |
| Authentification marchande | `Auth.jsx`, `auth.py` | 1 419 / 933 lignes | 885 / 529 lignes | **Aucun** | Perte du parcours WhatsApp-first, OTP, révocation |
| Normalisation des rôles | `0014_normalize_user_role_values.py`, `merchant.py`, `admin_roles.py` | Migration **corrigée pour PostgreSQL** (quoting dialectal), `normalize_role` | Migration avec `existing_server_default` rewriting | **Aucun** | Régression PostgreSQL sur `0014` |
| Landing et UI marchande | `Landing.jsx`, `landing.css`, `pages.css` | Refondue (2 735 / 2 806 lignes) | 975 / 2 360 / 2 354 lignes | **Aucun** | Perte SEO, responsive, WebP |
| Proxy API Cloudflare | `functions/api/[[path]].js` | Refactoré vers `functions/_lib/apiProxy.js` (présent dans `dev`) | Version inline de 27 lignes | **Aucun** | Duplication et divergence de logique de proxy |
| Rapports financiers et fuseau | `reconciliation_report_service.py` | `financial_calendar`, fuseau métier `Africa/Lome` | `datetime.now(timezone.utc)` | **Aucun** | Perte du fuseau métier et des corrections Lot 1 |
| Journal d'audit | `api/routes/audit.py` | `sanitize_audit_metadata` | `json.loads` direct | **Aucun** | Perte de la rédaction PII |
| WhatsApp Cloud / Rodium | `whatsapp_cloud.py`, provider Rodium, `test_phase10_whatsapp_rodium.py` | Fichiers présents dans `dev`, variantes propres | 1 700 insertions de la branche `integration/whatsapp-rodium` | **Aucun retenu** — décision produit séparée (fournisseur non validé) | Écrasement des variantes durcies ; activation d'un fournisseur non configuré |
| Documentation SPA | `docs/SPA_FALLBACK_ADMIN.md` | Base `/espace-pilotage`, configurable | Base `/admin` | **Aucun** | Documentation fausse |
| Documentation WhatsApp | `docs/WHATSAPP_SETUP.md` | Section « Mise en production » en plus | Sans cette section | **Aucun** | Perte d'information |
| Variables d'environnement | `.env.example` (noms seulement) | 4 variables `VITE_*` | 1 variable `VITE_API_URL` | **Aucun** | Perte de configuration documentée |
| Rapports d'intégration des lots | `docs/LOT21_LOCAL_INTEGRATION_REPORT.md`, `docs/LOT2_INTEGRATION_REPORT.md` | Absents de `dev` | Non suivis dans deux worktrees | **Documentation seule**, sans impact fonctionnel | Faible : doublons de noms si copiés aveuglément |

## 3. Conclusion de la comparaison

- **Aucun fichier fonctionnel n'est absent de `dev`** dans les cinq branches examinées.
- **Aucun delta de code n'est à appliquer** : tous les sondages ciblés montrent que `dev` contient une version postérieure et plus défensive.
- Le seul élément récupérable est **documentaire** : les deux rapports de lot non suivis, copiés dans le worktree de consolidation sous leurs noms d'origine.
- Le risque principal n'est pas une perte de fonctionnalité, mais un **remplacement aveugle de fichiers** qui détruirait le travail Super Admin déjà durci.

## 4. Limites de cette vérification

- Les 131 / 135 / 132 / 104 / 103 fichiers divergents n'ont pas été relus **ligne par ligne** ; le classement par empreinte et nombre de lignes, puis l'ouverture de tous les cas « branche plus longue » et des fichiers stratégiques, constituent la preuve utilisée.
- Les 7 worktrees prunables et la branche `integration/whatsapp-rodium` n'ont pas fait l'objet d'une revue fonctionnelle complète au-delà des fichiers listés.
- Les différences de chemins Unicode (18 fichiers `docs/reference/*` avec guillemets dans `git ls-files`) sont un artefact d'affichage, pas des fichiers manquants.
- Aucune modification n'a été appliquée au dépôt principal à partir de cette comparaison.
