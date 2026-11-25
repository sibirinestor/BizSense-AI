# BizSense AI

Frontend React + Vite et backend FastAPI. Le Web consomme l’API réelle : les transactions,
ventes, produits et catégories viennent de la base du commerce connecté. Un mode démonstration
distinct reste disponible avec des données fictives.

## Démarrage

### 1. Backend (FastAPI)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

- API : `http://127.0.0.1:8000`
- Documentation : `http://127.0.0.1:8000/docs`
- Santé : `GET /health`

### 2. Frontend (Vite)

À la racine du projet :

```bash
npm install
cp .env.example .env        # VITE_API_URL=http://127.0.0.1:8000
npm run dev
```

Le frontend écoute `http://localhost:5173`. Les origines `http://localhost:5173` et
`http://127.0.0.1:5173` sont déjà autorisées par le backend (CORS).

Si `VITE_API_URL` est absent, le client utilise `http://127.0.0.1:8000` (valeur de
développement documentée dans `src/lib/apiClient.js`).

## Connexion

1. Ouvrir le frontend : l’écran de connexion s’affiche (mode réel par défaut).
2. Créer un compte (e-mail, mot de passe de 8 caractères minimum). Le backend envoie un e-mail
   de vérification ; en développement il expose aussi le jeton pour faciliter les tests.
   Le compte est activé via `POST /api/auth/verify`, puis la connexion passe par
   `POST /api/auth/login` et `GET /api/auth/me`.
3. « Mot de passe oublié ? » envoie un lien de réinitialisation valable 30 minutes et utilisable
   une seule fois. Un reset invalide les sessions émises auparavant.
4. Les pages privées ne s’affichent qu’après validation de `/api/auth/me` (pas seulement la
   présence d’un jeton dans le navigateur).
5. « Explorer la démonstration » ouvre le mode fictif, clairement signalé par un bandeau.

### Sécurité du jeton

Le jeton JWT est conservé dans `localStorage` (`bizsense.auth.token`). Cela convient au
développement local, mais expose le jeton au JavaScript de la page en cas de XSS. En
production, préférer un cookie `httpOnly` + `Secure` + `SameSite`, et une politique CSP.

## Mode réel et mode démonstration

| Élément | Mode réel | Mode démonstration |
| --- | --- | --- |
| Source des données | API FastAPI | `src/data/demo.js` |
| Persistance | base du backend | `localStorage` local |
| Bandeau | — | bandeau « Démonstration » permanent |
| Créations | produits, catégories, confirmations/annulations de ventes | mêmes écrans, données fictives |
| Transactions | lues depuis l’API, jamais créées directement | créées localement |

Le store n’écrit jamais les données de démonstration dans la base : en mode réel, les
actions de démonstration sont refusées avec un message explicite.

## Domaines réellement connectés

- Authentification : `POST /api/auth/register`, `/api/auth/login`, `/api/auth/verify`,
  `/api/auth/resend-verification`, `/api/auth/forgot-password`, `/api/auth/reset-password`,
  `GET /api/auth/me`. Livraison SMTP configurable (`EMAIL_PROVIDER=smtp`) ou mode console
  de développement ; les réponses de renvoi/reset sont génériques.
- Produits et catégories : CRUD avec désactivation.
- Ventes : création, confirmation, annulation d'une vente en attente, lecture.
- Transactions : `GET /api/transactions`, `POST /api/transactions/{id}/correct`
  (correction tracée, montant/catégorie/description, audit avant/après).
- Comptes financiers : soldes théoriques recalculés, déclarations, clôtures quotidiennes.
- Créances : liste, remboursements partiels, reste dû et retards calculés par le backend.
- Analyses IA : `POST /api/ai/explain-reconciliation`, `GET /api/ai/analyses` ; l'écran
  Analyses lance l'analyse d'une clôture et affiche faits vérifiés, hypothèses, données
  manquantes et historique. Le provider externe (`rodium`) doit être configuré ; sinon
  l'écran affiche une indisponibilité explicite, sans inventer d'analyse.
- Rapports : `GET /api/reports/weekly-summary` (ventes, encaissements, dépenses, soldes,
  écarts, créances, jours manquants). L'écran Rapports et l'écran Analyses l'affichent.
- Assistant : `POST /api/simulate/whatsapp` (canal web authentifié) et webhook Meta
  `GET/POST /webhooks/whatsapp` (signature, déduplication, texte et audio). Les questions
  d'interprétation utilisent la dernière clôture et RodiumAI si le provider est configuré ;
  les montants restent calculés et validés par le backend.
- Statut du canal : `GET /api/whatsapp/status` (sans secret).
- Transcription : abstraction `none | simulated | openai` compatible avec une API
  `/audio/transcriptions`; le webhook télécharge le média Meta avec authentification.

## Limites connues

- **SMTP externe** : le transport SMTP est validé localement ; aucun fournisseur externe
  (SPF/DKIM/délivrabilité) n'a encore été testé.
- **WhatsApp réel** : le code d'ingestion est présent et testé avec des transports simulés
  (signature, déduplication, filtre du `phone_number_id`, MIME `audio/ogg; codecs=opus`).
  Aucun test avec un compte Meta réel n'a été effectué (identifiants absents).
- **RodiumAI** : le contrat, l'analyse de clôture Web et la réponse conversationnelle
  existent ; aucun appel réel n'a été effectué sans clé. Sans provider, le chat répond
  explicitement que l'analyse IA n'est pas configurée.
- **Transcription** : client OpenAI et erreurs testés avec un transport simulé, premier vocal
  traité après l'accueil ; aucun audio réel transcrit sans clé. Mina et Éwé ne sont pas validés.
- **Déclaration de solde par chat** : elle n'est pas enregistrée comme transaction ; le bot
  oriente vers Rapprochement pour éviter toute confusion avec une dépense.
- **PostgreSQL** : migrations et parcours API validés sur PostgreSQL 16 ; la suite
  automatisée tourne sur SQLite pour l'isolation.
- **Association d'un numéro WhatsApp à un compte Web existant** : par code à usage unique
  (page « Assistant WhatsApp »). Sans liaison, un premier contact crée un espace distinct.
  Configuration Meta pas à pas : `docs/WHATSAPP_SETUP.md`.
- **Profil du commerce** : `GET /api/auth/me` ne renvoie pas encore le nom du commerce.

## Tests et build

```bash
npm test          # tests du client API, des adaptateurs et des agrégations (node --test)
npm run build     # build de production Vite
```

Tests backend (356 tests au 24/11/2026) :

```bash
cd backend
BIZ_TEST_DB_PATH=/tmp/bizsense-tests.db .venv/bin/pytest -q
```

`BIZ_TEST_DB_PATH` isole la base de test et évite les verrous entre exécutions.
