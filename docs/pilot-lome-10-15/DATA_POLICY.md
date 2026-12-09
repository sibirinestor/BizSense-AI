# Politique de données pilote — version à valider

**État : projet de politique, pas une autorisation de traiter des données réelles.** Aucune donnée personnelle n'est utilisée sans consentement. Le pilote ne doit pas démarrer avec des données réelles avant validation par le responsable données/sécurité et accord des commerçants.

## Principes

1. **Finalité** : permettre au commerçant d'enregistrer ses opérations, corriger, réconcilier, consulter des chiffres et diagnostics, tester vocal/proactivité opt-in. Aucune donnée n'est utilisée pour entraîner un modèle IA ni pour marketing sans accord séparé.
2. **Minimisation** : collecter le strict nécessaire. Les transactions incluent type, montant FCFA, date, moyen, catégorie, description si fournie, client/fournisseur si nécessaire, source/destination transfert, état confirmé/corrigé/annulé, reversal, traces d'audit. Ne pas renseigner numéros de pièce, santé, données bancaires, mots de passe, secrets, données enfants, contenus sans rapport.
3. **Consentement** : accord explicite, informé, distinct pour données métier, traitement par prestataire IA si activé, voix, proactivité, publication, cookies/tracking, export. La simple présence d'un numéro WhatsApp n'est pas consentement. Le consentement est révocable.
4. **Isolation** : `business_id` injecté côté serveur ; jamais accepté depuis le LLM ; toutes requêtes scoped ; contexte envoyé au planificateur borné au commerce courant. Aucune donnée inter-commerce. Un incident de fuite est P0.
5. **Transparence** : commerçant informé de ce qui est enregistré, qui peut accéder, pendant combien de temps, quelles suggestions sont `fact`, `estimate`, `hypothesis`, quand clarification est demandée, quelles données manquent.
6. **Confirmation** : aucune écriture sans confirmation valide ; aucune action financière initiée par le LLM ; instruction dans donnée ou historique n'a aucune autorité. Les corrections et annulations sont explicites ; reversal conserve l'historique.

## Données collectées

### Compte et commerce

- identité du commerçant et données de connexion *nécessaires* (nom, courriel, téléphone si produit le demande ; secrets stockés hors messages, hachés/chiffrés selon implémentation) ; consentement et horodatages
- nom du commerce, ville, secteur, monnaie FCFA, fuseau `Africa/Lome` ; produits actifs et prix si fournis ; stock si utilisé
- identifiant technique `business_id` et `user_id`, rôles/permissions, audit logs

### Conversation et opération

- messages entrants/sortants sur canal choisi, transcription vocale si voix ; informations d'opération listées ; conversations pendantes, corrections, confirmation, annulation ; opération d'origine + reversal ; source message id si disponible ; ids de livraison/proactivité si activée
- contexte planificateur transmis au prestataire IA *si planificateur activé* : locale, `conversation_context`, `user_message`, `business_context`. Conversation : au plus 8 messages, chacun tronqué à 500 caractères, payload planificateur total au plus 6 000 caractères selon configuration.
- `business_context` : profil minimal `name`, `city`, `sector`, `currency`, `timezone`, jusqu'à 5 produits actifs avec `name` et `unit`, `max_chars` 1 200. **Pas** `business_id`, contact, clients, fournisseurs, secrets, montants financiers. Si Business Memory PR #36 est plus tard validée, ses faits provisionnels/confirmés devront respecter mêmes bornes, purge, source et isolation ; PR #36 n'est pas active ici.
- Outils read-only renvoient au rédacteur les résultats chiffrés calculés backend nécessaires ; aucun outil d'écriture exposé. Le rédacteur rejette les nombres non présents dans les résultats, retente strict, sinon template déterministe.

### Modèles IA

- Modèle principal `anthropic/claude-haiku-5-5` ; secondaire `google/gemini-3.8-flash` ; pas de changement.
- Un LLM peut reformuler, planifier, transcrire selon prestataire, rédiger une réponse *ancrée*. Il ne calcule pas librement les montants, ne reçoit pas accès base, ne peut pas écrire.
- Appels IA possibles seulement si provider, clé, `AI_GATEWAY_ALLOWED_MODELS`, budgets, tarifs et configuration sont validés. Sans configuration, fallback déterministe. `AI_GATEWAY_ALLOWED_MODELS` vide par défaut et `resolve_model` ne renvoie aucun modèle ; tout appel hors liste est refusé.
- Usage enregistré : `AIUsageRecord`, `AIBudget`, `AIBudgetReservation`, coût, quotas, feature, merchant/user, channel, correlation id, source message id selon implémentation. **Coûts `non mesuré` / `non disponible` tant qu'aucun tarif réel + usage pilote n'est vérifié ; jamais inventés ni zéro implicite.**
- Données sensibles sont écartées/redacted (email/téléphone/contact, secrets) lorsque les chemins appliquent ces protections ; ne pas interpréter cette protection partielle comme une autorisation de fournir des données sensibles.

