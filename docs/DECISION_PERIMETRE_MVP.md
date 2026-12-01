# Décision de périmètre — MVP BizSense AI

**Date :** 29 novembre 2026
**Référence produit :** contribution du Product Lead, Phase 2 — 24 novembre 2026
**Équipe :** Équipe 6 — RodiumAI Bootcamp, Cohorte 1
**Statut :** décision appliquée au code, en attente de validation du Team Lead

## 1. Décision

Le MVP BizSense AI est recentré sur une seule promesse :

> **« Comprendre mon argent en une semaine. »**

Le produit n'est pas un ERP ni un logiciel complet de gestion commerciale. Le
développement des modules **Stocks** et **Fournisseurs** est arrêté pour la
Phase 3 et reporté hors MVP. Aucun nouveau développement ne doit être engagé
sur ces sujets avant validation explicite du Product Lead.

## 2. Périmètre fonctionnel officiel

### Opérations financières prises en charge

1. Vente encaissée en espèces (`cash_sale`).
2. Vente encaissée en Mobile Money (`mobile_money_sale`).
3. Vente à crédit (`credit_sale`, via le parcours dédié des ventes).
4. Remboursement reçu d'un client (`customer_repayment`, via les créances).
5. Dépense professionnelle (`expense`).
6. Frais Mobile Money (dépense, catégorie « frais mobile money », suivie
   séparément dans le bilan).
7. Retrait personnel (`personal_withdrawal`).
8. Transfert interne caisse ↔ Mobile Money (`internal_transfer`).

### Comptes et rapprochement

- Deux comptes : **Caisse** et **Mobile Money**.
- Solde de départ déclaré avec date d'effet.
- Soldes théoriques (attendus) calculés par le backend.
- Soldes réels déclarés par le commerçant, distincts des montants vérifiés.
- Rapprochement hebdomadaire :
  `argent attendu = solde de départ + ventes encaissées + remboursements reçus
  − dépenses − frais − retraits personnels`.
- Écart = argent réel déclaré − argent attendu.
- Un transfert interne ne modifie jamais le total de trésorerie.
- Une vente à crédit n'augmente pas l'argent disponible avant encaissement.
- Les créances clients restent affichées séparément.

### Bilan hebdomadaire

Le bilan expose la période, l'argent attendu, l'argent réel déclaré, la caisse
et le Mobile Money séparément, l'écart, les ventes à crédit, les remboursements,
les dépenses, les retraits personnels, les causes possibles et les questions de
contrôle.

Trois statuts sont obligatoires et déjà servis par
`GET /api/reports/weekly-summary` : **COMPLET**, **PARTIEL**, **INSUFFISANT**.
Un résultat partiel ou insuffisant n'est jamais présenté comme exact.

## 3. Ce qui est conservé

- Moteur financier validé : transactions, comptes, soldes, clôtures,
  corrections tracées, annulations par écriture inverse.
- Rapprochement hebdomadaire et rapport détaillé.
- Créances clients et remboursements.
- Assistant conversationnel WhatsApp (extraction déterministe, aperçu,
  confirmation obligatoire, réponses chiffrées).
- Canal Web complet et canal WhatsApp simulé ; Cloud API configurable.
- Catalogue produits existant, utile aux ventes (hors gestion de stock).
- Super Admin existant, non étendu par cette mission.

## 4. Ce qui est arrêté ou reporté hors MVP

- Gestion de stock (quantités, seuils, mouvements, alertes).
- Fournisseurs, dettes fournisseurs et paiements fournisseurs.
- Toute intégration de ces modules dans les menus, les parcours marchands,
  l'assistant IA ou les démonstrations.

Le lot correspondant n'est **pas supprimé** : il est conservé, isolé et non
exposé (voir `docs/RAPPORT_REALIGNEMENT_MVP.md`).

## 5. Règles de préservation

Interdits maintenus pour la suite :

- supprimer les fichiers, modèles, schémas, services, tests ou la migration du
  lot 0026 ;
- annuler ou réécrire des migrations validées (0021 à 0025) ;
- reset, clean, rebase ou merge destructif ;
- écraser les travaux locaux ou ceux d'agents parallèles ;
- modifier la production, accéder à Neon ou Render, exposer des secrets ;
- commit, push ou déploiement sans demande explicite.

## 6. Canaux

Le site public expose le point d'entrée WhatsApp officiel
(`+228 73 39 40 50`, lien `wa.me`). **Le canal automatisé reste déclaré « en
attente de configuration Meta »** tant que `WHATSAPP_PHONE_NUMBER_ID`,
`WHATSAPP_BUSINESS_ACCOUNT_ID`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_VERIFY_TOKEN`
et `WHATSAPP_APP_SECRET` ne sont pas configurés et testés en conditions réelles.
Un lien `wa.me` n'est pas un bot opérationnel.

## 7. Critère de sortie de la Phase 3

Le MVP est considéré aligné lorsque :

1. les huit opérations ci-dessus sont enregistrables par WhatsApp et par le Web ;
2. une semaine complète fictive produit un bilan COMPLET avec un écart calculé ;
3. une semaine incomplète produit PARTIEL ou INSUFFISANT, jamais COMPLET ;
4. l'assistant ne réalise aucune écriture sans confirmation explicite ;
5. les tests backend et frontend passent, sans régression des invariants
   financiers ;
6. les écarts entre la proposition produit et l'implémentation sont documentés.
