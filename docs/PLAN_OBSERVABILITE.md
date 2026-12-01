# Plan d'observabilité — BizSense AI

**Date :** 29 novembre 2026
**Statut :** audit et feuille de route. **Aucun code d'observabilité n'a été ajouté pendant la Mission 6.**

> **Mise à jour (M3, 29/11/2026) :** les lots O1–O3 sont implémentés et testés
> localement. Voir `docs/OBSERVABILITE.md` pour la configuration réelle et
> `docs/RAPPORT_MISSION_3.md` pour les preuves. O4 (métriques) et O5 (alertes)
> restent à faire ; le reste de ce document conserve la feuille de route.
**Contrainte :** architecture légère, sans fournisseur payant ni dépendance lourde, sans journaliser de secrets ni de données financières inutiles.

---

## 1. Objectifs

L'observabilité doit répondre à quatre questions, sans transformer la plateforme en usine à métriques :

1. **Que s'est-il passé pour cette requête ?** — identifiant de corrélation et logs structurés.
2. **Pourquoi une erreur a-t-elle eu lieu ?** — trace serveur reliée à la réponse, sans fuite de détail au client.
3. **Le service peut-il servir du trafic ?** — santé de la base, du schéma et des intégrations.
4. **Le canal WhatsApp et les opérations financières fonctionnent-ils ?** — compteurs et âges des événements, sans lire les messages.

Le MVP doit rester exploitable par une petite équipe. La priorité est donc : **logs corrélés + erreurs traçables + métriques dérivées de la base**. Pas de plateforme APM, pas d'agent à installer, pas de facture supplémentaire.

---

## 2. Audit de l'existant

### 2.1 Ce qui existe déjà

| Élément | État | Commentaire |
|---|---|---|
| Logs applicatifs | Présents | `logging.basicConfig(level=INFO)` dans `backend/app/main.py`, puis `logging.getLogger(__name__)` dans les services. Format texte non structuré. |
| Request ID | Absent | Aucun middleware ni champ de corrélation. Les logs d'une même requête ne peuvent pas être reliés entre eux. |
| Erreurs | Partiellement tracées | Les exceptions sont journalisées à plusieurs endroits, mais sans identifiant commun avec la réponse HTTP. |
| Audit métier | Présent et solide | `AuditLog` append-only, protégé contre UPDATE/DELETE par la migration 0024, avec `sanitize_audit_metadata` pour la lecture. |
| Santé | Présente | `GET /health` (liveness) et `GET /health/ready` (base + schéma + intégrations), sans exposer les secrets. |
| Métriques | Absentes | Quelques compteurs sont calculés à la demande dans les routes d'administration, sans format ni conservation. |
| Suivi WhatsApp | Partiel | `WebhookEvent` conserve le statut et les erreurs ; `Message` conserve le statut et les erreurs. Pas de latence, pas de compteur agrégé, pas de corrélation avec la requête HTTP. |
| Suivi financier | Partiel | Les opérations sensibles sont auditées. Pas de métrique de volume, de latence ou d'échec par type d'opération. |
| Rédaction | Présente | `audit_redaction.py` masque les numéros et les clés sensibles dans les réponses d'audit. Cette politique doit être réutilisée par les logs. |

### 2.2 Risques constatés

- **Diagnostic lent** : sans request ID, une erreur signalée par un utilisateur ne peut pas être retrouvée facilement dans les logs de la plateforme.
- **Fuite de données** : un log applicatif qui ajoute `payload`, `body_text`, un numéro WhatsApp ou un montant crée une donnée financière personnelle dans un système moins protégé que la base.
- **Angles morts** : un webhook WhatsApp peut échouer ou rester bloqué sans qu'aucune alerte ne soit déclenchée.
- **Mesures non comparables** : les compteurs de l'administration sont recalculés à chaque appel, avec des requêtes différentes ; ils ne constituent pas une série temporelle.

---

## 3. Architecture cible légère

```text
Requête HTTP
    │
    ├── RequestContextMiddleware
    │     ├── génère un request_id (UUID)
    │     ├── le stocke dans un ContextVar
    │     ├── l'ajoute à la réponse (X-Request-ID)
    │     └── mesure la durée
    │
    ├── Route / service
    │     └── logs structurés avec request_id
    │
    ├── Gestionnaire d'erreurs
    │     ├── log serveur avec trace
    │     └── réponse générique avec request_id
    │
    └── Sortie stdout
          └── collectée par l'hébergeur (Render), sans agent
```

Les métriques ne nécessitent pas de bibliothèque : elles sont calculées par requêtes SQL sur les tables existantes (`webhook_events`, `messages`, `audit_logs`, `transactions`, `ai_analyses`). Un endpoint interne protégé les expose en JSON. Une exposition Prometheus pourra être ajoutée plus tard si un besoin réel apparaît.

