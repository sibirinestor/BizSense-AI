# Mettre BizSense AI sur WhatsApp, gratuitement

Canal utilisé : **WhatsApp Cloud API officielle de Meta**. Les bibliothèques non officielles
(Baileys, whatsapp-web.js…) sont écartées : elles violent les conditions de WhatsApp et exposent
le numéro à un bannissement.

## Numéro officiel du bot

Le numéro **+228 73 39 40 50** (`22873394050`) est **exclusivement réservé au bot BizSense AI**.
Il doit être enregistré dans Meta WhatsApp Business Platform / WhatsApp Cloud API. Il ne doit pas
être utilisé comme ligne d’assistance humaine.

Le numéro d’assistance humaine doit être distinct, configuré séparément (`SUPPORT_PHONE` côté
backend, `VITE_SUPPORT_PHONE` côté frontend) et publié uniquement lorsqu’il est confirmé. Aucun
numéro fictif ne doit être affiché.

## Ce qui est gratuit, et jusqu'où

Règles Meta en vigueur depuis le 1er octobre 2026
([tarification officielle](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing)) :

| Élément | Coût |
| --- | --- |
| Messages reçus des commerçants | Gratuit |
| Réponses dans les 24 h | Gratuites jusqu'à **1 000 messages remis par mois et par numéro** |
| Au-delà de 1 000 | Payant, **ou non remis si aucun moyen de paiement n'est enregistré** |
| Modèles (templates) envoyés hors des 24 h | Payants ; BizSense n'en envoie aucun |

**Pour garantir 0 FCFA : n'enregistrer aucun moyen de paiement chez Meta.** Une fois le quota
épuisé, les réponses s'arrêtent jusqu'au mois suivant. Une opération confirmée coûte environ
2 messages : compter à peu près 500 opérations par mois, tous commerçants confondus.

RodiumAI n'est pas gratuit (crédit prépayé, 1 RODI = 1 FCFA). Coûts mesurés le 25/11/2026 :

| Usage | Modèle | Coût par appel |
| --- | --- | --- |
| Vente avec produits | Gemini 3.8 Flash | ~0,7 FCFA |
| Message non compris par les règles | Gemini 3.8 Flash | ~0,7 FCFA |
| Vocal court | Gemini 3.8 Flash | < 1 FCFA |
| Analyse d'une clôture | Claude Fable 5.2 | ~85 FCFA |
| Analyse (modèle de secours) | Gemini 3.1 Pro Preview | ~25 FCFA |

Les messages simples (« vente 5000 cash », « 1 », soldes) sont compris sans IA : 0 FCFA.

## Configuration Meta