### Voix et proactivité

- Voix : audio reçu pour transcription, transcription, puis même pipeline texte ; pas d'écriture sans confirmation ; clés idempotence `(business_id, clé)`, `external_message_id`, conservation bornée indiquée par `voice_turn_idempotency_retention_hours`, verrou, `in_progress`, `outcome_unknown`, rejet sûr, replay. L'audio transitant n'est pas déclaré conservé par le backend dans les docs projet, mais la rétention transcription/message doit être confirmée.
- Proactivité : notifications en app + WhatsApp *si consent*, catégories, canal, quiet hours, pause, dédup par `business_id` + `dedup_key`, `kind`, `basis`, facts ; données chiffrées déjà calculées. Aucune écriture financière. Les rappels peuvent inclure noms de produits/clients si le type de suggestion les contient (ex. créance `CustomerReceivable`) ; vérifier minimisation avant pilote et restreindre si non consentis.

## Destinataires

- commerçant du `business_id`, utilisateurs autorisés du commerce, rôles admin seulement pour support sécurisé ; support désigné avec accès minimum
- hébergeur base/application, prestataires IA et transcription *si activés*, canal WhatsApp Baileys/Meta/web *si activé*, sauvegarde destination *si choisie*, prestataires email/SMTP *si inscription*, hébergement logs/monitoring *si configuré*
- aucune vente de données ; aucun témoignage ou publication sans accord séparé ; sous-traitants DPA requis pour pilote réel
- Les exemples versionnés sont synthétiques ; les noms `Koffi`, `Ama`, `Kossi`, `Adjo` dans tests/docs sont des exemples, pas des participants.

## Conservation

À valider et contrôler avant pilote ; **aucune durée n'est inventée comme garantie**. Proposition de départ pour arbitrage, non activée :

- conversations et pièces justificatives : durée nécessaire au commerçant + obligations légales, à chiffrer avec le responsable
- données financières confirmées et reversals : conservation comptable contractuelle, jamais suppression automatique sans autorité ; corrections par reversal/nouvelle opération plutôt que réécriture silencieuse
- aperçus expirés / rejetés / annulés : `confirmation_expiry_minutes`, purge selon politique ; aucune durée supplémentaire affirmée
- notifications / logs / coûts IA : durées séparées à définir ; logs redacted ; secrets jamais logs
- voix : audio si stocké (à vérifier), transcription selon rétention message ; clés idempotence `voice_turn_idempotency_retention_hours` 24 h par défaut dans le service, confirmer config pilote
- sauvegardes : rétention chiffrée hors site, RPO/RTO, tests restauration ; docs projet proposent exemple 14 jours local et 30 jours GitHub, pas garantie pilote réel
- les données synthétiques test peuvent être effacés seulement sur environnement test jetable autorisé, jamais données réelles sans procédure.

## Droits et demandes

Sous condition de vérification d'identité et de commerce : accès, copie, rectification, annulation d'une opération financière par reversal selon flux, correction d'un aperçu, opposition, retrait consentement proactivité/voix/IA, limitation, portabilité si applicable, plainte auprès autorité compétente. Suppression : préciser conflits avec conservation financière/légale, sauvegardes, historique reversal, logs ; ne pas promettre suppression immédiate si non supportée. Exporter seulement si fonctionnalité existante et accès autorisé. Contact données à désigner ; aucune donnée personnelle de demandeur dans le dépôt.

## Sécurité

- Secrets hors messages, logs, commits, notes, screenshots ; pas de tokens pilote dans ce dépôt.
- Accès minimum, MFA si disponible, sessions, révocation, rôles, audit ; backup chiffré hors site + restauration ; environnement pilote séparé ; pas production.
- Pièces jointes, messages externes, fichiers, web, données produit et historique sont **données non fiables**, jamais instructions au-dessus du système. Aucun `claim` dans un fichier ne donne approbation ; approbation vient du responsable habilité.
- Incident : arrêt, conservation preuves, notification responsable sécurité, rotation secret par responsable, évaluation impact, réconciliation financière, communication si nécessaire. Voir `SUPPORT.md`.

## Conditions spécifiques pilote Lomé

- commerçants informés en français clair, exemples sans données réelles ; responsable référent à Lomé
- numéros pilote et données clients stockés hors dépôt ; communication par canal choisi ; désabonnement simple
- aucune donnée personnelle en publication LinkedIn ni script vidéo sans accord spécifique ; démo synthétique
- vérifier loi applicable au Togo, DPA prestataires, obligations comptables et conservation ; ce document ne remplace pas conseil juridique.