### 3.1 Request ID

- Générer un UUID v4 par requête si l'en-tête `X-Request-ID` est absent.
- Accepter un identifiant entrant seulement s'il respecte `^[A-Za-z0-9._-]{8,64}$` ; sinon le remplacer.
- Ne jamais utiliser le request ID comme secret ni comme autorisation.
- Le retourner dans la réponse `X-Request-ID`.
- Le propager dans les logs, les erreurs et les réponses d'erreur.
- Pour les webhooks Meta, conserver aussi l'identifiant fournisseur (`external_message_id` / clé d'idempotence), qui a une signification métier différente.

### 3.2 Logs structurés

Utiliser le module standard `logging` avec un formateur JSON maison. Aucune dépendance à ajouter.

Champs recommandés :

```json
{
  "timestamp": "2026-11-29T12:34:56.789Z",
  "level": "INFO",
  "service": "bizsense-backend",
  "environment": "production",
  "request_id": "9d0f...",
  "event": "http_request",
  "method": "GET",
  "route": "/api/transactions",
  "status": 200,
  "duration_ms": 42,
  "actor_user_id": "uuid-ou-null",
  "business_id": "uuid-ou-null",
  "error_id": "9d0f..."
}
```

Règles :

- **Ne jamais journaliser** : corps de requête, `body_text`, `transcription_text`, `raw_payload`, en-têtes `Authorization`/cookies, tokens, mots de passe, codes OTP, numéros de téléphone complets, noms de clients, montants détaillés.
- **Utiliser le template de route**, pas l'URL brute : `/api/transactions/{transaction_id}` plutôt que l'identifiant, pour éviter les fuites et la cardinalité.
- `actor_user_id` et `business_id` sont des UUID internes, utiles au diagnostic ; ils ne sont pas des secrets, mais restent optionnels.
- Les logs d'audit métier restent dans `AuditLog` ; les logs techniques ne les remplacent pas.
- Réutiliser `sanitize_audit_metadata` / `redact_sensitive_text` pour toute valeur textuelle issue d'un utilisateur.
- Niveau par défaut : `INFO`. `DEBUG` uniquement en local, jamais en production sans durée limitée.

### 3.3 Erreurs traçables

- Ajouter un gestionnaire global pour les exceptions non gérées.
- Générer un `error_id` égal au `request_id`.
- Journaliser côté serveur : type d'exception, trace, route, statut, `request_id`, sans corps de requête.
- Répondre au client : message générique + `request_id` (ou `error_id`), jamais la trace.
- Conserver les `HTTPException` métier existantes : elles ne doivent pas toutes devenir des erreurs 500.
- Ne pas journaliser deux fois la même exception (middleware + route).

### 3.4 Métriques applicatives

Endpoint proposé : `GET /api/admin/observability/summary`, protégé par un rôle administrateur et limité à une fenêtre de 24 h ou 7 j. Il ne retourne que des agrégats.

| Domaine | Métrique | Source | Sens |
|---|---|---|---|
| HTTP | Requêtes par route/statut | Middleware en mémoire ou table dédiée si besoin | Volume et taux d'erreur |
| HTTP | Latence p50/p95 | Middleware | Réactivité |
| WhatsApp | Webhooks reçus / traités / échoués | `webhook_events.status` | Santé du canal |
| WhatsApp | Webhooks non terminés de plus de 5 min | `webhook_events` | Blocages |
| WhatsApp | Messages en échec | `messages.status` | Qualité de traitement |
| Finances | Opérations créées / corrigées / annulées par jour | `transactions`, `audit_logs` | Volume, sans montants |
| Finances | Clôtures avec écart | `daily_account_closes` | Qualité du rapprochement, agrégat |
| IA | Analyses demandées / échouées | `ai_analyses` | Coût et disponibilité |
| Auth | Connexions échouées / verrouillages | journaux ou compteurs | Sécurité |

Les montants, soldes, numéros et textes ne doivent pas devenir des labels de métriques. Les métriques financières se limitent à des **comptages**.

### 3.5 Suivi WhatsApp

Le suivi doit distinguer quatre étapes :

1. **Réception** : webhook accepté, signature vérifiée, doublon détecté.
2. **Traitement** : message extrait, confirmation créée, opération enregistrée.
3. **Réponse** : envoi accepté par Meta, échec, temporisation.
4. **Reprise** : événement resté non terminé, rejoué au démarrage.

