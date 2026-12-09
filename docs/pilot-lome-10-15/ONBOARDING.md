# Onboarding — session accompagnée (45 à 60 min)

## 1. Cadre (5 min)

- Rappel : pilote fermé, **rien sans confirmation explicite**, aucune vente/dépense/remboursement/stock créé par l'IA sans validation du commerçant.
- FCFA ; montants positifs exacts ; aucun chiffre inventé ; clarification si montant, type, moyen de paiement, client ou date manque ; correction avant ou après confirmation selon flux.
- Source financière indépendante conservée ; pas de production ; pas de migration ; limites D1/D4/D5 et données manquantes.
- Séparation consentement opérationnel / consentement données / consentement proactivité / consentement voix / publication marketing.

## 2. Compte et canaux (10 min)

1. Créer ou récupérer le compte pilote pour le commerçant **sans partager ses identifiants** ; aide ne permet pas à l'accompagnateur de prendre le compte.
2. Renseigner nom du commerce, ville, secteur, monnaie FCFA, fuseau `Africa/Lome`, produits courants *synthetiques ou consentis*. Ne pas renseigner de données client inutiles.
3. Vérifier `business_id` côté serveur non demandé au modèle ; aucun `business_id` dans un message.
4. Tester web ; tester WhatsApp seulement si liaison `linked`, sinon documenter `linked:false`. Aucun appairage Meta/Baileys forcé ; aucun message réel à un tiers.
5. Proactivité : expliquer messages possibles et désactivation `Rappels → Désactiver` ; laisser `whatsapp_consent=false` par défaut. Voix : expliquer qu'une transcription reste soumise à confirmation ; test synthétique.

## 3. Première opération simple (8 min)

Message : `J'ai vendu 25 000 cash aujourd'hui`. Vérifier : type vente, montant `25 000`, FCFA, moyen `cash`, date, aperçu ; **rien n'est écrit avant `1` / `oui` / `confirmer`** ; répondre `1`. Vérifier ligne + montant + statut + historique.

Commandes d'aperçu : `1` / `oui` confirmer ; `2` / `modifier` ; `3` / `annuler`. Correction en attente exemples : `montant 30 000`, `catégorie transport`, `moyen cash`, `opération 2 montant 5000`. Annuler une opération déjà confirmée : `annuler la dernière opération`, puis motif et confirmation du flux demandé ; jamais une simple correction de montant sur une écriture déjà écrite.

## 4. Montants et clarifications (8 min)

- `30 mille`, `30 000`, `trente mille`, `50 mille`, `100 mille`, `1,5 million`, `2,5k`, `quinze mille`, `douze mille cinq cents`, `un million cinq cent mille`.
- Explications : « 30 mille » = `30 000`, pas 30 ; « 1,5 million » = `1 500 000` ; « 2,5k » = `2 500`. N'utiliser que des exemples confirmés contre la démo.
- Ne pas remplacer une clarification par une supposition ; répondre au montant / type / paiement / client / date demandé.
- Expenses exemples : `J'ai payé 2 000 de transport en cash`, `Dépense loyer 15 000 cash`, `J'ai payé l'électricité 7 000 cash`.

## 5. Multi-opérations (8 min)

Exemple mission (avec paiement explicite pour rendre chaque opération confirmable) :

`Hier j'ai vendu 30 mille cash, payé 2 mille de transport cash et Koffi m'a remis 5 mille cash sur sa dette.`

Vérifier 3 opérations distinctes : vente `30 000`, dépense transport `2 000`, remboursement `5 000` de Koffi, toutes datées d'hier ; aucune perte ; aucun doublon ; paiements manquants -> clarification ; `opération 2 montant 3000`. Confirmation pour l'ensemble seulement après revue ligne à ligne.

## 6. Consultation et diagnostic (8 min)

Questions : `Combien ai-je vendu cette semaine ?`, `Quelles sont mes principales dépenses ?`, `Quelles créances sont en retard ?`, `Pourquoi ma caisse baisse cette semaine ?`, `Pourquoi mes dépenses augmentent ?`, `Est-ce que mes données sont fiables ?`. Vérifier période, chiffres contre échantillon, « donnée manquante », «hypothèse à vérifier», confiance, limites, action. Aucun diagnostic ne doit présenter une cause comme prouvée.

## 7. Correction, annulation, données manquantes (6 min)

- Scénario : saisir une dépense transport `2 000`, répondre `2`, `montant 3 000`, vérifier total et catégorie, puis `3` annuler l'aperçu si choisi. Sur opération confirmée, tester annulation sécurisée par **reversal**, sans suppression de l'historique.
- Scénario incomplet : `J'ai vendu 30 mille` -> paiement cash/mobile money demandé ; `Vente à crédit 5000` -> client demandé ; `J'ai vendu -5000 cash` -> rejet ; `J'ai vendu 5000 ou 6000 cash` -> clarification.
- Journaliser les formulations non comprises *sans données client* ; ne pas auto-apprendre une convention financière.

## 8. Suivi (5 min)

- Fixer identifiant anonymisé P01…P15 ; formulaire pré-pilote ; rappels J7/J14/J28 ; contact support ; fichier `PILOT_JOURNAL_TEMPLATE` hors dépôt ou saisie anonymisée.
- Rappel : ne pas mettre secrets, numéros de pièce d'identité, données bancaires, santé, mots de passe, tokens ni données client non nécessaires.
- Échéance consentement ; procédure désactivation, export/suppression *si supporté* ; procédure incident.

## Checklist accompagnateur

- [ ] consentement et limites signés ; canal support désigné
- [ ] compte pilote séparé ; données synthétiques testées
- [ ] règles confirmation/correction démontrées
- [ ] opération simple, montant oral, multi-op, diagnostic testés
- [ ] proactivité et voix laissés désactivés sauf opt-in
- [ ] journée témoin et semaine mesure planifiées
- [ ] sauvegarde/restauration pilote validée avant données réelles
- [ ] D1/D4/D5 et données manquantes notés, pas arbitrés en silence
