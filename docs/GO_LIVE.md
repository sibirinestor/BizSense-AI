# Mise en production WhatsApp

Cette procédure part du principe que le code est déjà déployé sur `dev` et que
Render construit le backend. Elle ne contient aucun secret.

## 1. Renseigner les variables Render

Dans *Render → bizsense-backend → Environment* :

| Variable | Où la trouver |
| --- | --- |
| `WHATSAPP_APP_SECRET` | Meta → votre app → Paramètres → Général |
| `WHATSAPP_ACCESS_TOKEN` | Utilisateur système Meta, jeton durable |
| `WHATSAPP_PHONE_NUMBER_ID` | WhatsApp → API Setup |
| `WHATSAPP_VERIFY_TOKEN` | Valeur aléatoire choisie, à recopier dans Meta |
| `WHATSAPP_DISPLAY_PHONE_NUMBER` | Numéro affiché, pour le lien `wa.me` |
| `PRIVACY_CONTACT_EMAIL` | Adresse de contact affichée sur `/privacy` |
| `RODIUM_API_KEY` | Tableau de bord RodiumAI |
| `SMTP_HOST`, `SMTP_FROM` | Fournisseur d’e-mail ; `SMTP_USERNAME`/`SMTP_PASSWORD` si le serveur l’exige |
| `CORS_ORIGINS` | URL publique du frontend (l’origine Render connue est aussi autorisée automatiquement) |
| `FRONTEND_APP_URL` | URL publique du frontend, utilisée dans les liens e-mail |

`WHATSAPP_VERIFY_TOKEN` ne doit pas rester `change-me`. `AUTH_SECRET_KEY` est
généré par Render.

## 2. Redéployer

Un redéploiement Render est nécessaire après toute modification de variable.
Attendre `Your service is live`.

## 3. Vérifier sans secret

```bash
curl https://bizsense-backend.onrender.com/health/ready
```

Réponse attendue : `status: ready`, et `checks.database: true`. Les autres
booléens indiquent ce qui manque. `missing` liste les contrôles en échec et
`email_missing` précise `SMTP_HOST` ou `SMTP_FROM`. Aucun secret n’est renvoyé.

Vérifier aussi que le frontend déployé appelle bien le backend :

```bash
curl -s https://bizsense-web.onrender.com/ | grep -o 'assets/index-[^"]*\.js'
```

Le bundle doit contenir `bizsense-backend.onrender.com`. Si ce n’est pas le cas,
renseigner `VITE_API_URL` puis redéployer le site statique.

Vérifier enfin les accès directs à l’interface d’administration
(`https://bizsense-ai.pages.dev/espace-pilotage/login`, puis un rafraîchissement
sur `/espace-pilotage/dashboard`) : ils doivent renvoyer 200 et non 404. La réécriture
nécessaire à ces routes est documentée dans `docs/SPA_FALLBACK_ADMIN.md`.

## 4. Vérifier avec les secrets

Depuis un poste qui possède les valeurs :

```bash
cd backend
BIZSENSE_URL=https://bizsense-backend.onrender.com \
WHATSAPP_VERIFY_TOKEN=... \
WHATSAPP_APP_SECRET=... \
python scripts/verify_production.py
```

Le script contrôle :

- `/health`, `/privacy`, `/health/ready` ;
- le challenge Meta avec le vrai jeton ;
- un POST signé accepté par le vrai secret d’application ;
- éventuellement le statut authentifié si `BIZSENSE_TOKEN` est fourni.

Il n’affiche jamais la valeur d’un secret. Un `[FAIL]` doit être corrigé avant
d’ouvrir le canal.

## 5. Configurer Meta

Dans *WhatsApp → Configuration* :

- URL de rappel : `https://bizsense-backend.onrender.com/webhooks/whatsapp`
- jeton de vérification : la valeur de `WHATSAPP_VERIFY_TOKEN`
- champ abonné : `messages`

Puis passer l’application en mode **Live**. En mode Dev, Meta ne livre pas tous
les webhooks.

## 6. Recette fonctionnelle

1. Depuis le web, *Assistant WhatsApp → Obtenir mon code*.
2. Envoyer `LIER XXXX-XXXX` depuis WhatsApp : le numéro doit être relié.
3. Envoyer « J’ai vendu 5000 cash » : aperçu, rien dans le tableau de bord.
4. Répondre `1` : la vente apparaît.
5. Envoyer un vocal : transcription, aperçu, confirmation.
6. Vérifier que la réponse arrive et que le message est marqué lu.
7. Depuis le Web, *Ajouter une opération* : enregistrer une vente comptoir et vérifier
   que le solde et le registre se mettent à jour ensemble.

## 7. Passer en validation stricte

Une fois **tous** les contrôles verts, remplacer dans `render.yaml` :

```yaml
- key: APP_ENV
  value: staging
```

par :

```yaml
- key: APP_ENV
  value: production
```

Le démarrage refuse alors toute configuration incomplète : secret d’auth faible,
SMTP absent, contact de confidentialité absent, ou secrets WhatsApp/Rodium
manquants. C’est volontaire : un déploiement incomplet ne doit pas se déclarer
sain.

## 8. Après activation

- Surveiller les logs Render : `WhatsApp inbound processing failed`,
  `Invalid webhook signature`, `Meta code`.
- Surveiller le quota Meta : 1 000 réponses gratuites par mois et par numéro.
- Ne pas enregistrer de moyen de paiement Meta pour garantir 0 FCFA.
- `webhook_events` conserve le job uniquement tant qu’il est en attente ; le
  contenu est effacé après traitement.
- Les événements non terminés sont repris au démarrage sur les dernières 24 h.

## 9. Rollback

- Retirer `WHATSAPP_ACCESS_TOKEN` ou repasser `WHATSAPP_PROVIDER=simulated`
  coupe le canal sans toucher aux données.
- Un redéploiement du commit précédent reste possible depuis Render.
- Les messages déjà confirmés ne sont pas supprimés par un rollback.

## Limites connues

- La reprise après redémarrage est au moins une fois : un message peut rarement
  être renvoyé si le crash survient après l’envoi et avant le commit.
- Pas de nouvelle tentative automatique sur timeout Rodium ou Meta.
- Pas de messages interactifs, templates, images ou documents.
- Pas de gestion du quota Meta côté application.
