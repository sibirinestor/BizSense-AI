# Mission 12 — Scénarios de conversation WhatsApp (réalistes)

Chaque scénario est une conversation complète telle qu'un commerçant la mènerait. Les messages utilisateur sont en gras, les réponses du bot en italique (résumé). Les variantes de formulation naturelle sont notées.

## Scénario 1 — Nouveau commerçant (onboarding)

1. **« bonjour »** → *Accueil + proposition d'inscription.*
2. **« CONFIRMER »** (après lecture des conditions) → *Demande du nom du commerce.*
3. **« Boutique Awa »** → *Secteur.*
4. **« 1 »** (Alimentation) → *Ville.*
5. **« Lomé »** → *Confirmation finale + « CONFIRMER ».*
6. **« CONFIRMER »** → *Compte créé, message de bienvenue personnalisé.*

Variantes : fautes (« bonjou », « lome », « confirme »), message « annuler » à tout moment ⇒ *Inscription annulée, aucune donnée créée.*

## Scénario 2 — Vente payée en espèces

1. **« J'ai vendu 14 sacs de riz à 4 800 l'unité, payé en cash. »** → *Aperçu de la vente + boutons Confirmer/Modifier/Annuler.*
2. **« 1 »** → *✅ Vente enregistrée. Solde caisse mis à jour.*

Variantes : « jai vendu 14 sac riz 4800 cash », « 14 sacs riz à 4800, réglé en espèces », « vente 14 sacs riz 4800 le client a payé comptant ».

## Scénario 3 — Vente payée par Mobile Money

1. **« J'ai vendu 3 téléphones à 45 000, payé par Mobile Money. »** → *Aperçu.*
2. **« confirmer »** → *✅ Vente enregistrée. Solde Mobile Money mis à jour.*

Variantes : « momo », « flooz », « tmoney », « mobile money ».

## Scénario 4 — Vente partiellement payée

1. **« J'ai vendu 14 sacs de riz à 4 800 l'unité. Le client a réglé 30 000 en cash. Il s'appelle Moussa. »** → *Aperçu avec montant payé 30 000, reste 37 200 FCFA, client Moussa.*
2. **« 1 »** → *✅ Vente enregistrée, crédit client Moussa créé.*

Variantes : « a versé 30000 », « a donné 30 000 cash », « a payé 30 000 sur 67 200 ».

## Scénario 5 — Vente à crédit

1. **« Kossi me doit 10 000. »** → *Aperçu crédit client Kossi.*
2. **« oui »** → *✅ Crédit enregistré.*

Variantes : « Kossi a pris 10 000 à crédit », « vente 10 000 à crédit pour Kossi ».

## Scénario 6 — Dépense

1. **« J'ai payé 1 500 pour le transport. »** → *Aperçu dépense.*
2. **« 1 »** → *✅ Dépense enregistrée. Solde caisse diminué.*

Variantes : « transport 1500 cash », « dépense 1500 transport », « j'ai dépensé 1500 pour le transport ».

## Scénario 7 — Remboursement

1. **« Kossi m'a remboursé 5 000. »** → *Aperçu remboursement.*
2. **« confirmer »** → *✅ Remboursement enregistré. Crédit Kossi réduit.*

## Scénario 8 — Transfert interne

1. **« J'ai transféré 20 000 du cash vers Mobile Money. »** → *Aperçu transfert.*
2. **« 1 »** → *✅ Transfert enregistré. Soldes mis à jour.*

## Scénario 9 — Consultation de solde

1. **« Quel est mon solde ? »** → *Solde caisse + Mobile Money + total, sans écriture.*

Variantes : « combien j'ai en caisse ? », « mon solde ? », « combien il me reste ? ».

## Scénario 10 — Bilan quotidien

1. **« Bilan du jour »** / **« résumé du jour »** → *Ventes, dépenses, encaissements, crédits du jour.*

## Scénario 11 — Bilan hebdomadaire

1. **« Bilan de la semaine »** / **« comment se porte mon commerce cette semaine ? »** → *Résumé hebdomadaire + comparaison.*

## Scénario 12 — Analyse de trésorerie

1. **« Comment se porte mon commerce ? »** → *Analyse factuelle (ventes, dépenses, marge, alertes).*

## Scénario 13 — Correction

1. **« opération 1 montant 5000 »** (sur un aperçu en attente) → *Montant corrigé, nouvel aperçu.*

## Scénario 14 — Annulation

1. **« annuler »** (sans opération en attente) → *« Aucune opération en attente. »*
2. **« annuler la dernière opération »** → *Demande de confirmation de l'annulation.*
3. **« 1 »** → *✅ Opération annulée, soldes recalculés.*

## Scénario 15 — Conversation ambiguë / clarification

1. **« j'ai vendu du riz »** → *« Combien de sacs et à quel prix ? »*
2. **« 14 sacs à 4800 »** → *Aperçu.*
3. **« 1 »** → *✅ Vente enregistrée.*

## Scénario 16 — Proactivité

1. **« conseils »** / **« alertes »** / **« fais-moi le point sur mon commerce »** → *Suggestions data-grounded (stock faible, créances, baisse des ventes, dépenses inhabituelles, etc.).*
2. **« notifications on »** → *Consentement proactif activé.*
3. **« notifications off »** → *Consentement désactivé, aucune alerte créée.*

## Scénario 17 — Messages courts et fautes

- **« vendu 5000 »**, **« depense 1500 transport »**, **« solde ? »**, **« annul »**, **« aid »**, **« menu »**.
- Fautes courantes : « jai vendu », « reglé », « encaissé », « mobil money ».

## Scénario 18 — Refus et erreurs

- Montant négatif : **« J'ai vendu -5000 »** → *« Le montant ne peut pas être négatif. Rien n'a été enregistré. »*
- Texte vide / message vocal : *message de repli / transcription non disponible.*
- Numéro non mappé : onboarding proposé, aucune donnée créée sans confirmation.

## Observations

- Les clarifications sans pending sont fusionnées avec le message précédent (portage Mission 11) : le bot ne repart pas de zéro.
- Aucune écriture sans confirmation explicite (1/confirmer/oui/ok).
- Idempotence : un doublon WhatsApp ne crée pas de doublon en base.
PY