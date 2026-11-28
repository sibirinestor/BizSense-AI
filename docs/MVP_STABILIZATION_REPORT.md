# BizSense AI — Rapport de stabilisation MVP

Date : 2026-11-24
Périmètre : lots A à F de la demande CRAFT (vérification de compte, idempotence IA,
tests SSRF, contrat Rodium, vérification globale, préparation de la simplification).

Aucun commit, aucun push, aucune opération sur le dépôt Git parent
(`/home/nestor/Documents`) n'a été effectué. Toutes les modifications sont locales au
répertoire BizSense AI.

---

## 1. Synthèse

| Statut | Éléments |
| --- | --- |
| **Corrigé et testé** | Vérification de compte (backend + UI, cooldown, expiration, reprise après rechargement, erreurs réseau) ; idempotence IA (échecs pré-appel, issues incertaines, processing bloqué, conflit de clé) ; SSRF média (URL, redirections, taille, content-type, timeout, DNS, pair connecté) ; contrat Rodium (variantes acceptées, payload incomplet rejeté) ; durcissement config production. |
| **Corrigé mais non testé automatiquement** | Rendu React du parcours de vérification (aucun environnement DOM/jsdom dans le projet) ; comportement de la vérification « pair connecté » avec un vrai transport HTTP. |
| **Partiellement corrigé** | Livraison réelle du jeton de vérification : aucun fournisseur e-mail n'est configuré, donc la production reste dépendante d'un canal externe. Cooldown de renvoi en mémoire (mono-processus). |
| **Non corrigé** | DNS rebinding totalement étanche (voir dette technique) ; indicateur automatique de processing bloqué (pas de balayage périodique) ; suppression des composants morts identifiés au lot F. |
| **Bloqué par dépendance externe** | Envoi effectif d'e-mails/SMS de vérification. Aucun credential ni fournisseur externe n'a été ajouté. |

---

## 2. Lot A — Vérification des comptes

### Backend (`backend/app/api/routes/auth.py`)

- `register` ne renvoie `verification_token` qu'en environnement `dev/development/test/local`.
- `POST /api/auth/resend-verification` :
  - réponse générique anti-énumération (`status: ok`) pour e-mail inconnu, déjà vérifié ou inactif ;
  - cooldown de 60 s par e-mail, en mémoire ;
  - en cas de cooldown, réponse `429` avec `Retry-After` **et** un détail structuré
    `{ "message": ..., "retry_after_seconds": N }` ;
  - jeton renvoyé uniquement hors production.
- `POST /api/auth/verify` reste strict (type, expiration, signature) et idempotent.

### Frontend

- `src/lib/api.js` : ajout de `authApi.resendVerification(email)`.
- `src/lib/apiClient.js` : lecture des détails d'erreur structurés (`detail.message`,
  `detail.retry_after_seconds`) sans casser les détails textuels existants.
- `src/lib/store.jsx` : `register` gère `verification_required` sans jeton ; `login`
  lève une erreur typée `verification_required` (avec e-mail) pour un compte non vérifié.
- `src/pages/Auth.jsx` :
  - écran de vérification dédié (saisie du code/jeton) ;
  - renvoi avec cooldown affiché seconde par seconde ;
  - message explicite sur l'expiration ;
  - reprise après rechargement via `localStorage` (`bizsense.pendingVerification`) ;
  - erreurs réseau affichées ;
  - retour à la connexion après vérification réussie ;
  - en développement, le jeton renvoyé par l'API est prérempli ; en production, aucun
    jeton n'est exposé et le texte indique qu'un canal de messagerie doit être configuré.

### Limite assumée

Sans fournisseur e-mail/SMS configuré, un utilisateur de production ne peut pas recevoir
son jeton. Aucun faux envoi n'est simulé : l'UI l'indique explicitement. C'est une
dépendance externe, pas un bug silencieux.

---

## 3. Lot B — Idempotence IA

### États et transitions

