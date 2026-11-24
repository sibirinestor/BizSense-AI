# BizSense AI — Statut des intégrations

**Date :** 2026-11-24  
**Règle :** aucun statut n'est rempli par supposition. « Test réel » signifie un appel au
fournisseur avec de vrais identifiants. Les tests avec transport simulé sont indiqués comme tels.
Les preuves de cette session sont résumées ci-dessous ; `docs/FINAL_VALIDATION_REPORT.md`
contient une validation antérieure.

| Intégration | Code présent | Configuration | Test réel | Statut |
| --- | --- | --- | --- | --- |
| WhatsApp Cloud API | Oui : client Graph, webhook, signature HMAC, texte, audio, déduplication, filtrage du `phone_number_id` configuré, routage par `(wa_id, phone_number_id)`. | Non : `WHATSAPP_PROVIDER=simulated` par défaut ; jetons Meta absents. | Non : webhook testé avec signature et transport simulés ; aucun message Meta réel. | **Prêt à configurer, non validé en réel.** |
| RodiumAI | Oui : provider OpenAI-compatible, JSON mode, validation stricte, idempotence, UI **et réponse conversationnelle en lecture seule sur la dernière clôture**. | Non : `FINANCIAL_ANALYSIS_PROVIDER=none` ; clé et modèle absents. | Non : transports httpx simulés ; provider conversationnel injecté uniquement dans les tests. | **Branché au chat, non validé en réel.** |
| Transcription | Oui : client OpenAI `/audio/transcriptions`, transport simulé, plafonds format/taille/durée, média Meta, MIME avec codec, premier vocal traité après l'accueil. | Non : `TRANSCRIPTION_PROVIDER=none` ; clé absente. | Non : requêtes multipart et erreurs testées avec `httpx.MockTransport` ; aucun audio réel. | **Prêt à configurer, non validé en réel.** |
| E-mail transactionnel | Oui : `app/services/email_service.py`, SMTP et mode console, vérification + reset. | Partielle : serveur SMTP local de validation ; aucun fournisseur externe. | Oui pour SMTP local : messages réellement livrés et utilisés. Non pour un fournisseur externe. | **Fonctionnel localement ; fournisseur externe à configurer.** |
| PostgreSQL | Oui : SQLAlchemy, migrations Alembic, compose. | Oui en validation : PostgreSQL 16 éphémère sur `127.0.0.1:5436`. | Oui : 8 migrations, downgrade/upgrade, parcours API complet. | **Validé en conditions locales.** |
| Livraison SMS | Non. | Non. | Non. | **Absent — non requis si l'e-mail suffit.** |
| Sauvegarde/restauration | Non. | Non. | Non. | **Absent — bloquant pilote.** |
| Envoi planifié du résumé WhatsApp | Non : résumé calculé et affiché, aucun scheduler. | Non. | Non. | **Absent — hors MVP actuel.** |

## 0. Corrections de préparation du 24/11/2026

- **MIME audio Meta** : `audio/ogg; codecs=opus` est normalisé en `audio/ogg` avant validation et
  avant l'appel de transcription. Sans cela, un vocal Meta réel était refusé comme format inconnu.
- **Numéro Business** : le webhook ignore désormais tout message dont le `phone_number_id` ne
  correspond pas à `WHATSAPP_PHONE_NUMBER_ID`. Il ne répond pas depuis un autre numéro et ne
  rattache pas le message au mauvais commerce.
- **Transcription OpenAI** : le nom de fichier reçoit une extension (`media-123` → `media-123.ogg`),
  le client accepte un transport injecté pour les tests, et les timeouts, statuts HTTP, JSON
  invalides et textes non-string sont convertis en erreurs contrôlées.
- **Clé de transcription absente** : `TRANSCRIPTION_PROVIDER=openai` sans clé ne provoque plus un
  `500` sur chaque webhook. Le pipeline répond que la transcription est indisponible et n'écrit
  aucune opération.
- **Démarrage production** : le backend refuse de démarrer si Rodium est sélectionné sans clé ou
  modèle, ou si OpenAI est sélectionné sans clé de transcription.
- La confirmation avant écriture et les calculs financiers backend sont inchangés.

## 1. Configuration exacte

### WhatsApp Cloud API

```dotenv
WHATSAPP_PROVIDER=cloud
WHATSAPP_VERIFY_TOKEN=<secret aléatoire>
WHATSAPP_ACCESS_TOKEN=<token Meta>
WHATSAPP_PHONE_NUMBER_ID=<id du numéro>
WHATSAPP_APP_SECRET=<secret de l'app Meta>
WHATSAPP_API_VERSION=v21.0
WHATSAPP_GRAPH_BASE_URL=https://graph.facebook.com
```

Procédure de recette Meta :

1. Créer une app Meta Business, ajouter un numéro WhatsApp Business et récupérer son
   `phone_number_id` (pas le numéro affiché).
