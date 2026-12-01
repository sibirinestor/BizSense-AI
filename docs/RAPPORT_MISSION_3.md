# Rapport de mission M3 — Observabilité minimale

**Date :** 29 novembre 2026
**Périmètre :** backend FastAPI de BizSense AI
**Statut :** `Testé localement`
**Référence de départ :** M1 et M2 terminées ; suite backend 705 passed, 17 skipped.

---

## 1. Audit de l'existant (avant modification)

| Élément | Constat |
|---|---|
| Logging | `logging.basicConfig(level=INFO)` dans `backend/app/main.py`, format texte, aucun champ structuré |
| Request ID | Absent : aucun middleware, aucun en-tête, aucun ContextVar |
| Middlewares HTTP | Limiteur de corps (`413`) et en-têtes privés (`Cache-Control: no-store`) |
| Gestion d'erreurs | Aucun handler global ; une exception non gérée dépendait du `debug` de FastAPI |
| Erreurs de validation | Handler FastAPI par défaut : le corps 422 recopiait `input` (valeur refusée) et `ctx` |
| Rédaction | `audit_redaction.py` pour les réponses d'audit ; non réutilisée par les logs |
| Logging des migrations | `backend/alembic/env.py` appelait `fileConfig`, qui remplaçait la configuration racine |
| Fuites existantes | `message_processor.py` journalisait `wa_id` en clair ; `email_service.py` en mode console écrit le corps du message (dev uniquement) |

Le plan `docs/PLAN_OBSERVABILITE.md` prévoyait O1–O3 comme priorité haute ; M3 réalise O1–O3 et laisse O4 (métriques) et O5 (alertes) hors périmètre.

## 2. Modifications