| État | Sens | Transition autorisée |
| --- | --- | --- |
| `processing` | Réservation atomique avant appel provider | `completed`, `insufficient_data`, `failed` |
| `completed` | Analyse persistée | rejeu idempotent (même clé) |
| `insufficient_data` | Snapshot insuffisant, aucun appel provider | rejeu idempotent |
| `failed` (code pré-appel) | Échec certain avant tout appel externe | reprise avec la même clé possible |
| `failed` (issue incertaine) | Timeout, indisponibilité, erreur réseau, processing expiré | rejeu de l'échec ; reprise avec une **nouvelle** clé |
| `failed` (réponse invalide) | Réponse reçue mais rejetée | rejeu de l'échec ; nouvelle clé pour relancer |

### Implémentation (`financial_analysis_service.py`)

- Constante `PRE_CALL_SAFE_ERROR_CODES = {provider_disabled, configuration_error, authentication_error}`.
- `_try_reclaim_pre_call_failure` : reprise atomique (UPDATE conditionnel) d'une ligne
  `failed` uniquement pour ces codes, avec remise à zéro des champs de résultat.
- `_is_stale_processing` / `_mark_stale_processing` : une ligne `processing` de plus de
  10 minutes est marquée `failed` avec `error_code = stale_processing_unknown` et auditée.
  Aucun nouvel appel externe n'est déclenché automatiquement.
- `external_call_attempted` : si un appel provider a été tenté, un code « pré-appel »
  est reclassé en `provider_error` pour ne jamais autoriser un rejeu automatique.
- Concurrence : la contrainte unique `(business_id, idempotency_key)` reste la barrière ;
  un appel concurrent perdant relit l'état et rejoue ou signale `analysis_in_progress`.

### Tests (`backend/app/tests/test_phase5_p0_ai_idempotency.py`)

- échec de configuration pré-appel → reprise avec la même clé, un seul appel provider ;
- timeout → **aucun** nouvel appel avec la même clé, échec rejoué ;
- réponse invalide → aucun rejeu automatique ;
- même clé + autre clôture → conflit 409 ;
- processing de plus de 10 minutes → marqué `stale_processing_unknown`, rejoué sans appel.

---

## 4. Lot C — SSRF média

### Code (`backend/app/services/message_processor.py`)

- Schémas limités à HTTP/HTTPS, userinfo interdit, `localhost`/`.local` interdits.
- Résolution DNS puis rejet des IP privées, loopback, link-local, multicast, réservées,
  non spécifiées (IPv4 et IPv6).
- Redirections non suivies automatiquement : chaque cible est revalidée (max 3).
- Taille contrôlée via `Content-Length` puis en streaming.
- **Ajout** : rejet des `Content-Type` non audio (liste configurée + `application/octet-stream`).
- **Ajout** : vérification best-effort de l'adresse réellement connectée quand le transport
  l'expose (`network_stream` / `server_addr`).

### Tests (`backend/app/tests/test_phase5_p0_media_ssrf.py`)

HTTP/HTTPS publics autorisés ; rejet de localhost, 127.0.0.1, IP privées, `::1`,
adresses réservées, `.local`, userinfo, schémas non HTTP(S), DNS en échec ; redirection
vers IP privée et vers localhost ; dépassement de taille (en-tête et streaming) ;
content-type interdit ; timeout ; pair connecté privé.

Tous les tests utilisent des mocks : aucun accès réseau réel.

### Risque résiduel

La résolution DNS et la connexion restent deux étapes distinctes : un rebinding DNS
théorique entre les deux n'est pas totalement exclu. La vérification du pair connecté
réduit ce risque sans le supprimer (voir `docs/TECHNICAL_DEBT.md`).

---

## 5. Lot D — Contrat Rodium

Cohérence vérifiée entre prompt système, schéma Pydantic, parsing, normalisation et
validation des références/montants.

- Le prompt impose `facts[].amount`, `hypotheses[].reason/confidence`,
  `missing_data[]` objets, `recommendations`, `confidence`.
- La normalisation accepte uniquement des variantes de forme sûres :
  - `amount` manquant sur un fait dont la référence est connue → rempli depuis le snapshot ;
  - alias `justification` → `reason`, puis suppression de l'alias (le schéma interdit les
    champs supplémentaires) ;
  - `confidence` d'hypothèse manquante → `low` ;
  - `missing_data` en chaînes → objets `{code,label}` ;
  - `recommendations` / `confidence` manquantes → valeurs provisoires, la confiance finale
    étant toujours recalculée par le backend.