2. Déployer le backend derrière une URL HTTPS publique terminée par `/webhooks/whatsapp`.
   Meta doit pouvoir appeler `GET` et `POST` sur cette URL.
3. Renseigner les variables ci-dessus, puis redémarrer le backend. Vérifier
   `GET /api/whatsapp/status` : `cloud_configured` doit être `true` et aucun secret ne doit
   apparaître dans la réponse.
4. Dans Meta, vérifier le webhook avec `WHATSAPP_VERIFY_TOKEN`, puis s'abonner au champ
   `messages`. Le `GET /webhooks/whatsapp?hub.mode=subscribe...` doit renvoyer le challenge.
5. Envoyer « Bonjour » depuis un vrai numéro : un seul accueil doit être envoyé.
6. Envoyer « J'ai vendu 10 000 en cash » : le bot doit répondre par un aperçu et aucune
   transaction ne doit apparaître dans le dashboard avant la confirmation.
7. Répondre « 1 » : la transaction doit apparaître dans le dashboard, avec le bon montant.
8. Envoyer un vocal français : le webhook télécharge le média, transcrit, affiche l'aperçu et
   attend la confirmation. Vérifier qu'aucune écriture n'a lieu avant « 1 ».
9. Rejouer le même événement Meta (retry) : aucune réponse ni transaction en double.
10. Envoyer une image : réponse explicite indiquant que seuls texte et vocaux sont traités.
11. Vérifier les logs : aucun jeton, secret, corps de réponse fournisseur ou contenu de message
    ne doit y apparaître.

Points de vigilance :

- Le webhook traite les messages de façon synchrone. Meta attend un acquittement rapide ; un
  appel de transcription ou d'IA lent peut provoquer un retry. La déduplication protège des
  doublons, mais une file de traitement est recommandée avant une charge réelle.
- Le filtre `phone_number_id` est volontaire : un webhook partagé entre plusieurs numéros ne
  traite que le numéro configuré.
- Le téléchargement audio est limité par `TRANSCRIPTION_MAX_BYTES` ; la durée réelle n'est pas
  toujours fournie par Meta, donc le plafond de durée reste une protection partielle.

### RodiumAI

```dotenv
FINANCIAL_ANALYSIS_PROVIDER=rodium
RODIUM_API_KEY=<clé>
RODIUM_MODEL=<modèle exact disponible>
RODIUM_API_URL=https://api.rodiumai.io/v1
RODIUM_JSON_MODE=true
RODIUM_TOKEN_PARAMETER=max_tokens
RODIUM_MAX_OUTPUT_TOKENS=1200
RODIUM_TIMEOUT_SECONDS=30
```

Le endpoint appelé est `POST {RODIUM_API_URL}/chat/completions`. Le modèle n'est pas supposé :
il doit être fourni. Vérifier aussi `RODIUM_TOKEN_PARAMETER` et `RODIUM_JSON_MODE` selon le modèle.

Recette Rodium :

1. Créer une clôture avec un écart dans le Web, puis lancer une analyse depuis l'écran Analyses.
2. Vérifier que les faits reprennent uniquement des références du snapshot et que les montants
   correspondent exactement aux valeurs backend.
3. Depuis WhatsApp, demander « Comment se porte mon commerce ? » : la réponse doit contenir
   l'analyse de la dernière clôture, les faits, les hypothèses séparées et la mention que les
   montants sont calculés par le backend.
4. Provoquer une clé invalide ou un modèle inexistant : le chat doit répondre que l'analyse est
   indisponible, sans inventer de chiffre ni exposer la clé.

### Transcription

```dotenv
TRANSCRIPTION_PROVIDER=openai
TRANSCRIPTION_API_KEY=<clé>
TRANSCRIPTION_API_URL=https://api.openai.com/v1/audio/transcriptions
TRANSCRIPTION_MODEL=gpt-4o-mini-transcribe
TRANSCRIPTION_MAX_BYTES=10485760
TRANSCRIPTION_MAX_DURATION_SECONDS=300
```

Tout service compatible `POST /audio/transcriptions` (multipart) peut être utilisé. Le client
actuel envoie le modèle, la langue `fr` et un fichier portant une extension cohérente avec le MIME.

Recette transcription :

1. Configurer `TRANSCRIPTION_PROVIDER=openai`, la clé et le modèle, puis redémarrer.
2. Vérifier `GET /api/whatsapp/status` : `transcription_provider=openai` et
   `transcription_enabled=true`.
