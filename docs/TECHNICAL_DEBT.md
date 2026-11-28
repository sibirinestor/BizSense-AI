# BizSense AI — Dette technique

État au 2026-11-24. Ce document liste la dette connue, sans la corriger. Les éléments
marqués « introduit/identifié » proviennent de la passe de stabilisation CRAFT.

## Priorité haute

### 1. Livraison du jeton de vérification en production
- **Constat** : aucun fournisseur e-mail/SMS n'est configuré. En production, le backend
  n'expose plus `verification_token`, et le frontend l'indique explicitement.
- **Impact** : un nouvel utilisateur de production ne peut pas vérifier son compte sans
  canal externe.
- **Action** : intégrer un fournisseur transactionnel (e-mail ou SMS), envoyer un code
  court (et non le JWT complet), tracer l'envoi, prévoir un gabarit anti-phishing.
- **Bloquant externe** : oui (compte/credentials fournisseur).

### 2. Cooldown de renvoi en mémoire
- **Constat** : `_resend_verification_last_sent` est un dictionnaire process-local.
- **Impact** : cooldown contournable avec plusieurs workers/instances ; perdu au redémarrage.
- **Action** : stocker le dernier envoi en base (table dédiée ou colonne user) avec index
  unique, ou dans un cache partagé si l'infrastructure en dispose.

### 3. Rate limiting de connexion en mémoire
- **Constat** : `LoginRateLimiter` est également process-local (préexistant).
- **Impact** : même limite multi-instances que le cooldown de renvoi.
- **Action** : backend partagé (base ou cache) avant scale horizontal.

### 4. DNS rebinding sur le téléchargement média
- **Constat** : l'URL est résolue et validée, puis la connexion refait sa propre résolution.
  Une vérification best-effort du pair connecté a été ajoutée, mais elle dépend du transport.
- **Impact** : fenêtre TOCTOU théorique entre validation et connexion.
- **Action** : épingler l'IP validée dans le transport HTTP, ou utiliser un proxy sortant
  dédié avec liste d'autorisation. Documenter la limite tant que ce n'est pas fait.

## Priorité moyenne

### 5. Reprise des analyses IA bloquées
- **Constat** : une ligne `processing` de plus de 10 minutes est marquée en échec
  `stale_processing_unknown` à la prochaine requête avec la même clé. Il n'existe pas de
  balayage périodique.
- **Impact** : une analyse abandonnée reste `processing` jusqu'à ce qu'un client revienne
  avec la même clé ; aucune notification.
- **Action** : tâche de maintenance (cron/worker) qui marque les `processing` expirées,
  avec audit, sans relancer l'appel externe.

### 6. Appel provider asynchrone dans un endpoint synchrone
- **Constat** : `explain_reconciliation` est synchrone et exécute le provider async via
  `asyncio.run` quand aucune boucle n'est active.
- **Impact** : bloque un thread worker pendant l'appel réseau ; rend le routage async
  impossible sans refonte.
- **Action** : passer l'endpoint et l'orchestration en `async def`, ou déléguer à une file
  de tâches avec statut consultable.

### 7. Idempotence des échecs incertains
- **Constat** : après un timeout ou une indisponibilité, la même clé rejoue l'échec ;
  une nouvelle clé est nécessaire pour relancer.
- **Impact** : comportement sûr (pas de double appel payant) mais peu ergonomique pour
  l'utilisateur qui réessaie avec la même requête.
- **Action** : exposer un champ `retryable` et un identifiant de nouvelle tentative dans
  la réponse, ou une route explicite « relancer » qui génère une nouvelle clé côté serveur.

### 8. Jeton d'authentification en `localStorage`
- **Constat** : le frontend stocke le JWT dans `localStorage` (documenté dans l'UI).
- **Impact** : vulnérable au XSS ; pas de révocation centralisée.
- **Action** : cookies `httpOnly` + `SameSite`, protection CSRF, rotation/refresh token.

## Priorité basse

### 9. Composants non référencés
- `src/components/FormScreen.jsx` et `src/components/PeriodSelect.jsx` ne sont importés
  nulle part dans `src`.
- **Action** : confirmer par analyse dynamique puis supprimer, ou réintégrer si prévus.

### 10. Duplication dans les tests IA
- Helpers `_account`, `_tx`, `_close`, seeds dupliqués entre fichiers de tests phase 5.
- **Action** : extraire dans un module de fixtures partagé.

### 11. Logique d'erreur provider dupliquée
- Les deux blocs `except` de `explain_reconciliation` partagent la finalisation, l'audit et
  le mapping d'erreurs.
- **Action** : factoriser sans modifier la classification pré-appel / issue incertaine.

### 12. Warnings de dépréciation
- `FastAPI.on_event("startup")` déprécié → `lifespan`.
- `pytest-asyncio` : `asyncio_default_fixture_loop_scope` non défini.
- **Action** : migrer au `lifespan` et fixer l'option pytest dans `pytest.ini`.

### 13. Base de test partagée
- Le chemin par défaut reste `backend/app/tests/test_bizsense.db`, ce qui provoque des
  verrous si plusieurs exécutions pytest tournent en parallèle.
- Un override `BIZ_TEST_DB_PATH` a été ajouté pour permettre des runs isolés.
- **Action** : utiliser systématiquement un fichier temporaire unique en CI.

## Dette écartée volontairement

- Les branches démo/live des pages ne sont pas fusionnées : elles portent des règles métier
  et des libellés différents. Une simplification sans tests visuels serait risquée.
- Aucune migration destructive ou historique n'a été touchée.
- Aucune dépendance frontend/backend n'a été ajoutée.
