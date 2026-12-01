# Statut multilingue de l'assistant

**Date :** 2026-11-30  
**Principe :** aucune langue n'est annoncée opérationnelle sans tests réels. Le moteur financier reste indépendant de la langue.

## Synthèse

| Langue | Code | Détection de commande | Préférence persistée | Aide/menu | Compréhension financière | Réponses chiffrées | Statut |
|---|---|---|---|---|---|---|---|
| Français | `fr` | Oui | Oui | Oui | Oui, règles déterministes | Oui | **Validé localement** |
| Anglais | `en` | Oui | Oui | Oui | Non validée pour les écritures | Consultations en lecture seule | **Fondation partielle** |
| Éwé | `ewe` | Commande reconnue | Oui | Non | Non | Non | **Indisponible** |
| Mina | `mina` | Commande reconnue | Oui | Non | Non | Non | **Indisponible** |

**Éwé et Mina sont deux langues distinctes.** Elles ne sont jamais fusionnées dans les préférences, les statistiques ni les réponses.

## Français

Le français est la langue de référence :

- extraction déterministe des opérations ;
- questions de clarification ;
- aperçus et confirmations ;
- réponses de solde, ventes, dépenses et bilan ;
- erreurs et messages d'onboarding.

Les tests phase 2, 3, 8 et les tests financiers couvrent ce parcours. Aucune régression de langue n'est revendiquée au-delà de ces tests.

## Anglais

Implémenté et testé :

- commandes explicites : « Switch to English. », « Speak English. », « Reply in English. » ;
- préférence enregistrée dans `users.preferred_locale` ;
- aide, menu, salutations et remerciements en anglais ;
- consultations en lecture seule : ventes, dépenses, soldes ;
- confirmation `yes` et annulation `no` d'un aperçu existant ;
- message explicite indiquant que les aperçus et confirmations financiers restent en français.

Non implémenté / non revendiqué :

- extraction déterministe des écritures en anglais (« I sold… », « I paid… ») ;
- questions de clarification en anglais ;
- aperçus, confirmations et rapports financiers produits en anglais ;
- analyse IA en anglais ;
- bilan hebdomadaire et explication d'écart en anglais ;
- validation par des locuteurs ou un corpus de référence.

Conséquence : un utilisateur qui écrit une vente en anglais peut obtenir une réponse française ou un fallback. Les consultations anglaises sont fiables parce qu'elles lisent les mêmes agrégats backend, mais elles ne constituent pas une prise en charge complète.

## Éwé

Aucune ressource linguistique validée n'est présente dans le dépôt.

Implémenté :

- reconnaissance d'une commande explicite (`ewe`, `éwé`, `eve`, `évé`) ;
- enregistrement séparé de la préférence `ewe` ;
- réponse honnête indiquant que la langue n'est pas prise en charge ;
- aucune écriture financière déclenchée par la commande.

Non implémenté :

- détection automatique fiable ;
- lexique commercial et financier validé ;
- compréhension ou génération de réponses ;
- tests avec des locuteurs natifs ;
- voix.

## Mina

Aucune ressource linguistique validée n'est présente dans le dépôt. Le Mina (Gen) est reconnu via `mina`, `min`, `gen`, `gé`, `gé-mina`.

Implémenté :

- reconnaissance d'une commande explicite ;
- enregistrement séparé de la préférence `mina` ;
- réponse honnête : la langue n'est pas prise en charge, le français reste utilisé pour éviter une erreur de montant ;
- aucune écriture financière déclenchée par la commande.

Non implémenté :

- détection automatique fiable ;
- lexique commercial et financier validé ;
- chiffres et termes financiers relus par des natifs ;
- tests de compréhension/génération ;
- voix.

## Règles de sécurité linguistique

1. La langue ne modifie jamais une règle financière, un montant ou une confirmation.
2. Une commande de langue ne doit pas être confondue avec une opération contenant un montant.
3. Une préférence non validée est enregistrée mais ne doit pas être présentée comme un support complet.
4. Les montants restent calculés par le backend, dans toutes les langues.
5. Éwé et Mina ne sont jamais comptés ensemble.
6. Le corpus M5 de référence n'est ni modifié ni rouvert.

## Prochaines étapes pour l'anglais

1. Constituer un corpus anglais de 30 à 50 messages commerciaux avec montants, dates, moyens de paiement et ambiguïtés.
2. Étendre l'extracteur déterministe avec des synonymes anglais, sans changer les règles métier.
3. Traduire les questions de clarification et les aperçus avec des tests de non-régression.
4. Faire relire les sorties par un locuteur anglophone.
5. Ne déclarer l'anglais opérationnel qu'après tests d'écriture, de refus et d'isolation.

## Prochaines étapes pour l'Éwé et le Mina

1. Identifier des locuteurs natifs distincts pour chaque langue.
2. Définir les termes financiers non traduisibles (FCFA, Mobile Money, crédit, remboursement).
3. Construire un corpus de test validé, séparé du corpus M5.
4. Tester reconnaissance, compréhension et génération séparément.
5. Documenter les limites avant toute activation.
