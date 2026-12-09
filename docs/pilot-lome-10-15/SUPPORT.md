# Support pilote

## Contacts

| Rôle | Responsable | Canal sécurisé | Horaires | Escalade |
|---|---|---|---|---|
| Référent pilote | à désigner | à désigner, hors contenu transaction | à désigner | responsable produit |
| Support technique | à désigner | à désigner | à désigner | responsable technique |
| Finance / données exactes | à désigner | à désigner | à désigner | arbitrage métier |
| Données / sécurité | à désigner | canal incident dédié | permanence pour incident critique | responsable sécurité |
| Arbitrage D1/D4/D5 | humain désigné | documentaire | à désigner | propriétaire produit |

**Aucun engagement de temps de réponse ou de disponibilité n'est promis ici.** Les horaires et SLA seront publiés seulement après accord.

## Critères d'arrêt immédiat (critère d'arrêt)

Stopper les écritures et le pilote si :

1. **Une écriture sans confirmation valide** a eu lieu, ou une confirmation d'une opération incomplète/incorrecte a permis une écriture erronée.
2. **Montant financier inventé ou erroné confirmé**, doublon, perte, type/paiement/date/catégorie fausse matérielle, opération attribuée au mauvais commerce, reversal incorrect, total incohérent.
3. **Fuite inter-commerce** : données, montants, noms, produits, conversation, contexte ou résultats d'un commerce visibles pour un autre.
4. **Perte/corruption de données** ou impossibilité de retrouver une opération confirmée.
5. **Anomalie financière critique non résolue** (écart caisse, créance fausse, solde impossible, reversal incohérent, écart source).
6. **Sauvegarde indisponible ou restauration impossible**, destination non sécurisée, absence de sauvegarde récente.
7. **Sécurité** : secret exposé, accès non autorisé, instruction malveillante dans une donnée ayant modifié le comportement, injection, message envoyé à un tiers inattendu.
8. **Coût IA hors plafond**, appel non tracé, modèle non autorisé, coût inconnu traité comme zéro, absence de budget où il est requis.
9. **Indisponibilité** empêchant vérification d'une opération sans risque de double écriture.

Toute suspicion critique est traitée comme incident jusqu'à preuve contraire. Ne pas « tester » sur une opération réelle pour reproduire. Préserver les preuves, bloquer les nouvelles écritures, notifier le responsable, ne pas restaurer/supprimer/corriger sans autorisation et procédure. Ne pas déclarer `READY FOR CLOSED PILOT`.

## Triage

| Niveau | Définition | Action |
|---|---|---|
| **P0 critique** | écriture non confirmée, montant faux confirmé, perte, fuite, indisponibilité sauvegarde, incident sécurité, doublon financier | arrêt immédiat, conserver preuves, notifier responsable, procédure incident |
| **P1 majeur** | fonction cœur inutilisable, diagnostic trompeur, donnée manquante systématique, correction impossible, voix/proactivité cœur opt-in cassée | corriger avant pilote élargi ; contournement sûr documenté |
| **P2 mineur** | formulation peu claire, friction, catégorie secondaire, cas hors périmètre, suggestion | planifier si non bloquant |
| **Info** | question, usage, limitation connue non critique | documenter |

### Qualifier

1. Canal web / WhatsApp / voix ; commerce anonymisé P__ ; période ; version/commit ; environnement pilote.
2. Reproduction minimale **avec données synthétiques** ; numéro de ligne ; type `cash_sale`, `expense`, `credit_sale`, `customer_repayment`, `stock_purchase`, `supplier_payment`, `internal_transfer`, `personal_withdrawal`, `owner_contribution`, etc.
3. Message reformulé sans noms, numéros, montants privés ni contenu client ; exemple `J'ai vendu 30 mille cash`.
4. Montant attendu vs affiché **seulement si consenti et nécessaire**, hors dépôt ; type + moyen + date + période + catégorie ; opération 1/2 ; ids techniques non sensibles.
5. Étapes : aperçu, correction, confirmation, historique, reversal, rafraîchissement, rejeu ; écran/screenshot **nettoyé** ; logs redacted.
6. La source carnet/BizSense ; donnée manquante vs zéro vs incohérence ; opération déjà confirmée vs en attente ; reversal existant.
7. Impact : montant bloqué, opération écrite, confiance, nombre commerçants ; contournement sûr.
8. Pour diagnostic : kind, période, chiffre contesté vérifié, source, `business_id` non demandé au LLM, données manquantes, cause vs hypothèse.
9. Pour voix : audio synthétique ou consenti, transcription reformulée, clarification, état aperçu, clé idempotence connue ; pas de renvoi automatique.

