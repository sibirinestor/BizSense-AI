# BizSense AI - Guide d'operation pilote

**Date :** 30 novembre 2026  
**Statut :** preparation locale; aucun commerçant contacte, aucun compte reel cree.  
**Reference :** `docs/PILOTE_COMMERCIAL_PROTOCOLE.md`, `docs/PILOT_TEST_PLAN.md`, `docs/CAHIER_DES_CHARGES_BIZSENSE_AI.md`.

---

## 1. Objectif

Valider la valeur et la fiabilite de BizSense AI avec un petit groupe, sans exposer production ni donnees reelles sans autorisation.

## 2. Population

- 3 a 5 commerçants volontaires, commerces de detail a Lome.
- Activites : alimentation, vetements, cosmetiques, produits divers.
- Criteres : au moins 3 operations par jour, telephone WhatsApp actif, saisie pendant 2 semaines.
- Exclusion : gestion de stock avancee, dettes fournisseurs structurees.
- Accompagnement par referent humain.
- Aucun numero WhatsApp Business officiel tant qu'il n'est pas valide.

## 3. Duree

- 2 a 4 semaines.
- Semaine 1 : prise en main accompagnee, doubles saisies tolerees.
- Semaines 2-4 : usage autonome, mesure.
- Point J7, bilan J14/J28.

## 4. Objectifs et mesures

- Facilite de prise en main.
- Comprehension commandes en langage naturel.
- Exactitude des chiffres vs carnet.
- Fiabilite : aucun doublon, aucun solde faux.
- Utilite tableaux de bord et rapports.
- Pertinence reponses assistant.
- Usage WhatsApp si active.
- Satisfaction et intention de continuer.

Mesures : `docs/PILOT_TEST_PLAN.md`. Aucune valeur inventee.

## 5. Consentement et donnees

- Consentement ecrit ou vocal enregistre avant creation compte.
- Objet : usage app, indicateurs, entretiens.
- Retrait a tout moment, sans justification, suppression sur demande.
- Aucune donnee d'un commerce visible par un autre.
- Numeros masques dans back-office jusqu'a consultation motivee et journalisee.
- Pas de donnees pilote pour entrainement modeles ni publicite.
- Donnees fictives ou autorisees seulement.

## 6. Perimetre a annoncer

**Disponible :** ventes comptant, Mobile Money, credit; depenses; creances clients; remboursements; apports/retraits; declarations; cloture journaliere; catalogue produits; rapports hebdomadaires; assistant selon provider configure; back-office.

**Non disponible :** gestion de stock; dettes fournisseurs structurees; transferts internes depuis interface marchand (assistant si active); multilingue UI (fr aujourd'hui); numero WhatsApp Business officiel.

## 7. Criteres d'arret

- Ecart financier non explique chez plus d'un commerçant.
- Perte ou duplication d'operation constatee en usage reel.
- Support injoignable plus de 48h.
- Retrait consentement.

## 8. Preparation technique requise

- Comptes de test dedies.
- Donnees fictives ou autorisees.
- Acces limites.
- Procédure de signalement.
- Procédure de suspension pilote.
- `docs/PILOTE_COMMERCIAL_PROTOCOLE.md` a respecter.
- Ne pas lancer le pilote automatiquement. <|end|><|start|>write to=assistant<|channel|>analysis<|message|>Created file successfully: docs/PILOT_OPERATIONS_GUIDE.md