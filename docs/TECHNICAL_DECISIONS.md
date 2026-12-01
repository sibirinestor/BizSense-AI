# Journal des décisions techniques - BizSense AI

> Chaque entrée indique le **statut** : *Décidé* (appliqué dans le code), *Proposé* (recommandation
> non validée), *Ouvert* (nécessite un arbitrage). Aucune proposition n'est présentée comme une
> décision validée.

## D1 - Le moteur financier déterministe est la seule source de vérité

**Statut : Décidé.**

Le LLM comprend et explique ; il ne calcule ni ne persiste aucun montant. Toute opération issue de
l'IA devient une proposition validée par les services financiers, puis confirmée explicitement.

**Conséquences :** les soldes, totaux et écarts sont calculés en Python/SQL ; une réponse IA ne peut
jamais contredire un fait financier ; les tests financiers priment sur les tests conversationnels.

## D2 - La réponse textuelle est canonique, la voix est facultative

**Statut : Décidé.**

Toute réponse existe en texte. Le TTS et les réponses vocales sont hors périmètre actuel ; aucune
voix simulée ne doit masquer une indisponibilité.

## D3 - Confirmation explicite et idempotence

**Statut : Décidé.**

Un aperçu (`PendingConfirmation`) précise l'opération, son montant et son moyen de paiement. La
confirmation est liée à cet aperçu, expire après un délai configurable et ne peut être rejouée.
Chaque écriture porte une clé d'idempotence et une trace d'audit.

## D4 - Un seul fournisseur d'accès IA : RodiumAI

**Statut : Décidé (fournisseur d'accès). Identifiants par capacité : à confirmer.**

RodiumAI est le point d'accès unique aux modèles. Trois notions restent distinctes : fournisseur
d'accès, éditeur du modèle, identifiant exact du catalogue. Aucun fournisseur direct (OpenAI,
Anthropic, Google, Mistral) n'est activé sans décision explicite.

**Conséquence :** le catalogue `registry.py` ne contient que des identifiants vérifiés ; les alias
(`rodiumai/smart`, `rodium/*`) sont interdits.

## D5 - Liste blanche obligatoire, échec fermé

**Statut : Décidé (correction C1).**

Un appel n'est autorisé que si le modèle est **vérifié** et si la paire `provider_access:model`
figure dans `AI_GATEWAY_ALLOWED_MODELS`. Une variable absente, vide ou mal formée refuse l'appel
avant tout réseau. `resolve_model()` renvoie `None` sans allowlist.

**Pourquoi :** une variable oubliée ne doit jamais réactiver silencieusement un modèle non validé.

## D6 - AI Gateway unique, sans retry après timeout

**Statut : Décidé.**

Tous les appels IA passent par `execute_http_call`. Un seul appel HTTP par requête, avec un timeout
par fonctionnalité. Un timeout produit `unknown_after_call` : le fournisseur a pu accepter la
requête, donc aucune reprise automatique n'est ajoutée.

## D7 - Sessions comptables indépendantes de la transaction métier

**Statut : Décidé (correction C3).**

Les réservations de quota et l'enregistrement d'usage sont commités dans des sessions courtes
séparées, avant et après l'appel réseau. Une réservation incomplète est libérée ; une consommation
déjà réalisée survit à un rollback métier.

**Limite connue :** avec SQLite fichier, une session d'écriture peut rencontrer le verrou d'une
transaction métier ouverte. PostgreSQL est la cible de production.

## D8 - Quotas mensuels reportés, jamais effacés

**Statut : Décidé (correction C8).**

Le quota est mensuel par commerce et par fonctionnalité, avec un quota global
`feature="__all__"`. Le changement de mois crée une nouvelle période ; l'historique des périodes
précédentes reste en base et la limite configurée est reportée (`_carried_limit()`). Les réservations
sont atomiques et les appels concurrents sont sérialisés par la base.

**Ouvert :** les valeurs numériques des limites, les paliers d'alerte et le TTL de réservation
restent à fixer par le Product Lead et le Super Admin.

## D9 - Coût : estimé, réel ou indisponible ; aucun tarif inventé

**Statut : Décidé (corrections C2/C3).**

- Tokens d'entrée, de sortie, total et cache sont lus dans les formats OpenAI et Anthropic.
- Une mesure rapportée n'est jamais écrasée par une estimation heuristique.
- Le coût est `estimated` si un tarif versionné existe, `actual` si le fournisseur le déclare,
  sinon `unavailable`.
- Aucune grille de prix n'est chargée par défaut ; le Super Admin publie des tarifs versionnés.

**Ouvert :** la source fiable de facturation qui alimentera `actual_cost`.