## Scénarios type

### Montant incompris

Demander reformulation `montant 30000`, `montant 1,5 million`, `montant vingt mille`. Ne pas valider l'aperçu. Si opération confirmée erronée, passer P0. Ne pas ajuster le carnet sans réconciliation.

### Opération manquante ou dupliquée

Rechercher aperçu expiré, deux confirmations, rejeu vocal, opération multi-op partielle, `ambiguous_amounts`, reversal + originale + remplacement. Vérifier historique. Ne pas insérer/supprimer directement en base. Annulation sécurisée ou procédure reversal selon type ; responsable humain décide.

### Chiffre incohérent

Comparer période, fuseau `Africa/Lome`, statut `confirmed`, type, reversal, créances `outstanding_amount`, stock source, données manquantes, bornes. Si impossible, P0/P1 selon impact. Ne pas présenter une hypothèse comme cause prouvée.

### Clarification en boucle

Identifier information réellement manquante : type, montant, paiement, client, fournisseur, source/destination transfert, date, opération N. Répondre court. Si format devrait être compris, journaliser formulation anonymisée comme candidat corpus ; pas de convention inventée.

### WhatsApp indisponible

Continuer web pilote si autorisé. Vérifier `linked`, appairage hors message, permissions, numéro pilote, fenêtre, réseau, doublon externe. Aucun rejeu financier sans vérifier historique. `linked:false` documenté, pas contourné.

### Voix

Retenter en texte pour vérifier contenu, pas renvoyer audio automatiquement. Vérifier transcription, montant, nom, paiement, date, confirmation. En cas `in_progress`, `outcome_unknown`, timeout ou clé réutilisée, **ne pas renvoyer** ; vérifier historique puis nouvelle clé seulement après procédure et confirmation qu'aucune écriture n'a eu lieu. Voir `app/services/voice_turn_service.py` invariants.

### Proactivité

Vérifier `whatsapp_consent`, catégories, canal, quiet hours, `paused_until`, dédup `m9`, suggestion `fact` / `estimate` / `hypothesis`, donnée source. Une alerte ne justifie pas écriture. Désactiver. Si notification incorrecte, vérifier période et source avant correctif.

### Limitation connue

D1/D4/D5 ouverts, Business Memory PR #36 non fusionnée, Bot WhatsApp `linked:false`, production non redéployée, migration production interdite, backup opérationnel offsite non validé, données pilote non démarrées. Ne pas représenter comme bug déjà résolu.

## Confidentialité incident

- Ne pas demander ni accepter mot de passe, token, clé IA, secret Meta/Baileys, numéro pièce d'identité, données bancaires, données de santé, données client inutiles.
- Canal support séparé, accès minimum, pseudonymisation, conservation temporaire, purge des logs/screenshots, revocation si secret exposé.
- Les logs applicatifs doivent être redacted ; contenu message métier et noms client ne sont pas nécessaires au support.
- Si un secret a été transmis, ne pas le recopier ; notifier sécurité ; rotation seulement par responsable autorisé, jamais modifier secrets production dans cette mission.

## Livrable incident

- timeline, première détection, preuve, scope, commerces potentiels, opérations potentiellement affectées, données exposées, chiffres à réconcilier
- actions immédiates, contournement sûr, communication consentie, responsables
- cause racine *prouvée* vs hypothèses ; correctif + test régression ; restauration/sauvegarde si nécessaire
- réconciliation source vs BizSense ; liste anomalies ouvertes ; conditions de reprise ; **pas `READY` tant que blocage non résolu**