1. Sur [developers.facebook.com](https://developers.facebook.com), créer une application de type
   Business et lui ajouter **WhatsApp**. Meta fournit un numéro de test.
2. Dans *WhatsApp → API Setup*, relever le **Phone number ID** (ce n'est pas le numéro affiché) et
   ajouter vos téléphones comme destinataires de test.
3. Dans *Paramètres → Général*, relever la **clé secrète de l'application**.
4. Créer un jeton durable (le jeton temporaire expire en quelques heures) : *Business Settings →
   Utilisateurs système*, créer un utilisateur, lui attribuer l'application et le compte WhatsApp
   en contrôle total, puis *Générer un jeton* avec `business_management`,
   `whatsapp_business_management` et `whatsapp_business_messaging`.
5. Renseigner les variables, dans `backend/.env` en local ou dans *Render → Environment* :

   ```dotenv
   WHATSAPP_PROVIDER=cloud
   WHATSAPP_VERIFY_TOKEN=<chaîne aléatoire, déjà générée dans backend/.env>
   WHATSAPP_ACCESS_TOKEN=<étape 4>
   WHATSAPP_PHONE_NUMBER_ID=<étape 2>
   WHATSAPP_APP_SECRET=<étape 3>
   WHATSAPP_BUSINESS_PHONE_NUMBER=22873394050
   WHATSAPP_DISPLAY_PHONE_NUMBER=<alias optionnel>
   SUPPORT_PHONE=<numéro d’assistance humaine, distinct du bot, optionnel>
   RODIUM_API_KEY=<clé RodiumAI>
   ```

6. Une fois le backend en ligne, dans *WhatsApp → Configuration* : URL de rappel
   `https://<votre-backend>/webhooks/whatsapp` (le singulier `/webhook/whatsapp` est
   aussi accepté), jeton `WHATSAPP_VERIFY_TOKEN`, puis s'abonner au champ **messages**.

   Vérification rapide, sans exposer le jeton dans l'historique du shell :

   ```bash
   curl -i -G "https://<votre-backend>/webhooks/whatsapp" \
     --data-urlencode "hub.mode=subscribe" \
     --data-urlencode "hub.verify_token=$WHATSAPP_VERIFY_TOKEN" \
     --data-urlencode "hub.challenge=123456"
   ```

   Attendu : `HTTP 200`, `content-type: text/plain`, corps `123456`. Un jeton faux
   renvoie `403` ; un chemin inconnu renvoie `404` (vérifier alors le déploiement).
7. Passer l'application en mode **Live** : en mode Dev, Meta n'envoie pas tous les webhooks.

Pour un essai local, exposer le port 8000 avec un tunnel HTTPS (par exemple
`cloudflared tunnel --url http://localhost:8000`) et utiliser son URL à l'étape 6.

## Recette

1. Web : *Assistant WhatsApp → Obtenir mon code*, envoyer « LIER XXXX-XXXX » depuis WhatsApp.
   Réponse attendue : le numéro est relié.
2. « J'ai vendu 5000 cash » → aperçu ; rien dans le tableau de bord.
3. « 1 » → la vente apparaît dans le tableau de bord.
4. Un vocal → transcription, aperçu, confirmation.
5. « le gars de la moto m'a pris 1500 cash » → aperçu d'une dépense.
6. Après une clôture : « Comment se porte mon commerce ? » → analyse IA.

## Fonctionnement

- Meta est acquitté immédiatement ; l'IA et les réponses suivent en arrière-plan. Le commerçant
  voit « en train d'écrire ». Chaque message n'est traité qu'une fois.
- L'IA reformule ou extrait, elle n'écrit jamais : tout passe par les règles et par la
  confirmation. Un montant en chiffres absent du message est refusé.
- Si RodiumAI est en panne, les ventes repassent par les règles gratuites ; les vocaux demandent
  d'écrire le message.
- Le numéro saisi à l'inscription ou dans le simulateur ne donne aucun accès aux messages WhatsApp
  de ce numéro : seul le code de liaison le fait.

## Mise en production

La procédure complète (secrets Render, vérification, bascule `APP_ENV=production`,
rollback) est dans [`docs/GO_LIVE.md`](GO_LIVE.md). Le diagnostic public
`/health/ready` indique les éléments manquants sans exposer aucun secret.

## Limites connues

- Un redémarrage du serveur entre l'acquittement et la réponse est repris au démarrage suivant,
  sur les dernières 24 h. La reprise est au moins une fois : un message peut rarement être renvoyé
  si le crash survient après l'envoi et avant le commit. Rien n'est écrit sans confirmation.
- Sur le plan gratuit Render, le service s'endort : la première réponse peut être lente.
- Les opérations enregistrées avant la liaison restent dans l'ancien espace (signalé dans le chat).
- Les messages sans numéro de téléphone (noms d'utilisateur WhatsApp) sont ignorés et journalisés.
- Meta interdit les assistants IA *généralistes* sur l'API. BizSense est un assistant de gestion
  propre à votre service ; ne pas l'ouvrir à des conversations libres.
- Les contenus des messages et vocaux concernés sont transmis à RodiumAI : à mentionner aux
  commerçants dans votre politique de confidentialité.
