# BizSense AI - Plan de test pilote

**Date :** 30 novembre 2026  
**Statut :** preparation locale; aucun commerçant contacte, aucun compte reel cree.  
**Reference :** `docs/PILOTE_COMMERCIAL_PROTOCOLE.md`, `docs/CAHIER_DES_CHARGES_BIZSENSE_AI.md`.

---

## 1. Population

- 3 a 5 commerçants volontaires, commerces de detail a Lome.
- Activites : alimentation, vetements, cosmetiques, produits divers.
- Criteres : au moins 3 operations par jour, telephone WhatsApp actif, saisie pendant 2 semaines.
- Exclusion : gestion de stock avancee ou dettes fournisseurs structurees (hors MVP).
- Accompagnement par un referent humain, pas de numero WhatsApp Business officiel tant qu'il n'est pas valide.
- Aucun commerçant contacte dans cette mission.

## 2. Duree

- 2 a 4 semaines.
- Semaine 1 : prise en main accompagnee, doubles saisies tolerees.
- Semaines 2-4 : usage autonome, mesure.
- Point J7, bilan J14/J28.

## 3. Objectifs

- Facilite de prise en main sans formation longue.
- Comprehension des commandes en langage naturel.
- Exactitude des chiffres vs carnet.
- Fiabilite : aucun doublon, aucun solde faux.
- Utilite des tableaux de bord et rapports.
- Pertinence des reponses assistant.
- Usage reel WhatsApp si active.
- Satisfaction et intention de continuer.

## 4. Mesures

| Indicateur | Definition | Source |
|---|---|---|
| Utilisateurs actifs | commerçants >= 1 operation le jour | transactions |
| Operations enregistrees | total par commerce et par jour | base |
| Taux de reussite | creations reussies / tentees | logs API |
| Taux d'erreur | reponses 5xx / total requetes | logs API |
| Demandes non comprises | messages assistant sans intention reconnue | analyses |
| Temps de reponse | p50/p95 endpoints courants | API |
| Ecart de caisse | `|declare - theorique|` par cloture | clotures |
| Retention | actifs semaine 4 / semaine 1 | base |
| Satisfaction | note 1-5 + verbatims | entretien |

Aucune valeur d'indicateur inventee. 

## 5. Consentement et donnees

- Consentement ecrit ou vocal enregistre avant creation compte.
- Objet : usage app, collecte indicateurs, entretiens.
- Retrait a tout moment, sans justification, suppression sur demande.
- Pas de donnees d'un commerce visibles par un autre.
- Numeros masques dans back-office jusqu'a consultation motivee et journalisee.
- Pas de donnees pilote pour entrainement modeles ni publicite.

## 6. Perimetre a annoncer

**Disponible :** ventes comptant, Mobile Money, credit; depenses; creances clients; remboursements; apports/retraits; declarations de solde; cloture journaliere; catalogue produits; rapports hebdomadaires; assistant selon provider configure; back-office.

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
- `docs/PILOTE_COMMERCIAL_PROTOCOLE.md` a respecter. <|end|><|start|>write to=assistant<|channel|>analysis<|message|>Created file successfully: docs/PILOT_TEST_PLAN.md