| Fichier | Nature |
|---|---|
| `backend/app/core/request_context.py` | **Nouveau.** `ContextVar` request ID, génération UUID, validation `^[A-Za-z0-9._-]{8,64}$` |
| `backend/app/core/logging_setup.py` | **Nouveau.** `JsonFormatter`, `RequestIdFilter`, rédaction, `setup_logging()` idempotent |
| `backend/app/core/observability.py` | **Nouveau.** Middleware ASGI (request ID, log d'accès, 500 générique), handler de validation 422 |
| `backend/app/main.py` | Logging JSON à l'import et au démarrage ; branchement du middleware ; CORS en dernier avec `expose_headers=["X-Request-ID"]` |
| `backend/alembic/env.py` | Ne reconfigure le logging que si la racine n'a aucun handler |
| `backend/app/services/message_processor.py` | `wa_id` masqué dans le log de blocage d'un compte inactif |
| `backend/app/tests/test_observability.py` | **Nouveau.** 15 tests |
| `backend/app/tests/test_phase2_integration.py` | Test de rollback adapté au 500 générique (même intention) |
| `backend/app/tests/test_phase3_task3_conversation_pipeline.py` | Idem |
| `docs/OBSERVABILITE.md` | **Nouveau.** Configuration, format, limites, besoins production |
| `docs/PLAN_FINALISATION_BIZSENSE_AI.md` | M3 marquée `Testé localement`, preuves, journal, prochaine action |

Aucun commit, push, merge, reset ni déploiement.

## 3. Comportement obtenu

- **Request ID** : `X-Request-ID` sur toutes les réponses (y compris 404, 413, 422, 500) ;
  un identifiant entrant valide est conservé, sinon remplacé par un UUID hexadécimal.
- **Logs JSON** : une ligne par événement sur stdout, avec
  `timestamp`, `level`, `service`, `environment`, `logger`, `request_id`, `event`, `message`,
  puis `method`, `route` (template), `status`, `duration_ms` pour les requêtes.
  Les 4xx sont en `WARNING`, les 5xx et exceptions en `ERROR`.
- **Erreurs non gérées** : trace complète côté serveur (rédigée, bornée à 8 000 caractères),
  réponse `500 {"detail": "Internal server error", "request_id": "…"}`, aucune trace au client.
- **Validation** : `422 {"detail": [{"type", "loc", "msg"}], "request_id": "…"}` ;
  `input` et `ctx` ne sont plus renvoyés, donc un mot de passe refusé n'est plus recopié.
- **Rédaction** : clés sensibles (`authorization`, `password`, `token`, `api_key`, `otp`…)
  masquées ; champs de contenu privé/financier (`body`, `payload`, `text`, `message_text`,
  `transcription`, `phone`, `customer_name`, `amount`, `balance`…) remplacés par `[OMITTED]` ;
  motifs `Bearer …`, JWT, numéros et `token=…` masqués dans les messages libres.
- **Migrations** : les logs Alembic passent désormais par le format JSON de l'application.

## 4. Preuves d'exécution

| Commande | Résultat |
|---|---|
| `BIZ_TEST_DB_PATH=/dev/shm/audit_m3f.db .venv/bin/python -m pytest -o addopts='' -q app/tests/test_observability.py` | **15 passed** |
| `… app/tests/test_observability.py app/tests/test_phase15_schema_compatibility.py` | **32 passed** |
| `… app/tests/test_phase2_integration.py::test_db_failure_during_recording_rolls_back app/tests/test_phase3_task3_conversation_pipeline.py::test_recording_failure_does_not_persist_partial_data app/tests/test_observability.py` | **17 passed** |
| `BIZ_TEST_DB_PATH=/dev/shm/audit_full6.db .venv/bin/python -m pytest -o addopts='' -q` | **720 passed, 17 skipped** (référence 705) |
| `PYTHON=… E2E_API_PORT=8013 E2E_WEB_PORT=5182 E2E_DB_PATH=/dev/shm/e2e_biz_m3.db bash e2e/run.sh` | **20/20 parcours réussis** |

Extrait réel (une requête 404 puis une exception non gérée, `X-Request-ID: trace-12345678`) :

```json
{"timestamp":"2026-11-29T23:31:53.266545+00:00","level":"WARNING","service":"bizsense-backend","environment":"development","logger":"bizsense.access","request_id":"trace-12345678","event":"http_request","message":"HTTP request","method":"GET","route":"/api/nope/{id}","status":404,"duration_ms":0.93}
{"timestamp":"2026-11-29T23:31:53.269102+00:00","level":"ERROR","service":"bizsense-backend","environment":"development","logger":"bizsense.access","request_id":"trace-12345678","event":"http_error","message":"Unhandled exception","method":"GET","route":"/__boom_probe","status":500,"duration_ms":1.21,"error_type":"ValueError","exception":"Traceback … [REDACTED_SECRET]"}
```

Réponse client correspondante : `500 {"detail":"Internal server error","request_id":"trace-12345678"}`.

## 5. Tests ajoutés (15)

1. request ID généré, format et unicité ;
2. request ID entrant valide conservé ;
3. identifiants entrants invalides remplacés (5 variantes paramétrées) ;
4. 422 : request ID présent, `input`/`ctx` absents, aucune valeur refusée renvoyée ;
5. exception non gérée : 500 générique, request ID, ni message ni trace au client ;
6. 413 : request ID présent ;
7. log d'accès JSON corrélé, route template, pas d'UUID brut ;
8. trace d'exception rédigée (secret masqué, type conservé) ;
9. secrets, jetons, numéros et contenus privés masqués ;
10. profondeur de structure bornée ;
11. contexte request ID réinitialisé après la requête.

## 6. Contrats API

Aucune route ajoutée, renommée ou retirée. Deux évolutions additives :

- **422** : ajout de `request_id` ; retrait de `input` et `ctx`. Le frontend lit
  `detail[0].msg`, donc les messages restent identiques.
- **500 non géré** : corps JSON stable et corrélé au lieu d'une trace dépendante
  de `DEBUG`. Deux tests qui attendaient la propagation de l'exception ont été
  adaptés ; leurs assertions de non-persistance partielle sont conservées.

## 7. Limites et points non couverts

- **Métriques et alertes (O4/O5)** non implémentées : aucun endpoint d'agrégats,
  aucun seuil automatisé.
- **Pas de traces distribuées** : corrélation limitée au processus.
- **Pas d'identité dans le log d'accès** (`actor_user_id`, `business_id`) : le
  middleware n'a pas accès à l'utilisateur authentifié sans couplage supplémentaire.
- **Montants isolés** : le formateur ne masque pas un nombre nu dans un message
  arbitraire ; la règle reste « ne jamais journaliser de montant ».
- **Mode e-mail console** : journalise le corps du message en développement ;
  interdit en production (`EMAIL_PROVIDER=smtp`).
- **Rétention/rotation** : déléguées à l'hébergeur (stdout), non vérifiées à distance.
- **`on_event("startup")`** déprécié par FastAPI, conservé hors périmètre.
- **Environnement réel non testé** : aucun accès Render/Neon ; la présence des
  lignes JSON dans les logs de production reste à vérifier lors du déploiement.
- **`AUDIT_GLOBAL_BIZSENSE_AI.md`** n'a pas été mis à jour dans cette mission ;
  il conserve la mention « observabilité absente » jusqu'à la prochaine revue.