3. Envoyer un vocal français clair (« J'ai vendu 5 000 cash ») : l'aperçu doit être affiché et
   aucune transaction ne doit être créée avant confirmation.
4. Envoyer un vocal ambigu ou vide : le bot doit demander une précision ou demander de réécrire,
   sans écriture.
5. Provoquer une erreur fournisseur (clé invalide, timeout) : le bot doit répondre que la
   transcription a échoué, sans opération enregistrée.
6. Pour Google Speech-to-Text, ajouter un provider respectant `AudioTranscriptionProvider` et
   l'activer dans `get_transcription_provider` ; le parcours métier et la confirmation ne changent
   pas.

Langues : le français est la langue envoyée comme indice. **Mina et Éwé ne sont pas validés** :
OpenAI ne fournit pas de score de confiance dans cette réponse, et aucun audio réel n'a été testé.
Une transcription incertaine passe tout de même par l'extraction, les questions de clarification
et l'aperçu ; aucune opération n'est écrite sans confirmation explicite.

### E-mail

```dotenv
EMAIL_PROVIDER=smtp
SMTP_HOST=<hôte SMTP>
SMTP_PORT=587
SMTP_USERNAME=<utilisateur>
SMTP_PASSWORD=<mot de passe>
SMTP_FROM=BizSense AI <no-reply@votre-domaine>
SMTP_STARTTLS=true
SMTP_SSL=false
SMTP_TIMEOUT_SECONDS=10
FRONTEND_APP_URL=https://app.votre-domaine
VERIFICATION_TOKEN_TTL_HOURS=24
PASSWORD_RESET_TOKEN_TTL_MINUTES=30
```

- `EMAIL_PROVIDER=console` journalise le message et ne l'envoie pas : développement uniquement.
- En `APP_ENV=production`, le backend refuse de démarrer si `EMAIL_PROVIDER` n'est pas `smtp`
  ou si `SMTP_HOST`/`SMTP_FROM` manquent.
- Configurer un vrai SMTP et vérifier SPF/DKIM avant ouverture publique.
- Un échec d'envoi est journalisé sans exposer de secret ; il ne révèle pas l'existence du compte.
- `FRONTEND_APP_URL` construit les liens `?verify_token=` et `?reset_token=`.

### PostgreSQL

```dotenv
DATABASE_URL=postgresql+psycopg://user:password@host:5432/bizsense
```

Validation effectuée :

```bash
DATABASE_URL=postgresql+psycopg://bizsense:bizsense@127.0.0.1:5436/bizsense \
  .venv/bin/alembic upgrade head
# 0008_p0_ai_analyses (head)

DATABASE_URL=postgresql+psycopg://bizsense:bizsense@127.0.0.1:5436/bizsense \
  .venv/bin/alembic downgrade base
# succès

DATABASE_URL=postgresql+psycopg://bizsense:bizsense@127.0.0.1:5436/bizsense \
  .venv/bin/alembic upgrade head
# succès
```

La suite automatisée complète (356 tests au 24/11/2026) reste exécutée sur SQLite pour l'isolation. Le scénario
métier complet et les migrations ont été exécutés sur PostgreSQL 16.

## 2. Corrections d'infrastructure nécessaires

- `alembic/env.py` élargit `alembic_version.version_num` à 128 caractères avant migration : les
  identifiants de révision dépassent la limite Alembic par défaut de 32.
- Les rollbacks de `0001`, `0003` et `0006` ont été corrigés pour PostgreSQL : la suppression
  explicite d'une FK déjà supprimée avec sa colonne faisait échouer le downgrade.

## 3. Preuves et limites de validation

- Tests automatisés : **356 tests backend** au 24/11/2026, dont les webhooks WhatsApp, la
  transcription simulée, les erreurs fournisseur et le client OpenAI avec transport simulé.
- Tests frontend : **36 tests**, build Vite réussi (61 modules).
- Aucun appel réel à Meta, RodiumAI ou OpenAI n'a été effectué : les clés ne sont pas disponibles.
  Les statuts ci-dessus ne doivent pas être lus comme une validation en production.
- Le webhook est synchrone ; la file de traitement et le test de concurrence multi-instance
  restent à faire.

## 4. Limites de sécurité signalées

- L'association automatique d'un numéro WhatsApp à un compte Web existant n'est **pas** faite :
  un premier contact crée un espace distinct. Une liaison par code à usage unique reste nécessaire.
- L'identité WhatsApp est désormais recherchée par `(wa_id, phone_number_id)` ; un même numéro
  utilisé sur deux numéros Meta ne provoque plus `MultipleResultsFound`. Il réutilise toutefois
  le propriétaire existant, faute de procédure d'appairage multi-commerce.
- Une déclaration de solde envoyée au chat n'est **pas** enregistrée : elle est orientée vers
  l'écran Rapprochement. Elle ne peut plus devenir une dépense.
- Les webhooks refusent toute requête sans signature valide ; sans `WHATSAPP_APP_SECRET`, le
  webhook répond `503` plutôt que de traiter en aveugle.
- Aucun secret n'est renvoyé par `/api/whatsapp/status`.
- Les réponses de renvoi de vérification et de mot de passe oublié sont génériques.
- L'inscription d'un e-mail existant renvoie encore `409` : énumération possible à l'inscription.
- Rate limiting en mémoire uniquement ; Redis requis avant plusieurs workers.
- Jetons stockés en `localStorage` ; cookies `httpOnly` recommandés en production.
