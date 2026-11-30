# Observabilité — BizSense AI

**Statut :** O1–O3 implémentés et testés localement (M3, 29/11/2026).
**Périmètre :** backend FastAPI. Aucune dépendance ajoutée, aucun fournisseur externe.

---

## 1. Ce qui est en place

| Élément | Emplacement | Comportement |
|---|---|---|
| Request ID | `backend/app/core/request_context.py` | `uuid4().hex` par requête, ou en-tête entrant valide ; stocké dans un `ContextVar` |
| En-tête de réponse | Middleware | `X-Request-ID` sur toutes les réponses, exposé au frontend via CORS |
| Logs JSON | `backend/app/core/logging_setup.py` | Un objet JSON par ligne sur stdout |
| Log d'accès | `backend/app/core/observability.py` | `event=http_request` avec méthode, template de route, statut, durée, request ID |
| Erreurs non gérées | `backend/app/core/observability.py` | Trace serveur + réponse générique 500 avec request ID |
| Erreurs de validation | `backend/app/core/observability.py` | 422 sans `input` ni `ctx` (la valeur refusée n'est plus renvoyée), avec request ID |
| Rédaction | `backend/app/core/logging_setup.py` | Secrets, jetons, numéros et contenus privés masqués avant écriture |

### 1.1 Format d'une ligne de log

```json
{"timestamp":"2026-11-29T23:31:53.266545+00:00","level":"WARNING","service":"bizsense-backend","environment":"development","logger":"bizsense.access","request_id":"trace-12345678","event":"http_request","message":"HTTP request","method":"GET","route":"/api/nope/{id}","status":404,"duration_ms":0.93}
```

Champs : `timestamp` (UTC ISO 8601), `level`, `service`, `environment`, `logger`,
`request_id`, `event`, `message`, puis les champs propres à l'événement.

Niveaux : `INFO` pour une requête réussie, `WARNING` pour 4xx,
`ERROR` pour 5xx et exceptions non gérées.

### 1.2 Request ID

- En-tête accepté : `X-Request-ID`, format `^[A-Za-z0-9._-]{8,64}$`.
- Un en-tête absent ou invalide est remplacé par un UUID (aucune valeur arbitraire
  n'est recopiée dans les logs ni dans la réponse).
- Le request ID n'est ni un secret, ni un mécanisme d'autorisation.
- Pour WhatsApp, l'identifiant métier (`external_message_id`, clé d'idempotence)
  reste distinct du request ID technique.

### 1.3 Erreurs

- `HTTPException` métier : comportement inchangé, corps inchangé ; le request ID
  est disponible dans l'en-tête.
- Exception non gérée : réponse `{"detail": "Internal server error", "request_id": "..."}`
  en 500, trace complète côté serveur uniquement, jamais renvoyée au client.
- Validation : 422 `{"detail": [{"type", "loc", "msg"}], "request_id": "..."}`.
  Les champs `input` et `ctx` sont retirés : un mot de passe ou un jeton refusé
  n'est plus recopié dans la réponse.

### 1.4 Rédaction

Avant écriture, le formateur :

- masque les clés sensibles (`authorization`, `cookie`, `password`, `secret`,
  `token`, `api_key`, `otp`, `verification_code`, `credential`…) ;
- supprime les champs de contenu privé ou financier (`body`, `payload`, `text`,
  `message_text`, `transcription`, `phone`, `customer_name`, `amount`, `balance`…) ;
- masque dans les messages libres les `Bearer …`, JWT, numéros de téléphone
  et motifs `token=…` / `password=…` ;
- applique la même rédaction à la trace d'exception (bornée à 8 000 caractères) ;
- borne la profondeur et la taille des structures journalisées.

## 2. Configuration

Aucune variable d'environnement nouvelle. Le service et l'environnement sont lus
depuis `APP_NAME` et `APP_ENV`. `setup_logging()` est appelé à l'import puis
réappliqué au démarrage (`force=True`) pour survivre à la configuration de
logging d'uvicorn.

`backend/alembic/env.py` ne reconfigure le logging que si aucun handler n'existe :
les migrations lancées au démarrage ne remplacent plus le format JSON.

## 3. Tests

`backend/app/tests/test_observability.py` (15 tests) :

- request ID généré, unique, format hexadécimal ;
- request ID entrant valide conservé ; valeurs invalides (trop courtes, espaces,
  chemin, balise, 200 caractères) remplacées ;
- 422 : request ID présent, `input`/`ctx` absents, aucune valeur refusée renvoyée ;
- exception non gérée : 500 générique, request ID, ni message ni trace au client ;
- log d'accès JSON corrélé, template de route (`/api/unknown/{id}`), pas d'UUID brut ;
- 413 (corps trop volumineux) : request ID présent ;
- rédaction des secrets, jetons, numéros et contenus privés, y compris dans la trace ;
- contexte request ID réinitialisé après la requête.

Deux tests existants ont été adaptés : ils attendaient la propagation d'une
`RuntimeError` au client ; ils vérifient désormais un 500 générique corrélé et
l'absence de données partielles en base (même intention, contrat mis à jour).

## 4. Limites connues

- **Pas de métriques** (O4/O5) : aucun endpoint d'agrégats, aucune alerte. Les
  compteurs restent calculés à la demande dans l'administration.
- **Pas de traces distribuées** : la corrélation s'arrête aux logs du processus.
- **Pas d'acteur dans le log d'accès** : `actor_user_id`/`business_id` ne sont pas
  ajoutés, faute de dépendance propre dans le middleware. Les logs métier et
  `AuditLog` restent la source pour l'identité.
- **Montants** : le formateur ne masque pas un nombre isolé dans un message
  arbitraire ; la politique repose sur la règle « ne jamais journaliser de
  montant » et sur la suppression des champs `amount`/`balance`. Tout nouveau
  log doit être relu sous cet angle.
- **Mode e-mail console** (`EMAIL_PROVIDER=console`) : développement uniquement ;
  il journalise le corps du message, y compris le lien de vérification. Le
  formateur masque les motifs `token=…`, mais ce mode ne doit jamais être actif
  en production (`EMAIL_PROVIDER=smtp`).
- **Rotation et rétention** : assurées par l'hébergeur (stdout). Aucune rotation
  locale, aucun export vers un tiers.
- **`app.on_event("startup")`** est déprécié par FastAPI mais conservé : le
  remplacer par un `lifespan` est hors périmètre de M3.

## 5. Besoins pour la production

1. Vérifier sur Render que les lignes JSON apparaissent bien dans les logs du
   service (aucun agent à installer).
2. Définir la rétention des logs de l'offre (7 à 30 jours) et l'accès restreint.
3. Prévoir O4 (résumé d'agrégats protégé admin) et O5 (seuils d'alerte :
   webhooks bloqués > 5 min, taux d'échec > 10 %, 5xx > 1 % sur 15 min).
4. Ne jamais activer `DEBUG` ni `EMAIL_PROVIDER=console` en production.