- Un payload manifestement incomplet (`{"summary": "x"}`) reste rejeté (502).
- Référence inconnue, montant incohérent, montant non vérifié dans un texte, champ
  supplémentaire : rejetés.

Tests : `backend/app/tests/test_phase5_p0_rodium_contract.py`.

---

## 6. Lot E — Vérification globale

| Commande | Résultat observé |
| --- | --- |
| `npm test` | **36 tests, 36 pass, 0 fail** (34 initiaux + 2 tests d'erreurs API ajoutés) |
| `npm run build` | **succès**, build Vite terminé (`✓ built in 1.20s`) |
| `cd backend && .venv/bin/python -m pytest` | **295 passed, 0 failed**, 1168 warnings, 82.41 s (base de test isolée) |
| Tests backend ciblés (6 fichiers IA/auth/SSRF/contrat) | **exit 0** |
| `alembic heads` | **un seul head** : `0008_p0_ai_analyses` |

Aucune migration ajoutée : les statuts d'idempotence utilisent la colonne texte existante.
Aucune migration historique supprimée, aucune opération destructive de base.

### Warnings observés (non bloquants, préexistants)

- `FastAPI.on_event` déprécié → préférer les handlers `lifespan`.
- `pytest-asyncio` : `asyncio_default_fixture_loop_scope` non défini.
- `asyncio.iscoroutinefunction` déprécié (Starlette/FastAPI).
- Ces warnings n'affectent pas les résultats.

### Fichiers modifiés dans cette passe

- `backend/app/api/routes/auth.py`
- `backend/app/main.py`
- `backend/app/services/financial_analysis_service.py`
- `backend/app/services/message_processor.py`
- `backend/app/services/providers/rodium_financial_provider.py`
- `backend/app/tests/conftest.py` (override optionnel `BIZ_TEST_DB_PATH`)
- `backend/app/tests/test_phase3_task21_security_hardening.py`
- `backend/app/tests/test_phase5_p0_ai_idempotency.py` (nouveau)
- `backend/app/tests/test_phase5_p0_auth_verification.py` (nouveau)
- `backend/app/tests/test_phase5_p0_media_ssrf.py` (nouveau)
- `backend/app/tests/test_phase5_p0_rodium_contract.py` (nouveau)
- `src/lib/api.js`, `src/lib/apiClient.js`, `src/lib/store.jsx`
- `src/lib/__tests__/apiClient.test.js`
- `src/pages/Auth.jsx`

---

## 7. Lot F — Simplifications identifiées (aucune suppression effectuée)

| Proposition | Emplacement | Risque | Commentaire |
| --- | --- | --- | --- |
| Supprimer `FormScreen.jsx` | `src/components/FormScreen.jsx` | Faible | Aucun import détecté dans `src`. À confirmer par recherche dynamique avant suppression. |
| Supprimer `PeriodSelect.jsx` | `src/components/PeriodSelect.jsx` | Faible | Aucun import détecté. |
| Factoriser les helpers de test IA dupliqués (`_account`, `_tx`, `_close`) | tests phase 5 | Faible | Duplication entre fichiers de test ; extraction dans un module de fixtures. |
| Réduire les branches démo/live redondantes | pages `Overview`, `Credits`, `Insights` | Moyen | Comportement métier distinct ; ne pas fusionner sans tests visuels. |
| Extraire le calcul de date par défaut | `src/components/modals.jsx` | Faible | `todayISO` local ; pourrait rejoindre `src/lib/format.js`. |
| Dédupliquer la gestion d'erreurs provider | `financial_analysis_service.py` | Faible | Les deux blocs `except` se ressemblent ; extraction possible sans changer le comportement. |

Aucune de ces propositions n'a été appliquée dans ce lot.

---

## 8. Limites de vérification

- Le rendu React du parcours de vérification n'est pas couvert par un test DOM : le projet
  n'a pas d'infrastructure jsdom/React Testing Library, et aucune dépendance n'a été ajoutée.
- La livraison réelle du jeton en production dépend d'un fournisseur e-mail/SMS externe
  non configuré.
- La vérification « pair connecté » est best-effort selon le transport HTTP utilisé.
- Le cooldown de renvoi est en mémoire : il n'est pas partagé entre plusieurs instances.