## D10 - Séparation des secrets

**Statut : Décidé.**

Les secrets (Meta, SMTP, RodiumAI, clés privées) restent côté serveur, dans des variables
d'environnement `sync: false` ou générées. Le frontend ne contient aucune clé. `.env` n'est jamais
versionné ; seuls les `.env.example` fictifs le sont. Aucun secret n'apparaît dans les logs, les
erreurs IA ou les rapports.

## D11 - Sessions web en cookie `HttpOnly` + CSRF

**Statut : Décidé.**

En navigateur, la session vit dans un cookie `HttpOnly` ; aucun jeton lisible par JavaScript. Les
requêtes mutantes portent un jeton CSRF. En production, `Secure` et `SameSite` doivent être
configurés avec des origines explicites.

## D12 - Langues : français prioritaire, anglais partiel, éwé et mina indisponibles

**Statut : Décidé (périmètre).**

- `fr` : langue prioritaire, parcours complet.
- `en` : commandes, aide et consultations en lecture seule ; écritures non validées.
- `ewe` et `mina` : préférence enregistrée et réponse honnête, aucune compréhension financière.

Éwé et mina sont deux langues distinctes et ne sont jamais fusionnées. Aucune appellation supprimée
n'est réintroduite.

## D13 - WhatsApp : webhook signé, déduplication en base, verrou local

**Statut : Décidé pour le MVP mono-instance. Multi-instance : Proposé.**

Le webhook vérifie la signature HMAC, filtre le `phone_number_id` et revendique chaque message en
base avant traitement. Un verrou `asyncio` sérialise les messages d'un même expéditeur **dans le
processus**.

**Proposition non validée :** ajouter un verrou partagé (Redis ou verrou en base) avant tout
déploiement multi-instance. Aucune infrastructure n'a été ajoutée sans besoin démontré.

## D14 - Migrations additives et tête unique

**Statut : Décidé (corrections C10-C12).**

- Ne jamais réécrire une migration appliquée.
- La révision `0001` utilise `create_all` comme snapshot historique ; elle est conservée et
  documentée, pas remplacée.
- Les révisions suivantes sont défensives (`has_table`, `batch_alter_table`) pour les bases
  partiellement migrées et SQLite.
- La CI lit la tête dynamiquement (`alembic heads`) au lieu d'une révision codée en dur.
- `test_migrations_chain.py` couvre installation neuve, upgrade `0027→0028`, conservation des
  données et downgrade/re-upgrade.
- En production, migration unique par `preDeployCommand`, jamais par plusieurs instances.

## D15 - Pagination bornée, contrats de liste préservés

**Statut : Décidé (correction C13).**

Les listes transactions, ventes, conversations, clients et produits acceptent `limit` (1-500,
défaut 200) et `offset`. Les réponses restent des listes JSON pour ne pas casser les clients
existants. Un détail de conversation limite les messages à 500.

**Conséquence produit :** l'interface web charge la première page ; la pagination visible reste à
faire. La recherche client est serveur (`search`) pour éviter les doublons au-delà de la page.

## D16 - Erreurs API normalisées côté frontend

**Statut : Décidé (unification ciblée).**

`apiClient.js` transforme toute réponse en `ApiError` (`status`, `isNetwork`, `isUnauthorized`,
message français). Les écrans consomment cette forme unique ; aucun écran ne lit
`response.data.detail` directement.

## D17 - Pas de nouvelle infrastructure sans besoin démontré

**Statut : Décidé.**

Pas de Redis, de file de messages ni de cache distribué introduits pendant la consolidation. Les
limites qui en dépendent (verrou WhatsApp inter-instances, cache de réglages) sont documentées comme
telles plutôt que masquées.

## Questions ouvertes

| # | Question | Responsable attendu |
|---|---|---|
| 1 | Quelles limites de quota par fonctionnalité et quel quota global ? | Product Lead + Super Admin |
| 2 | Quelle grille tarifaire versionnée publier, à quelle date d'effet ? | Product Lead |
| 3 | Quelle source de coût réel (`actual_cost`) est fiable ? | AI Tech Lead |
| 4 | Le déploiement sera-t-il multi-instance ? Si oui, quel verrou partagé ? | AI Tech Lead + coordination |
| 5 | Quelles écritures en anglais sont acceptables pour le MVP ? | Product Lead |
| 6 | Faut-il enregistrer les secondes audio dans la table d'usage ? | AI Tech Lead |
| 7 | Quels identifiants de modèles sont validés pour chaque capacité ? | AI Tech Lead |

Aucune de ces questions n'est tranchée par le présent document.
