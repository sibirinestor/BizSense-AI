# Mission 12 — Audit UX des messages WhatsApp BizSense AI

## 1. Périmètre

Audit de tous les messages émis par le bot WhatsApp (accueil, onboarding, menus, clarifications, confirmations, annulations, erreurs, réponses analytiques, proactivité, fin de conversation). Objectif : vérifier la clarté, la cohérence et la tonalité pour un commerçant togolais non technique.

Sources examinées : `backend/app/services/message_processor.py`, `backend/app/services/whatsapp_onboarding_service.py`, `backend/app/services/sale_conversation_service.py`, `backend/app/services/whatsapp_proactive_engine.py`, `backend/app/services/channel_presentation.py`.

## 2. Points positifs

- Accueil chaleureux avec exemples concrets (vente, dépense, crédit, question).
- Rappel systématique : « je n'enregistre rien avant confirmation ».
- Menus numérotés + boutons interactifs + repli texte.
- Messages d'erreur explicites (« rien n'a été enregistré »).
- Distinction fait / estimation / hypothèse dans la proactivité.
- Onboarding en 2 minutes, aucune donnée financière demandée.

## 3. Problèmes identifiés

### 3.1 Répétition de l'aide en fin de message
Plusieurs messages se terminent par « Écris « menu » pour les options, « aide » pour des exemples, « annuler » pour annuler. » (FALLBACK, WELCOME, erreurs). Sur mobile cela allonge inutilement la réponse. Recommandation : ne garder ce rappel que sur le message d'accueil et le fallback ; ailleurs utiliser une ligne courte « Écris « menu » pour les options. ».

### 3.2 Ton tutoiement / vouvoiement mixte
- Accueil et menus : tutoiement (« t'aider », « tu peux »).
- Onboarding : vouvoiement (« votre compte », « vous pourrez »).
- Confirmations et annulations : tutoiement.
Recommandation : choisir une seule voix. Pour le Togo francophone, le vouvoiement est plus professionnel et respectueux envers les commerçants adultes. Proposer de passer tout en vouvoiement (« je peux t'aider » → « je peux vous aider »), ou tout en tutoiement (onboarding). Décision à prendre avant démo ; ne pas mélanger.

### 3.3 Messages trop longs
- `FALLBACK_MESSAGE` : 9 lignes, plusieurs exemples. Sur WhatsApp mobile cela demande du scroll. Recommandation : réduire à 4-5 lignes, garder 2 exemples max, lien « aide » pour le reste.
- `MENU_ADVICE_MESSAGE` + proactivité : répétition de « Faits calculés par le backend. Rien n'est inventé. ». Recommandation : ne le dire qu'une fois par session, pas à chaque suggestion.

### 3.4 Formulations techniques
- « Aucune écriture financière » / « Aucune conclusion automatique » / « déduplication » : jargon. Recommandation : « Rien n'est enregistré sans votre confirmation. » suffit.
- « Écart de caisse de X à expliquer » : pour un commerçant, dire « Votre caisse réelle diffère de X FCFA du montant attendu. Vérifiez les encaissements. »
- « Créances en attente : X. N en retard pour Y. » : OK mais préciser « clients qui vous doivent de l'argent ».

### 3.5 Clarifications ambiguës
- « Les 14 sacs de Riz coûtent 4 800 FCFA au total, ou 4 800 FCFA chacun ? » : bonne clarification, mais ajouter « Précisez « au total » ou « l'unité ». ».
- « À quel client dois-je attribuer les X FCFA restants ? » : OK, mais proposer « Quel client doit ces X FCFA ? ».

### 3.6 Confirmation d'annulation
- « Voulez-vous annuler [opération] de X FCFA ? Répondez 1 pour confirmer ou 3 pour annuler. L'opération restera dans l'historique avec le statut « annulée ». » : clair mais long. OK pour auditabilité ; garder.

### 3.7 Onboarding
- `SECTOR_QUESTION` liste 8 secteurs + « Répondez avec un numéro ou écrivez votre secteur. » : bien. Mais « Autre » en dernier est ambigu (peut être confondu avec « autre chose »). Recommandation : renommer en « Autre secteur ».
- `CONDITIONS_SUMMARY` : 6 puces + renvoi à la version complète. Acceptable pour le consentement légal. Garder mais raccourcir la phrase finale.

### 3.8 Messages de succès
- « C'est annulé ✅ L'opération reste dans l'historique et les soldes ont été recalculés. » : bon.
- Manque un message de succès explicite après confirmation d'une vente/dépense (vérifier `result.message` du service). Audit recommande d'afficher un récapitulatif court : « ✅ Vente enregistrée : 14 sacs de Riz, 67 200 FCFA, payé en cash. Solde caisse mis à jour. »

### 3.9 Proactivité
- Le titre « 📊 *Suggestions BizSense AI* » + « Faits calculés par le backend. Rien n'est inventé. » : redondant avec chaque suggestion marquée [fait]/[hypothèse]. Recommandation : garder uniquement les étiquettes par suggestion.
- `action_hint` en anglais technique (« Réapprovisionner ou vérifier les seuils. ») : OK, mais « réapprovisionner » peut être remplacé par « Commander du stock ».

### 3.10 Menus
- `MENU_MESSAGE` : 8 options, dont « 8. Conseils et alertes » redondant avec le menu 5 (consulter mes chiffres). Recommandation : fusionner 5 et 8 en « 5. Consulter mes chiffres et conseils ».
- `MENU_INTRO` « Que veux-tu faire ? Choisis une option 👇 » : doublon avec `MENU_MESSAGE` première ligne. Supprimer l'intro redondante.

## 4. Propositions de reformulation (exemples)

| Actuel | Proposé |
|---|---|
| « Je n'ai aucune opération en attente de confirmation pour le moment. Tu peux m'envoyer une vente, une dépense ou une question sur ton commerce. » | « Aucune opération en attente. Envoyez une vente, une dépense ou une question. » |
| « J'ai bien reçu ton message vocal, mais la transcription vocale n'est pas encore configurée. Pour l'instant, écris-moi ton message en texte et je t'aiderai. » | « Message vocal reçu, mais la transcription n'est pas encore disponible. Écrivez votre message en texte. » |
| « Écart de caisse de X à expliquer. » | « Écart de caisse de X FCFA. Vérifiez les encaissements du jour. » |
| « Aucune donnée financière n'est demandée à cette étape. » | « Aucune donnée financière n'est demandée pour créer le compte. » |

## 5. Verdict UX

L'expérience est **globalement cohérente et professionnelle**, avec des messages clairs et des garde-fous explicites. Les principaux écarts sont stylistiques (ton mixte, longueur, jargon) et ne bloquent pas l'usage. Recommandation : harmoniser le ton et raccourcir avant démo publique ; aucun changement bloquant pour la démo locale.
PY