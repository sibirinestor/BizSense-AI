# Description du pilote

## Objectif

Tester sur 10 à 15 commerçants volontaires à Lomé si BizSense AI permet d'enregistrer les opérations courantes avec confiance, comprendre les montants (y compris « 30 mille », « 1,5 million », « 2,5k », « quinze mille »), traiter plusieurs opérations dans un message, corriger sans double écriture, poser des questions chiffrées et obtenir des diagnostics sans chiffre inventé. Comparer systématiquement avec le carnet ou outil du commerçant sur une journée témoin et sur une semaine.

## Périmètre

- Ventes espèces, mobile money, crédit client, remboursement ; dépenses ; achat stock ; paiement fournisseur ; retrait personnel ; transferts internes si déjà utilisés ; correction d'une opération en attente ; annulation d'une opération déjà confirmée selon flux supporté.
- Consultations ventes, dépenses, trésorerie, créances, stock, qualité données ; diagnostic caisse, créances, dépenses, baisse d'activité, données manquantes.
- Commun web + WhatsApp *si liaison disponible* ; voix *si activée* ; proactivité *si consentie*.
- FCFA/XOF ; français principal ; vocabulaire local à documenter sans inventer une convention produit.

## Hors périmètre

- Production pour des opérations critiques ; migration automatique de données ; connexion comptable ou bancaire ; paiements sortants ; multi-devises ; multi-magasins complexes ; facturation électronique ; marge ou bénéfice si données incomplètes ; prévision présentée comme certitude ; inventaire avancé si non testé ; données sensibles non nécessaires.
- Conventions non arbitrées : **D1, D4, D5 restent ouverts** ; aucune convention comptable, nomenclature ou sémantique de dates n'est inventée. Toute divergence est consignée pour arbitrage.
- L'IA ne calcule pas « de tête » : le backend valide, calcule et écrit ; **le LLM n'écrit jamais directement**.

## Pilote fermé

- Public : 10 à 15 commerçants actifs, volontaires, à Lomé, petits commerces, disponibles 2 à 4 semaines.
- Durée recommandée : 2 semaines si les conditions de démarrage sont déjà validées ; 4 semaines pour mesurer l'usage réel. J1 session accompagnée ; J7 revue ; J14 revue ; J28 revue si pilote de 4 semaines.
- Équipe : responsable pilote, référent métier, support technique, responsable données/sécurité, propriétaire produit. Un accompagnateur n'enregistre pas à la place du commerçant sauf consentement explicite.
- Paiement : aucun achat, service, paiement ou abonnement lancé par ce kit. Coûts IA mesurés, pas supposés ; aucun prix inventé.

## Succès

Se reporter à [Indicateurs et mesure](INDICATEURS.md). Le pilote est arrêté immédiatement pour : écriture sans confirmation valide, fuite inter-commerce, perte/corruption de données, montant erroné confirmé sans détection et restauration sauvegarde impossible. Aucun statut « prêt » n'est déclaré si une anomalie financière critique reste ouverte.

## Communication

Les démos utilisent **uniquement des données synthétiques**. Aucun témoignage client, logo, chiffre de pilote, publication LinkedIn ou script vidéo n'est présenté comme une preuve réelle tant que le pilote n'a pas produit des résultats consentis. La [publication LinkedIn](LINKEDIN_POST.md) est un brouillon, pas une publication.
