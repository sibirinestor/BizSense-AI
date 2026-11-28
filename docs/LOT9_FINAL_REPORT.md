# LOT9 — Rapport final de finalisation du MVP

**Date** : 27 novembre 2026
**Base de travail** : `integration/pre-pilot-lot8` @ `d73a33a`
**Branche de finalisation** : `finalization/mvp-demo`
**Budget engagé** : **0 FCFA** (aucun abonnement, aucun paiement, aucun déploiement)

> Aucun push, aucun merge, aucun déploiement, aucune donnée réelle modifiée.
> Les seules bases touchées sont des bases jetables locales.

---

## 1. État final du projet

Le MVP est **fonctionnel, testé et démontrable**. Le travail de ce lot a porté sur trois
choses, dans cet ordre : rendre l'inscription/connexion utilisable par un commerçant qui
n'a qu'un téléphone, fermer les failles repérées par l'audit, et rendre la sauvegarde et la
démonstration réellement exécutables.

Ce qui a changé par rapport à `d73a33a` :

| Domaine | Avant | Après |
| --- | --- | --- |
| Inscription | e-mail + mot de passe obligatoires | numéro WhatsApp + code, **sans e-mail ni mot de passe** ; e-mail reste possible |
| Connexion | e-mail + mot de passe | **numéro + code à usage unique** (6 chiffres, 10 min, 5 essais), e-mail conservé |
| Consentement | non enregistré | case obligatoire, `consent_accepted_at` + version en base |
| Commerce | nom | + secteur d'activité, ville |
| Changement d'e-mail | impossible | `POST /api/auth/email/change` (mot de passe exigé) |
| Changement de numéro | impossible | `POST /api/auth/phone/change/request|confirm` (preuve du nouveau numéro) |
| Simulation WhatsApp | utilisable même en mode Cloud | **404 dès que `WHATSAPP_PROVIDER != simulated`** |
| Idempotence des ventes | absente sur `POST /api/sales` | `Idempotency-Key` + index unique `(business_id, idempotency_key)` |
| Proxy de confiance | `--forwarded-allow-ips='*'` en dur | `FORWARDED_ALLOW_IPS` (défaut `127.0.0.1`), `*` documenté pour Render uniquement |
| Base Render gratuite | déclarée dans `render.yaml` | retirée : elle **expire à 30 jours** ; `DATABASE_URL` externe (Neon recommandé) |
| Sauvegarde | procédure écrite seulement | scripts dump + restauration + comparaison, workflow quotidien gratuit |
| Démonstration | mode aperçu frontend | + scénario backend « Boutique Démo Lomé » vérifié par le moteur |

## 2. Fonctionnalités vérifiées

| Fonction | Statut | Preuve |
| --- | --- | --- |
| Ventes comptant / à crédit | OK | tests `test_phase3_task7_sales`, scénario démo |
| Dépenses, achats, paiements fournisseur | OK | tests `test_phase4_p0_*` |
| Créances clients + remboursements | OK | tests `test_phase4_p0_receivables`, `test_lot8_repayment_preview` |
| Retraits personnels (hors charges) | OK | `financial_rules.py`, test démo (trésorerie −10 000, charges inchangées) |
| Clôtures de caisse + écarts | OK | `test_phase4_p0_accounts`, `reconciliation_service` |
| Historique et rapports | OK | `weekly_summary_service`, `GET /api/reports/*` |
| Assistant WhatsApp (simulé) | OK | `test_phase1_simulation`, `test_phase2_confirmation` |
| Confirmation avant écriture | OK | aucune transaction sans « 1 » explicite |
| Calculs déterministes, zéro invention de montant | OK | `financial_rules`, `financial_analysis_service` |
| Pas de bénéfice net annoncé | OK | `can_compute_net_profit = False` |

## 3. Logique d'inscription et de connexion

### Parcours commerçant WhatsApp (par défaut)

```
POST /api/auth/register            {phone_number, display_name, business_name,
                                    business_sector?, city?, accept_terms}
  → 200 {access_token, business_id, phone_verification_required: true}
POST /api/auth/phone/verification/request   (Bearer)
  → 200 {status, expires_in, code?}     (code exposé en développement seulement)
POST /api/auth/phone/verification/confirm   {code}
  → 200 {phone_verified: true}
GET  /api/transactions              → 200 (accès autorisé)
```

