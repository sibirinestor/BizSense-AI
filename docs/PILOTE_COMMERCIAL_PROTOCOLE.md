# BizSense AI — Protocole de pilote commercial

Document de préparation. **Aucun commerçant n'a été contacté et aucun compte réel
n'a été créé** pendant cette mission : le lancement suppose l'accord explicite des
responsables du projet.

---

## 1. Population

- **3 à 5 commerçants volontaires**, commerces de détail à Lomé.
- Activités visées : alimentation générale, vêtements, cosmétiques, produits divers.
- Critères d'inclusion : au moins 3 opérations par jour (ventes/dépenses), un
  téléphone WhatsApp actif, capacité à saisir les opérations pendant 2 semaines.
- Critère d'exclusion : besoin de gestion de stock avancée ou de dettes fournisseurs
  structurées — ces modules ne sont **pas** disponibles aujourd'hui.
- Chaque commerçant est accompagné par un référent joignable (humain), pas par un
  numéro WhatsApp Business officiel tant qu'il n'est pas validé.

## 2. Durée

- **2 à 4 semaines**, avec un point de mi-parcours à J7 et un bilan à J14/J28.
- Semaine 1 : prise en main accompagnée, doubles saisies tolérées (carnet + application).
- Semaines 2–4 : usage autonome, mesure des indicateurs.

## 3. Objectifs

1. Facilité de prise en main sans formation longue.
2. Compréhension des commandes formulées en langage naturel.
3. Exactitude des chiffres affichés par rapport au carnet du commerçant.
4. Fiabilité des opérations (aucun doublon, aucun solde faux).
5. Utilité perçue des tableaux de bord et des rapports.
6. Pertinence des réponses de l'assistant.
7. Utilisation réelle de WhatsApp (si activé) et compréhension des messages.
8. Satisfaction générale et intention de continuer.

## 4. Indicateurs mesurables

| Indicateur | Définition | Source |
| --- | --- | --- |
| Utilisateurs actifs | commerçants ayant ≥ 1 opération le jour | base (transactions) |
| Opérations enregistrées | nombre total par commerce et par jour | base |
| Taux de réussite des opérations | créations réussies / tentées | logs API |
| Taux d'erreur | réponses 5xx / total des requêtes | logs API |
| Demandes non comprises | messages assistant sans intention reconnue | base (analyses) |
| Temps de réponse | p50/p95 des endpoints courants | mesure API |
| Écart de caisse | |déclaré − théorique| par clôture | base (clôtures) |
| Rétention | commerçants actifs en semaine 4 / semaine 1 | base |
| Satisfaction | note 1–5 + verbatims au bilan | entretien |

Aucune valeur d'indicateur n'est fournie ici : elles seront mesurées, pas inventées.

## 5. Collecte de feedback

- **Entretien initial (20 min)** : activités, habitudes de saisie, attentes.
- **Journal de bord hebdomadaire** : 3 questions fermées + 1 question ouverte.
- **Observation guidée** : le référent regarde une saisie complète sans intervenir.
- **Bilan final (30 min)** : satisfaction, écarts constatés, fonctionnalités manquantes.

Outils : formulaire simple (papier ou formulaire web), une fiche par commerçant,
agrégation manuelle. Ne pas collecter de données personnelles inutiles.

## 6. Consentement et données

- Consentement écrit (ou vocal enregistré avec accord) avant toute création de compte.
- Objet : usage de l'application, collecte des indicateurs ci-dessus, entretiens.
- Droit de retrait à tout moment, sans justification, avec suppression des données
  du pilote sur demande.
- Aucune donnée d'un commerce n'est visible par un autre commerce (vérifié par tests).
- Les numéros de téléphone restent masqués dans le back-office jusqu'à une
  consultation motivée et journalisée.
- Les données du pilote ne servent ni à l'entraînement de modèles ni à la publicité.

## 7. Périmètre fonctionnel à annoncer honnêtement

**Disponible** : ventes (comptant, Mobile Money, crédit), dépenses, créances clients
et remboursements, apports/retraits propriétaire, déclarations de solde, clôture
journalière, catalogue produits (nom, catégorie, prix), rapports hebdomadaires,
assistant conversationnel (selon fournisseur configuré), back-office d'administration.

**Non disponible** : gestion de stock (quantités, mouvements, alertes), dettes
fournisseurs structurées, transferts entre comptes depuis l'interface commerçant
(seulement via l'assistant quand il est activé), multilingue de l'interface
(aujourd'hui en français uniquement), numéro WhatsApp Business officiel.

## 8. Critères d'arrêt ou de report

- Écart financier non expliqué entre l'application et le carnet chez plus d'un commerçant.
- Perte ou duplication d'opération constatée en usage réel.
- Impossibilité de joindre le support pendant plus de 48 h.
- Retrait du consentement par un commerçant.

## 9. Après le pilote

Décision documentée : poursuivre, corriger puis prolonger, ou arrêter. Les
corrections issues du pilote passent par les mêmes invariants financiers
(`financial_rules.py`, atomicité, idempotence, audit) que le reste du produit.