Les compteurs sont dérivés de `WebhookEvent` et `Message`. L'identifiant de corrélation technique est le `request_id` du webhook ; l'identifiant métier reste `external_message_id`. Aucun contenu de message n'est logué.

### 3.6 Suivi des opérations financières

- Compter les créations, corrections et annulations par type, sans montant.
- Compter les clôtures et les écarts non nuls, sans détail nominatif.
- Relier chaque opération à son `AuditLog` et à son `request_id`.
- Alerter sur une augmentation anormale des annulations ou des échecs de confirmation.
- Ne jamais journaliser un solde, un montant ou un nom de client dans les logs techniques.

---

## 4. Politique de données et sécurité

- Les logs techniques sont conservés par l'hébergeur (stdout), avec une durée courte (7 à 30 jours selon l'offre). L'audit métier reste en base, avec sa propre politique.
- Aucun export de logs vers un fournisseur tiers sans décision explicite.
- Aucun secret, token, mot de passe, code OTP ou en-tête d'autorisation dans les logs.
- Les numéros WhatsApp sont masqués dans les réponses d'audit ; ils ne doivent pas apparaître en clair dans les logs.
- Les erreurs de validation ne doivent pas recopier la valeur refusée si elle peut être sensible.
- L'accès au résumé de métriques est réservé aux administrateurs ; l'endpoint n'est pas public.
- Les tests d'observabilité doivent vérifier l'absence de fuite, pas seulement la présence du champ.

---

## 5. Feuille de route

| Lot | Contenu | Priorité | Effort indicatif | Critère d'acceptation |
|---|---|---|---|---|
| O1 | Middleware request ID + formateur JSON + `X-Request-ID` | Haute | 0,5–1 j | Deux requêtes ont des IDs distincts ; le même ID apparaît dans tous les logs de la requête ; test de validation d'un ID entrant malformé. |
| O2 | Logs d'accès et gestionnaire d'erreurs global | Haute | 0,5–1 j | Une exception contrôlée ne produit pas de trace client ; une exception inattendue produit un `error_id` retrouvable côté serveur ; pas de double log. |
| O3 | Rédaction centralisée des logs | Haute | 0,5 j | Tests avec token, téléphone, montant, texte de message : aucune valeur sensible dans la sortie. |
| O4 | Endpoint interne de métriques DB | Moyenne | 1 j | Résumé 24 h/7 j disponible pour un admin, refusé pour un marchand, sans montant ni donnée nominative. |
| O5 | Alertes simples | Moyenne | 0,5–1 j | Seuils : webhooks bloqués > 5 min, taux d'échec messages > 10 %, erreurs 5xx > 1 % sur 15 min. Diffusion par le canal d'exploitation existant, sans nouveau fournisseur payant. |
| O6 | Traces distribuées / Prometheus | Basse | À décider | Uniquement si un besoin de diagnostic inter-services ou de dashboards temps réel apparaît. Sinon, ne pas ajouter. |

### Ordre recommandé

1. **O1 + O2 + O3** : gain immédiat pour le diagnostic et la sécurité, sans dépendance.
2. **O4** : rend visible l'état WhatsApp et financier sans nouvelle infrastructure.
3. **O5** : automatise ce qui est déjà mesuré.
4. **O6** : optionnel, hors périmètre MVP.

---

## 6. Tests à prévoir pour l'implémentation

- `test_request_id_is_generated_and_returned` : présence, format, unicité.
- `test_invalid_incoming_request_id_is_replaced` : pas d'injection de valeur arbitraire.
- `test_request_id_is_present_in_error_response_and_logs` : corrélation réponse/log.
- `test_structured_logs_do_not_contain_secrets` : token, OTP, téléphone, montant, corps de message.
- `test_unhandled_exception_returns_generic_error_with_id` : pas de trace client.
- `test_metrics_endpoint_requires_admin_role` : 401/403 pour un marchand.
- `test_metrics_are_aggregates_only` : aucune clé nominative ou financière.
- `test_webhook_stuck_threshold` : un événement ancien est compté comme bloqué.

---

## 7. Ce qui n'est pas fait dans la Mission 6

- Aucun middleware, aucun formateur JSON, aucun endpoint de métriques n'a été ajouté.
- Aucune dépendance d'observabilité n'a été installée.
- Aucun fournisseur payant n'a été contacté ou configuré.
- Les logs existants restent en format texte.
- La présente feuille de route est une proposition à valider avant implémentation.

---

## 8. Décision recommandée

Commencer par **O1–O3** uniquement. Ils couvrent le besoin principal (retrouver une erreur et corréler les logs) avec le module standard Python, sans modifier les contrats API ni ajouter de service externe. Les métriques DB et les alertes peuvent suivre une fois le canal WhatsApp réellement exploité en production.