### Connexion ultérieure (aucun mot de passe)

```
POST /api/auth/otp/request   {phone_number}
  → 200 {status, message, expires_in, code?}   (message identique si le numéro est inconnu)
POST /api/auth/otp/verify    {phone_number, code}
  → 200 {access_token, user, business_ids}
```

### Garanties appliquées (code + tests)

- Un numéro **déclaré** ne donne aucun accès : `has_proven_phone()` exige
  `phone_verified_at`, une méthode de preuve et `phone_verified_e164 == phone_e164`.
- Code stocké **haché HMAC-SHA256**, jamais en clair ni dans les journaux.
- Un seul code actif, TTL 10 min, 5 essais, cooldown 60 s, plafond 5/h par compte.
- Consommation **atomique** : `UPDATE ... WHERE used_at IS NULL` → rejeu impossible.
- Réponses génériques : un numéro inconnu renvoie exactement la même réponse.
- Changement de numéro : code envoyé **au nouveau numéro**, l'ancienne preuve ne suit pas.
- Changement d'e-mail : mot de passe exigé (ou numéro prouvé), l'adresse redevient non vérifiée.
- Isolation : un utilisateur ne voit que les commerces auxquels il a accès (`require_business_access`,
  404 anti-fuite).

**Récupération de compte** : la perte du téléphone n'est **pas** automatisable sans risque.
La procédure reste assistée (vérification d'identité hors canal) et est documentée dans
`docs/SECURITY_AND_ACCESS.md` ; aucun transfert de compte n'est possible sur simple
communication d'un numéro.

## 4. État PostgreSQL

- Migration **0015_sector_and_sale_idempotency** ajoutée (secteur + idempotence des ventes) ;
  une seule tête Alembic.
- Exécutée sur **PostgreSQL 16** : `upgrade head`, `downgrade 0014`, `upgrade head` → OK,
  `alembic_version = 0015`.
- SQLite (tests) : même migration appliquée sans erreur (index unique au lieu d'une
  contrainte, SQLite ne sachant pas altérer une contrainte).
- `render.yaml` ne déclare plus de base Render gratuite : elle **expire 30 jours après
  création**, puis 14 jours avant suppression définitive, sans sauvegarde.
- Comparatif et procédure Neon (gratuit, sans expiration) : `docs/POSTGRESQL.md`.
- Sauvegarde/restauration : voir §9 et `docs/BACKUP_AND_RESTORE.md`.

## 5. État WhatsApp

Prouvé par le code et les tests :

- vérification `GET /webhook` (token comparé en temps constant) ;
- signature `X-Hub-Signature-256` sur le corps brut ;
- idempotence des événements (contrainte unique `provider + idempotency_key`) ;
- reprise des événements en attente sur 24 h ;
- verrous par expéditeur (**mono-worker** assumé) ;
- **route de simulation fermée** si `WHATSAPP_PROVIDER=cloud`.

Non prouvé : **aucun échange réel avec Meta** (pas d'accès aux identifiants). Le mode test
Meta et la procédure exacte sont dans `docs/WHATSAPP_SETUP.md` et §11 ci-dessous.

## 6. État SMTP

- `EMAIL_PROVIDER=console` en développement : le jeton est journalisé côté backend, aucun
  e-mail envoyé (comportement attendu, jamais en production).
- `EMAIL_PROVIDER=smtp` : envoi réel, non testé faute d'identifiants SMTP.
- Ne bloque pas le parcours WhatsApp-first : la vérification par e-mail est **optionnelle**.
- Attention : Render gratuit **bloque les ports SMTP** (25/465/587). Utiliser une API
  e-mail (Brevo, Resend…) ou un plan payant, sinon l'inscription e-mail échouera en
  production sur Render.

## 7. État sécurité

Corrigé dans ce lot :

| Point | Correction |
| --- | --- |
| Simulation utilisable en mode Cloud | 404 sur `POST /api/simulate/whatsapp` dès que le provider n'est pas `simulated` |
| `X-Forwarded-For` accepté de partout | `FORWARDED_ALLOW_IPS` configurable, défaut `127.0.0.1`, Compose lié à `127.0.0.1` |
| Rate-limit de reset globalisable derrière un proxy | clé `reset:<ip>:<email>` |
| Doublons de ventes | `Idempotency-Key` + index unique, rejeu → 200 avec la même vente |
| Énumération de comptes à l'inscription | message unique pour e-mail **ou** numéro déjà utilisé |
| Consentement non traçable | case obligatoire + horodatage + version |
| Sessions non révocables sur changement d'e-mail | mot de passe exigé ; l'adresse redevient non vérifiée |

Déjà en place et revérifié : isolation multi-tenant, RBAC serveur, bcrypt, JWT avec empreinte
de mot de passe (reset = révocation), audit append-only des opérations financières,
validation Pydantic stricte, `.env` ignoré, image Docker sans secret embarqué.

Risques résiduels **assumés pour la démonstration** (à traiter avant un pilote large) :

1. JWT en `localStorage` (XSS ⇒ vol de session) ; cookie `httpOnly` recommandé.
2. Rate limiting en mémoire → un seul worker ; redémarrage = remise à zéro des compteurs.
3. Conteneur exécuté en `root`.
4. Pas de MFA pour les comptes administrateur.
5. Logs non structurés (pas d'identifiant de corrélation).

## 8. Résultats des tests

Exécutés sur la branche `finalization/mvp-demo` :

| Commande | Résultat |
| --- | --- |
| `pytest app/tests` (SQLite) | **588 passed, 5 skipped**, 0 échec (3 min 37 s) |
| `pytest app/tests/test_phase13_phone_auth.py` (nouveaux) | **14 passed** |
| `npm test` (frontend, node --test) | **119 pass, 0 fail** |
| `npm run build` (Vite) | OK |
| `docker compose config` | OK |
| `docker build backend` | OK |
| `alembic heads` | 1 tête (`0015`) |
| `alembic upgrade/downgrade/upgrade` sur PostgreSQL 16 | OK |
| Sauvegarde → restauration → comparaison | **24/24 tables identiques** |
| Smoke HTTP réel (uvicorn) | inscription téléphone → OTP → `/api/transactions` 200 ; login OTP 200 ; vente 201 puis rejeu 200 même id |

**Les 5 tests ignorés** sont les tests PostgreSQL qui exigent `BIZENSE_TEST_POSTGRES_URL` ;
le sandbox de cet environnement retire la variable au démarrage des processus (y compris via
`sitecustomize`). Ils sont exécutés par la CI GitHub avec un service `postgres:16`. Le
comportement PostgreSQL a donc été vérifié directement (migrations, scénario démo, sauvegarde,
restauration) plutôt que par ces 5 tests.

## 9. Fichiers modifiés

Modifiés (25) :

```
README.md
backend/.env.example
backend/Dockerfile
backend/app/api/routes/auth.py
backend/app/api/routes/sales.py
backend/app/api/routes/simulate.py
backend/app/models/merchant.py
backend/app/models/sales.py
backend/app/schemas/auth.py
backend/app/services/phone_verification_service.py
backend/app/tests/conftest.py
backend/app/tests/test_phase11_identity_phase1.py
backend/app/tests/test_phase3_task2_auth_security.py
backend/app/tests/test_phase5_p0_auth_verification.py
backend/app/tests/test_phase6_transaction_correction.py
backend/app/tests/test_phase7_auth_email_reset.py
docker-compose.yml
docs/BACKUP_AND_RESTORE.md
docs/ENVIRONMENT_VARIABLES.md
docs/POSTGRESQL.md
render.yaml
src/lib/api.js
src/lib/store.jsx
src/pages/Auth.jsx
src/styles/pages.css
```

Ajoutés (8) :

```
.github/workflows/backup.yml
backend/alembic/versions/0015_sector_and_sale_idempotency.py
backend/app/tests/test_phase13_phone_auth.py
backend/scripts/backup_database.py
backend/scripts/seed_demo_business.py
backend/scripts/verify_backup.py
docs/DEMO_SCENARIO.md
docs/LOT9_FINAL_REPORT.md
```

Aucun fichier supprimé, aucun travail local écrasé (le dépôt principal et ses 98 entrées
non commitées sont intacts ; tout le travail est sur la branche dédiée).

## 10. Actions manuelles restantes

Dans l'ordre, aucune ne coûte d'argent.

1. **Base PostgreSQL (10 min)** — Neon, gratuit, sans expiration.
   <https://neon.com> → *Sign up* → *Create project* → région **Frankfurt**, PostgreSQL 16
   → copier la chaîne de connexion → `postgresql+psycopg://...?sslmode=require`.
   Puis `cd backend && DATABASE_URL="..." alembic upgrade head`.
2. **Render** — déclarer le secret `DATABASE_URL` (Neon), `CORS_ORIGINS`, `FRONTEND_APP_URL`.
   Laisser `APP_ENV=staging` tant que WhatsApp/SMTP ne sont pas réels ; passer à
   `production` pour activer la validation stricte avant la démonstration publique.
3. **Meta WhatsApp (30 min)** — *developers.facebook.com* → *Create app* → type *Business*
   → ajouter le produit WhatsApp → numéro de test gratuit → *Configuration* :
   - Callback URL : `https://<backend>/api/webhooks/whatsapp`
   - Verify token : même valeur que `WHATSAPP_VERIFY_TOKEN`
   - Abonnement au champ `messages`
   - Renseigner `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`
   Puis envoyer un message depuis le numéro de test et vérifier `GET /health` + les logs.
   **Ne pas publier l'application Meta** avant validation.
4. **SMTP (10 min)** — Brevo (300 e-mails/jour gratuits) : créer une clé SMTP, renseigner
   `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, puis
   `EMAIL_PROVIDER=smtp`. Render gratuit bloque les ports SMTP : utiliser l'API ou un plan payant.
5. **Sauvegardes** — GitHub → *Settings → Secrets → Actions* → ajouter `DATABASE_URL`,
   lancer une fois « Sauvegarde base de données », télécharger l'artefact et rejouer
   `verify_backup.py`. Choisir ensuite une destination chiffrée hors GitHub.
6. **Surveillance (5 min, gratuit)** — UptimeRobot ou Better Stack : surveiller
   `https://<backend>/health/ready` toutes les 5 min, alerte e-mail. C'est le minimum
   pour savoir qu'une panne existe.
7. **CI** — pousser la branche (sur autorisation) et vérifier que les 3 jobs passent ;
   le job PostgreSQL exécute alors réellement les 5 tests aujourd'hui ignorés.

## 11. Coût

**0 FCFA.** Aucune souscription, aucun paiement, aucun service payant activé. Les options
documentées (Neon, UptimeRobot, Brevo, GitHub Actions) ont toutes une offre gratuite
suffisante pour la démonstration. Render gratuit reste utilisable pour l'API, avec ses
limites (mise en veille, pas de SMTP sortant, base expirante désormais retirée).

## 12. Verdict

- **MVP prêt pour la démonstration : OUI.** Parcours complet prouvé en HTTP réel,
  chiffres calculés par le moteur, scénario reproductible, 588 + 119 tests verts.
- **MVP prêt pour un pilote réel : SOUS CONDITIONS.** Il reste à faire les points 1 à 6
  ci-dessus (base persistante, sauvegarde réellement stockée hors site, WhatsApp réel,
  SMTP réel, surveillance). Aucun de ces points n'est du développement : ce sont des
  comptes et des secrets à créer.
- **MVP prêt pour la production ouverte : NON.** JWT en `localStorage`, rate limiting
  mémoire, conteneur root, mono-worker et absence de MFA admin restent à traiter.

Une démonstration réussie ne prouve pas que la production est sécurisée.

## 13. Démarrer et démontrer

```bash
# 1. Base + migrations
cd backend
export DATABASE_URL="postgresql+psycopg://user:pass@127.0.0.1:5432/bizsense"
alembic upgrade head

# 2. Scénario de démonstration
python scripts/seed_demo_business.py --reset

# 3. API
uvicorn app.main:app --reload          # http://127.0.0.1:8000/docs

# 4. Frontend (autre terminal, racine du projet)
npm install && npm run dev             # http://localhost:5173

# 5. Connexion démo
#    Téléphone : +22890000001
#    Code : affiché dans la réponse (PHONE_VERIFICATION_EXPOSE_CODE=true en dev)
#    ou e-mail : demo@bizsense.example / DemoBizSense2026!
```

Montants à annoncer : trésorerie **54 000**, CA **20 000**, charges **3 000**, créances
**3 000**, bénéfice net **non calculé**. Détail du déroulé : `docs/DEMO_SCENARIO.md`.
