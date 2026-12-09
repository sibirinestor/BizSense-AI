# Critères de sélection

## Cibler 10 à 15 commerces, pas des comptes vides

### Inclusion obligatoire

- Commerçant actif, basé à Lomé, commerce courant (alimentation, restauration simple, boutique, cosmétique, artisanat, quincaillerie légère, etc.).
- Consentement explicite, éclairé et révocable ; prêt à tester sur un périmètre non critique pendant 2 à 4 semaines.
- Au moins 3 opérations/jour en période active ; volume testable (idéalement 5 à 30 opérations/jour) ; quelques crédits clients, dépenses, achats de stock et remboursements pour mesurer les cas utiles.
- Carnet, tableur ou autre système permettant un contrôle indépendant ; disponible pour réconciliation quotidienne échantillonnée.
- Smartphone ; WhatsApp *ou* accès web ; micro disponible seulement pour le test vocal opt-in ; réseau compatible.
- Disponible pour session d'onboarding, échanges J7/J14 (et J28), remontée de bugs ; désigne un contact dans le commerce.
- Données synthétiques acceptées au départ ; données réelles seulement après validation de la politique et du consentement ; chiffres sensibles ou personnels inutiles non transmis.
- Commerce prêt à ne pas faire dépendre sa comptabilité critique du pilote ; conserve sa source financière indépendante.

### Priorité

- Montants « mille », « million », formes parlées, messages multi-opérations, corrections ; besoin de suivi des impayés ; besoin diagnostic trésorerie/dépenses ; besoin rappels ; besoin vocal.
- Diversité : type de commerce, volume, usage WhatsApp/web, habitudes de montants, présence de créances et stock.

### Exclusion

- Pas de consentement clair ; personne non décisionnaire ; données d'enfants ou santé ; secrets/identifiants dans les messages ; clientèle dont les données personnelles ne peuvent être partagées.
- Comptabilité multi-juridique, multi-devises, multi-sociétés, inventaire avancé, facturation réglementée, opérations complexes hors périmètre.
- Commerce incapable de vérifier un échantillon contre un carnet indépendant ; commerce exigeant une écriture automatique sans confirmation.
- Commerce en période critique (ouverture sans outil, clôture réglementaire imminente, données irremplaçables) ou refus de respecter les critères d'arrêt.

### Processus de sélection

1. Présenter objectifs, limites, hors périmètre, données transmises, coûts (inconnus tant qu'ils ne sont pas mesurés), risques et conditions d'arrêt.
2. Obtenir un accord écrit incluant traitement des données, publication de retours *anonymisés* si demandée séparément ; aucune publication sans consentement.
3. Vérifier qui peut consentir et qui répondra pour le commerce.
4. Créer un compte pilote séparé ; aucune donnée production migrée ; aucun secret communiqué dans un message métier.
5. Pré-remplir un planning ; fixer canal support, responsable, critères d'arrêt, propriétaire de chaque indicateur.
6. Choisir une journée témoin et une semaine de mesure ; décider si les données réelles sont autorisées.
7. Remplacer un commerçant seulement avec un volontaire éligible ; ne pas contacter de commerçant sans autorisation.

### Suivi de sélection (sans données personnelles dans le dépôt)

- code commerce anonymisé `P01` … `P15`, ville `Lomé`, type de commerce, canal, volume, contact confié hors dépôt, consentement (oui/non), restrictions, date ; ne pas stocker noms, téléphones, courriels, montants privés ni contenu de transactions dans le dépôt.
