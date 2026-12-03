<div class="cover">
  <div class="brand">
    <div class="mark">B</div>
    <div class="brandname">RODIUM AI · ÉQUIPE 6</div>
  </div>
  <div class="kicker">Document de référence du projet</div>
  <h1>BizSense AI</h1>
  <div class="subtitle">Cahier des charges fonctionnel et technique</div>
  <div class="rule"></div>
  <div class="meta">
    <b>Organisation :</b> Rodium AI<br>
    <b>Équipe :</b> Team 6 - BizSense AI<br>
    <b>Nature du document :</b> Cahier des charges fonctionnel et technique<br>
    <b>Version :</b> 1.1 - consolidation technique et passation<br>
    <b>Date de rédaction :</b> 30 novembre 2026<br>
    <b>Statut :</b> Document de référence du projet - soumis à validation du Team Lead pour les points ouverts
  </div>
  <div class="footer">
    <span>BizSense AI - Comprendre mon argent en une semaine</span>
    <span>Rodium AI · Team 6</span>
  </div>
</div>

<!-- TOC -->

> **Convention de lecture.** Ce document distingue explicitement cinq niveaux de maturité, afin qu'aucune capacité envisagée ne soit présentée comme développée :
>
> | Statut | Signification |
> |---|---|
> | **Opérationnel** | Implémenté, testé localement et utilisable avec la configuration actuelle. |
> | **Partiel** | Une partie seulement du parcours est disponible ; la limite est documentée. |
> | **Implémenté - à valider** | Présent dans le dépôt (arbre de travail), testé de façon ciblée, mais non validé en production ou soumis à une décision. |
> | **Conditionnel** | Nécessite une clé, un fournisseur, un identifiant ou une configuration explicitement activée. |
> | **Envisagé / à valider** | Orienté ou documenté, sans implémentation confirmée. Aucune date ni engagement. |
> | **Indisponible / hors périmètre** | Non implémenté, ou volontairement exclu du MVP. |
>
> Les mentions « À confirmer » signalent une information absente du dépôt ; elles sont reprises dans l'annexe « Décisions restant à prendre ». Aucun chiffre de marché, résultat financier, partenariat, client, performance ou coût réel n'a été introduit par rédaction.

# Partie I - Présentation générale

## 1. Contexte

Au Togo, et notamment à Lomé, de nombreux petits commerces de détail - alimentation générale, vêtements, cosmétiques, produits divers - sont gérés au quotidien avec des outils simples : cahiers, feuilles Excel, carnet de caisse et historiques de paiement Mobile Money. Ces supports sont utiles mais dispersés : ils ne donnent pas, à la fin de la journée ou de la semaine, une réponse immédiate et fiable à la question « combien d'argent est réellement disponible ? ».

Le commerçant doit reconstituer manuellement les ventes encaissées, les ventes à crédit, les dépenses, les frais d'opérateur, les retraits personnels et les transferts entre caisse et Mobile Money. Cette reconstitution est d'autant plus difficile que les paiements arrivent par des canaux différents et que les habitudes de saisie varient d'un commerce à l'autre.

BizSense AI s'inscrit dans ce contexte : il ne s'agit pas de remplacer le commerçant ni d'imposer une comptabilité lourde, mais de rendre lisible une information qui existe déjà, de manière progressive et vérifiable.

## 2. Présentation du projet

BizSense AI est une solution intelligente d'assistance à la gestion financière des petits commerces, développée par la Team 6 dans le cadre de Rodium AI. Le produit combine :

- un canal Web pour la saisie, la consultation et le pilotage ;
- un canal conversationnel WhatsApp pour enregistrer une opération en langage naturel et poser des questions ;
- un moteur financier déterministe côté backend, qui calcule les soldes et les écarts ;
- une couche d'intelligence artificielle qui comprend, reformule et explique, sans jamais écrire directement dans la base financière ;
- un espace d'administration pour le suivi des commerces, des intégrations et des usages IA.

Le produit est à ce jour un MVP en cours de consolidation. La promesse officielle du périmètre est : **« Comprendre mon argent en une semaine. »** (`docs/DECISION_PERIMETRE_MVP.md`).

## 3. Vision

Rendre la gestion financière accessible, compréhensible et exploitable pour les petits commerçants, sans exiger de compétences comptables préalables. Concrètement :

- permettre au commerçant de savoir, à tout moment, combien d'argent est disponible dans la caisse et sur le compte Mobile Money ;
- expliquer les différences entre l'argent attendu et l'argent réellement constaté, sans transformer une hypothèse en certitude ;
- rendre la saisie aussi simple qu'un message envoyé sur WhatsApp ;
- conserver une traînée de preuve : toute écriture est validée, tracée et réversible de manière contrôlée ;
- garder la maîtrise des coûts d'intelligence artificielle pour que le service reste viable à l'échelle.

## 4. Problématique

| Besoin | Difficulté observée | Réponse prévue par BizSense AI |
|---|---|---|
| Connaître les liquidités réellement disponibles | Les soldes sont déduits mentalement de plusieurs sources | Soldes calculés par le backend, par compte et au total |
| Centraliser l'information | Cahiers, Excel, caisse et historiques Mobile Money sont séparés | Une seule base par commerce, alimentée par le Web et WhatsApp |
| Rapprocher ventes et dépenses | Les écritures ne sont pas datées ni catégorisées de façon homogène | Opérations typées, datées, rattachées à un compte |
| Expliquer les écarts de caisse | L'écart est constaté mais rarement documenté | Écart calculé, causes possibles et questions de contrôle déterministes |
| Voir la performance de l'activité | Aucun bilan hebdomadaire fiable | Bilan hebdomadaire avec statut de complétude |

Il est essentiel de ne pas confondre **chiffre d'affaires** (ventes, y compris à crédit) et **trésorerie encaissée**. Une vente à crédit non payée augmente les ventes et la créance, mais pas l'argent disponible.

## 5. Objectifs

**Objectif général.** Offrir au commerçant une compréhension fiable et hebdomadaire de son argent, à partir d'opérations simples à enregistrer.

**Objectifs spécifiques.**

1. Enregistrer les huit opérations du périmètre MVP depuis le Web et depuis WhatsApp.
2. Calculer côté backend les soldes théoriques par compte et le total des liquidités.
3. Produire un bilan hebdomadaire avec statut `COMPLET`, `PARTIEL` ou `INSUFFISANT`.
4. Garantir qu'aucune écriture financière n'est effectuée sans validation backend et confirmation explicite du commerçant.
5. Conserver l'historique des opérations, les corrections et les annulations par contre-écriture.
6. Isoler strictement les données entre commerces.
7. Extraction, reformulation et explication assistées par IA, avec traçabilité des usages et maîtrise des coûts.
8. Fournir un espace d'administration pour le suivi opérationnel et la supervision des quotas IA.

Ces objectifs reprennent les critères de sortie de la Phase 3 (`docs/DECISION_PERIMETRE_MVP.md`, §7).

## 6. Cible

La cible prioritaire est constituée des **propriétaires et gérants de petits commerces de détail, âgés approximativement de 25 à 55 ans, exerçant à Lomé (Togo)**, notamment dans :

- l'alimentation générale ;
- les vêtements ;
- les cosmétiques ;
- les produits divers.

Le produit n'est pas destiné, dans son état actuel, à toutes les entreprises ni à des organisations disposant d'une comptabilité structurée. Le protocole de pilote prévoit 3 à 5 commerçants volontaires, avec au moins trois opérations par jour et un téléphone WhatsApp actif (`docs/PILOTE_COMMERCIAL_PROTOCOLE.md`). En excluent temporairement les commerces ayant besoin d'une gestion de stock avancée ou de dettes fournisseurs structurées, ces modules étant hors périmètre MVP.

# Partie II - Analyse fonctionnelle

## 7. Périmètre fonctionnel

### 7.1 Opérations incluses dans le MVP

| # | Opération | Effet sur la trésorerie |
|---|---|---|
| 1 | Vente encaissée en espèces (`cash_sale`) | + Caisse |
| 2 | Vente encaissée en Mobile Money (`mobile_money_sale`) | + Mobile Money |
| 3 | Vente à crédit (`credit_sale`) | Aucune entrée ; créance client |
| 4 | Remboursement reçu d'un client (`customer_repayment`) | + compte concerné ; − créance |
| 5 | Dépense professionnelle (`expense`) | − compte concerné |
| 6 | Frais Mobile Money (catégorie dédiée de dépense) | − Mobile Money ; affichés séparément |
| 7 | Retrait personnel (`personal_withdrawal`) | − compte concerné |
| 8 | Transfert interne Caisse ↔ Mobile Money (`internal_transfer`) | Neutre sur le total |

### 7.2 Comptes, rapprochement et bilan

- Deux comptes de trésorerie : **Caisse** et **Mobile Money**.
- Solde de départ déclaré, avec date d'effet optionnelle.
- Soldes théoriques calculés par le backend ; soldes réels déclarés par le commerçant.
- Bilan hebdomadaire avec écart, créances, causes possibles et questions de contrôle.
- Catalogue produits existant, utilisé pour les ventes détaillées - sans gestion de stock.

### 7.3 Canaux

Le canal Web est opérationnel. Le canal WhatsApp est opérationnel en mode **simulé** (`POST /api/simulate/whatsapp`) ; le client Cloud API est présent et configurable, mais **non validé en conditions réelles** faute d'identifiants Meta (`docs/INTEGRATIONS_STATUS.md`, `docs/DECISION_PERIMETRE_MVP.md` §6). Un lien `wa.me` public n'est pas un bot opérationnel.

### 7.4 Explicitement hors périmètre du MVP

| Élément | Statut | Raison |
|---|---|---|
| Gestion de stock : quantités, seuils, mouvements, alertes | Hors périmètre, code isolé et non exposé | Décision de recentrement MVP (`DECISION_PERIMETRE_MVP.md`) |
| Fournisseurs, dettes et paiements fournisseurs structurés | Hors périmètre, code isolé et non exposé | Idem ; migration 0026 conservée mais non intégrée |
| Résultat comptable, TVA, amortissements, paie | Non calculé | Hors calcul MVP (`FINANCIAL_RULES.md`) |
| Transferts internes depuis l'interface commerçant | Non disponible dans le Web | Disponible uniquement via l'assistant lorsqu'il est activé (`PILOTE_COMMERCIAL_PROTOCOLE.md`) |
| Multilingue de l'interface Web | Indisponible - interface en français | Voir §18 |
| Notifications proactives et envoi planifié du bilan | Indisponible | Aucun scheduler, consentement ou template Meta validé |
| Synthèse vocale (TTS) | Indisponible | Aucun provider câblé ; décision D2 |
| Intégration Meta réelle | En attente de configuration | Identifiants absents |

## 8. Profils utilisateurs

| Profil | Responsabilités | Droits | Limites |
|---|---|---|---|
| **Commerçant** | Enregistrer ventes, dépenses, créances, remboursements et transferts ; déclarer soldes ; consulter bilans ; lier un numéro WhatsApp ; gérer sa langue préférée | Accès aux seules données de son commerce ; lecture et écriture via ses propres opérations ; confirmation obligatoire | Aucun accès aux autres commerces ; aucun accès à l'administration ; ne peut pas modifier un quota global |
| **Administrateur** | Supervision des commerces, transactions, conversations, intégrations, audit, rapports et support | Permissions `ADMIN_*` selon le rôle attribué (lecture sur tableaux de bord, commerces, transactions, WhatsApp, intégrations, audit) | Ne peut pas attribuer les permissions non délégables (`ADMIN_ROLE_MANAGE`, `ADMIN_SETTINGS_WRITE`, `ADMIN_PII_PHONE_READ`, `ADMIN_CONVERSATION_READ`) ; détails de chaque rôle à confirmer avec le Team Lead |
| **Super Admin** | Administration globale : rôles, paramètres sensibles, quotas IA, consultation motivée des numéros | Ensemble des permissions `ADMIN_PERMISSIONS`, y compris `ADMIN_SETTINGS_WRITE` et `ADMIN_ROLE_MANAGE` | Seul profil autorisé à fixer un quota via `PATCH /api/admin/ai-quotas` ; actions journalisées ; nom et titulaire à confirmer |

Le code définit également un rôle `support` (permissions limitées) et prévoit `merchant_member` comme rôle non encore implémenté. La session administrateur utilise un cookie `HttpOnly` avec jeton CSRF et MFA ; le README documente un jeton marchand dans `localStorage`, tandis que le client navigateur actuel privilégie la session cookie - **À confirmer** avant production. Les permissions sont définies dans `backend/app/core/rbac.py`. Les noms individuels des personnes occupant ces rôles ne sont pas documentés dans le dépôt : **À confirmer**.

## 9. Parcours utilisateur

### 9.1 Inscription et connexion

Deux parcours coexistent pour un même compte : le numéro WhatsApp + code (parcours recommandé) et l'e-mail + mot de passe. Le code WhatsApp est stocké sous forme hachée (HMAC-SHA256), expire en 10 minutes, est limité à 5 essais et un seul code actif est autorisé. Les pages privées ne s'affichent qu'après validation de `GET /api/auth/me`, et non sur la seule présence d'un jeton.

```mermaid
flowchart TD
  U["Commerçant"] --> C{"Moyen choisi"}
  C -->|"WhatsApp"| P["Saisie du numéro"]
  P --> O["Code à 6 chiffres envoyé"]
  O --> V["Validation du code"]
  C -->|"E-mail"| E["Identifiants + mot de passe"]
  E --> V2["Vérification du compte"]
  V --> S["Session authentifiée"]
  V2 --> S
  S --> M["Espace marchand"]
```

### 9.2 Association d'un compte WhatsApp

Aucun numéro n'est associé automatiquement à un compte existant sur simple message. Le commerçant connecté génère un code depuis `POST /api/whatsapp/link-code` (10 minutes, usage unique, empreinte SHA-256 stockée), puis envoie `lier CODE` depuis le numéro à associer. Un code inconnu, expiré ou déjà utilisé est refusé sans révéler lequel des trois cas s'applique.

### 9.3 Onboarding du commerçant

Le premier contact WhatsApp non lié déclenche un parcours d'inscription autonome : nom, secteur, ville et consentement, avec validation du numéro par code. Aucun compte n'est créé sans confirmation ; une conversation sans liaison crée un espace distinct (`docs/ASSISTANT_ACTION_CATALOG.md`, A10).

### 9.4 Enregistrement d'une vente

Le commerçant écrit par exemple « J'ai vendu 10 000 en cash ». Le backend extrait une opération candidate, contrôle les champs, présente un aperçu et attend une confirmation explicite. Aucune transaction n'est créée avant cette confirmation.

```mermaid
sequenceDiagram
  participant M as Commerçant
  participant K as Canal WhatsApp / Web
  participant B as Backend
  M->>K: Message en langage naturel
  K->>B: Message normalisé et authentifié
  B->>B: Extraction déterministe + validation des règles
  B-->>M: Aperçu lisible (montant, type, compte)
  M->>B: Confirmation explicite
  B->>B: Écriture atomique + audit + idempotence
  B-->>M: Soldes et confirmation réels
```

### 9.5 Enregistrement d'une dépense

Parcours identique, avec les champs `transaction_type = expense`, montant, catégorie, moyen de paiement et date. Les frais Mobile Money sont saisis comme dépense mais classés dans une catégorie distincte, afin d'apparaître séparément dans le bilan.

### 9.6 Consultation du solde

Le commerçant demande « mon solde ». Les montants sont lus dans les agrégats backend (`assistant_insights.py`) ; aucun montant n'est produit par le modèle de langage. Si aucune donnée n'existe, la réponse est un zéro explicite ou une indication de données insuffisantes.

### 9.7 Consultation des ventes et dépenses

Totaux du jour ou de la semaine courante, avec distinction entre ventes encaissées (espèces, Mobile Money) et ventes à crédit. L'agrégateur `activity_aggregator.py` est la source unique.

### 9.8 Analyse des écarts de caisse

Le commerçant déclare son solde réel dans l'écran Rapprochement, puis consulte l'écart calculé : `écart = solde réel déclaré − argent attendu`. Les causes proposées sont déterministes et formulées comme des hypothèses (« peut », « pourrait ») ; elles ne constituent jamais une conclusion comptable. Une déclaration de solde envoyée par chat n'est pas enregistrée comme transaction : le bot oriente vers l'écran dédié.

### 9.9 Consultation d'un bilan hebdomadaire

`GET /api/reports/weekly-summary` fournit la période, les ventes encaissées et à crédit, les remboursements, les dépenses, les frais Mobile Money, les retraits, l'argent attendu, l'argent réel déclaré, l'écart, le détail par compte, les créances restantes, le statut de complétude, les causes possibles et les questions de contrôle.

### 9.10 Modification et annulation avec confirmation

Une opération confirmée n'est jamais supprimée. Une **correction** ajuste montant, catégorie ou description, avec audit avant/après. Une **annulation** crée une contre-écriture confirmée reliée par `reversal_of_id` (unicité garantie) et inverse les effets sur les comptes. Dans le code actuel, l'opération d'origine reste `confirmed` et historisée ; la contre-écriture est `confirmed` et reliée par `reversal_of_id`. `docs/FINANCIAL_RULES.md` a été réconcilié avec le code ; `TransactionStatus.CANCELLED` existe mais n'est pas utilisé pour l'original dans ce flux. Depuis WhatsApp, « annuler la dernière opération » crée un aperçu : rien n'est annulé avant la réponse `1`.

### 9.11 Gestion des préférences linguistiques

Les commandes explicites de langue sont traitées avant toute écriture et ne cassent pas un aperçu en attente. La préférence est persistée dans `users.preferred_locale`, modifiable via WhatsApp ou `PATCH /api/auth/me/preferences`, et journalisée (§18).

## 10. Catalogue fonctionnel

> Les statuts ci-dessous suivent la convention de lecture. « Opérationnel » signifie testé localement ; aucun statut n'implique une validation de production.

### F-01 - Gestion des ventes

| Champ | Valeur |
|---|---|
| Objectif | Enregistrer les ventes comptant, Mobile Money et à crédit |
| Acteur | Commerçant ; assistant WhatsApp |
| Données nécessaires | Montant entier en XOF, type de vente, moyen de paiement, date, lignes produit le cas échéant, client si crédit |
| Règles métier | Une vente à crédit ne crée aucune liquidité ; une vente détaillée exige prix unitaire ou total cohérent ; aucun produit ni prix inventé |
| Résultat attendu | Aperçu puis vente confirmée ; soldes et créance mis à jour par le backend |
| Dépendances | Catalogue produits, comptes financiers, service de confirmation |
| Critères d'acceptation | Aucune écriture sans confirmation ; montant backend ; test de non-doublon |
| Statut | **Opérationnel** pour l'enregistrement ; **Conditionnel** pour l'extraction IA détaillée (provider Rodium) |

### F-02 - Gestion des dépenses

| Champ | Valeur |
|---|---|
| Objectif | Enregistrer dépenses professionnelles, frais Mobile Money et retraits personnels |
| Acteur | Commerçant ; assistant |
| Données nécessaires | Montant, catégorie, moyen de paiement, date, description |
| Règles métier | Une dépense réduit le compte concerné ; les frais sont catégorisés séparément ; montant > 0 |
| Résultat attendu | Écriture confirmée, auditée, répercutée sur le solde |
| Dépendances | Comptes, catégories, moteur financier |
| Critères d'acceptation | Solde recalculé côté backend ; correction et annulation tracées |
| Statut | **Opérationnel** |

### F-03 - Gestion des liquidités

| Champ | Valeur |
|---|---|
| Objectif | Calculer les soldes attendus par compte et le total |
| Acteur | Commerçant, administrateur |
| Données nécessaires | Solde de départ + date d'effet, opérations confirmées |
| Règles métier | `attendu = solde départ + ventes encaissées + remboursements − dépenses − frais − retraits` ; transferts internes neutres |
| Résultat attendu | Soldes théoriques, déclaration du solde réel, écart |
| Dépendances | `expected_balance_service.py`, `financial_integrity.py` |
| Critères d'acceptation | Aucun calcul côté navigateur ; cohérence avec le bilan |
| Statut | **Opérationnel** |

### F-04 - Gestion des créances

| Champ | Valeur |
|---|---|
| Objectif | Suivre ce que les clients doivent et les remboursements reçus |
| Acteur | Commerçant |
| Données nécessaires | Client, montant dû, date, statut, remboursements |
| Règles métier | Une vente à crédit crée une créance ; un remboursement réduit la créance et augmente la trésorerie ; client obligatoire |
| Résultat attendu | Liste des créances, reste dû et retards calculés par le backend |
| Dépendances | Ventes, clients, transactions |
| Critères d'acceptation | Aucune écriture sans client pour crédit/remboursement ; flux dédié pour les opérations liées |
| Statut | **Opérationnel** |

### F-05 - Gestion des paiements

| Champ | Valeur |
|---|---|
| Objectif | Traiter les moyens de paiement Caisse, Mobile Money et « inconnu » |
| Acteur | Commerçant, assistant |
| Données nécessaires | `payment_method` explicite, compte cible |
| Règles métier | Un moyen de paiement inconnu est un champ manquant, jamais une supposition ; crédit et transfert ont des règles spécifiques |
| Résultat attendu | Aperçu ou question de clarification, jamais une écriture ambiguë |
| Dépendances | `financial_rules.py`, comptes financiers |
| Critères d'acceptation | Test de refus des paiements `unknown` non autorisés |
| Statut | **Opérationnel** |

### F-06 - Suivi des mouvements de caisse

| Champ | Valeur |
|---|---|
| Objectif | Conserver chaque mouvement et sa contre-écriture éventuelle |
| Acteur | Commerçant, administrateur |
| Données nécessaires | Opérations confirmées, corrections, annulations, horodatage |
| Règles métier | Aucune suppression ; original historisé et contre-écriture liée par `reversal_of_id` (unicité) ; agrégats nets signés |
| Résultat attendu | Historique auditable et cohérent |
| Dépendances | `transaction_service.py`, audit |
| Critères d'acceptation | Une annulation ne peut pas être appliquée deux fois |
| Statut | **Opérationnel** |

### F-07 - Rapports hebdomadaires

| Champ | Valeur |
|---|---|
| Objectif | Fournir un bilan hebdomadaire lisible |
| Acteur | Commerçant |
| Données nécessaires | Période, opérations, soldes déclarés, créances |
| Règles métier | Statuts `COMPLET`, `PARTIEL`, `INSUFFISANT` ; un résultat partiel n'est jamais présenté comme exact |
| Résultat attendu | Résumé structuré et texte |
| Dépendances | `weekly_summary_service.py`, règles de complétude |
| Critères d'acceptation | Une semaine incomplète ne produit jamais `COMPLET` |
| Statut | **Opérationnel** |

### F-08 - Explication des écarts

| Champ | Valeur |
|---|---|
| Objectif | Aider le commerçant à comprendre un écart de clôture |
| Acteur | Commerçant |
| Données nécessaires | Snapshot figé de la clôture, références vérifiées |
| Règles métier | Faits vérifiés, hypothèses étiquetées, données manquantes explicites ; aucune phrase libre avec montant non vérifié |
| Résultat attendu | Analyse structurée persistée, confiance calculée par le backend |
| Dépendances | RodiumAI configuré, snapshot, schéma strict |
| Critères d'acceptation | Aucun montant inventé ; analyse non substituable aux données sources |
| Statut | **Conditionnel** - nécessite `FINANCIAL_ANALYSIS_PROVIDER=rodium`, une clé et un modèle ; testé avec provider simulé |

### F-09 - Assistant conversationnel

| Champ | Valeur |
|---|---|
| Objectif | Comprendre une demande en langage naturel et y répondre ou produire un aperçu |
| Acteur | Commerçant |
| Données nécessaires | Message normalisé, identité liée, commerce résolu côté serveur |
| Règles métier | Extraction déterministe d'abord ; IA uniquement si nécessaire ; confirmation obligatoire ; aucune écriture sans validation backend |
| Résultat attendu | Réponse textuelle canonique ou aperçu en attente |
| Dépendances | Message Processor, passerelle IA, services financiers |
| Critères d'acceptation | Aucun tool calling générique; isolation inter-commerces ; expire après 30 minutes par défaut |
| Statut | **Opérationnel** en français ; **Partiel** en anglais ; **Indisponible** en Éwé et Mina |

### F-10 - Gestion des langues

| Champ | Valeur |
|---|---|
| Objectif | Enregistrer et appliquer une préférence linguistique honnête |
| Acteur | Commerçant, administrateur |
| Données nécessaires | Commande explicite sur message entier |
| Règles métier | La langue ne modifie jamais un montant ni une règle financière ; Éwé et Mina distincts |
| Résultat attendu | Préférence persistée et réponse conforme au support réel |
| Dépendances | `assistant_language.py`, `users.preferred_locale` |
| Critères d'acceptation | Aucune écriture déclenchée par une commande de langue |
| Statut | **Partiel** (§18) |

### F-11 - Notifications et assistance proactive

| Champ | Valeur |
|---|---|
| Objectif | Informer le commerçant sans qu'il ait à demander |
| Acteur | Commerçant (destinataire), administration (configuration) |
| Données nécessaires | Consentement dédié, horaires, catégories, templates Meta approuvés, file idempotente |
| Règles métier | Livraison dans la fenêtre de service ou via template approuvé ; aucune notification sans consentement |
| Résultat attendu | Messages proactifs fiables et dédupliqués |
| Dépendances | Scheduler durable, Meta Business, préférences |
| Critères d'acceptation | Historique des notifications et déduplication |
| Statut | **Indisponible** - aucun scheduler, consentement, template ou historique implémenté (`AI_MODERNIZATION_2026-11-30.md` §9) |

### F-12 - Fonctionnalités vocales

| Champ | Valeur |
|---|---|
| Objectif | Permettre la saisie et la réponse vocales |
| Acteur | Commerçant |
| Données nécessaires | Média Meta autorisé, fournisseur STT configuré, texte validé pour la sortie |
| Règles métier | Texte canonique prioritaire ; suppression de l'audio après transcription ; jamais de voix simulée ; aucun audio persistent par défaut |
| Résultat attendu | Transcription réutilisée dans le pipeline texte ; réponse textuelle, puis audio seulement si provider validé |
| Dépendances | Webhook signé, `TRANSCRIPTION_PROVIDER`, passerelle IA |
| Critères d'acceptation | Aucune écriture avant confirmation ; tests audio réels non exécutés |
| Statut | **Partiel / Conditionnel** pour la transcription ; **Indisponible** pour la synthèse vocale (§19) |

### F-13 - Administration et supervision

| Champ | Valeur |
|---|---|
| Objectif | Suivre commerces, transactions, conversations, intégrations, audit, support et usages IA |
| Acteur | Administrateur, Super Admin |
| Données nécessaires | Données métier agrégées, journaux, quotas |
| Règles métier | Permissions par rôle ; consultation du numéro motivée et journalisée ; quotas modifiables par Super Admin uniquement |
| Résultat attendu | Tableaux de bord et actions d'administration tracées |
| Dépendances | RBAC, audit, services admin |
| Critères d'acceptation | Aucun secret exposé ; test d'accès croisé |
| Statut | **Opérationnel** pour la plupart des écrans ; **Implémenté - à valider** pour le tableau de bord IA dédié |

### F-14 - Sécurité et confidentialité

| Champ | Valeur |
|---|---|
| Objectif | Protéger les données et les secrets |
| Acteur | Tous |
| Données nécessaires | Jetons, permissions, journaux, consentements |
| Règles métier | Isolation multi-tenant, validation stricte, secrets serveur, audit immuable, minimisation |
| Résultat attendu | Aucune fuite inter-commerces ni exposition de secret |
| Dépendances | Auth, RBAC, audit, configuration |
| Critères d'acceptation | Tests d'isolation et d'audit |
| Statut | **Opérationnel** pour les contrôles documentés ; **À confirmer** pour la production |

### F-15 - Catalogue produits

| Champ | Valeur |
|---|---|
| Objectif | Disposer d'un référentiel de noms, catégories et prix pour les ventes détaillées |
| Acteur | Commerçant |
| Données nécessaires | Nom, catégorie, prix, statut d'activation |
| Règles métier | Désactivation sans suppression ; aucun prix inventé par l'IA |
| Résultat attendu | Catalogue consultable et utilisable dans les ventes |
| Dépendances | Catégories |
| Critères d'acceptation | Cohérence avec les lignes de vente |
| Statut | **Opérationnel** |

# Partie III - Règles métier et financières

## 11. Principes financiers

Ces principes sont la référence métier du backend (`docs/FINANCIAL_RULES.md`) :

1. **Le moteur financier déterministe est la source de vérité.** Les calculs sont réalisés côté serveur ; l'IA ne crée ni ne modifie un montant financier.
2. **Une vente à crédit non payée n'est pas une entrée de liquidité.** Elle crée une créance suivie séparément.
3. **Un transfert interne entre comptes ne modifie pas le total des liquidités.**
4. **Une dépense réduit les liquidités du moyen de paiement concerné**, y compris les frais Mobile Money, suivis dans une catégorie distincte.
5. **Les soldes sont calculés par le backend**, jamais par le navigateur ni par le modèle.
6. **Les périodes incomplètes sont signalées** : `INSUFFISANT` (aucune opération confirmée, tous soldes attendus nuls ou aucun solde réel déclaré), `PARTIEL` (jour sans opération, opération sans compte ou compte sans solde réel), `COMPLET` (toutes conditions réunies).
7. **Les écarts non expliqués ne sont pas présentés comme des certitudes.** Les causes sont des hypothèses ; un écart nul signifie seulement que les soldes déclarés correspondent aux mouvements enregistrés.
8. **Aucune correction automatique de l'écart** n'est effectuée.
9. **La date d'effet du solde initial** est respectée : sans date explicite, le solde vaut sur tout l'historique sans backfill ; avec date, les opérations antérieures sont ignorées pour ce compte.
10. **Le chiffre d'affaires n'est ni la trésorerie encaissée ni le bénéfice.**

## 12. Validation des opérations

```mermaid
flowchart LR
  A["Message ou formulaire"] --> B["Operation candidate / brouillon"]
  B --> C["Validation Pydantic stricte"]
  C --> D["Règles financières backend"]
  D --> E["Aperçu lisible"]
  E --> F{"Confirmation explicite"}
  F -->|"Confirmé"| G["Écriture atomique + audit + idempotence"]
  F -->|"Refusé ou expiré"| H["Aucune écriture"]
```

Le mécanisme comporte quatre temps :

1. **Proposition** : le message ou le formulaire produit une opération candidate (montant entier XOF, type explicite, date, moyen de paiement).
2. **Aperçu** : le backend construit un texte lisible indiquant ce qui sera écrit.
3. **Confirmation** : réponse `1` ou bouton lié au `pending_id` ; valable dans le bon état seulement, avec expiration par défaut à 30 minutes.
4. **Exécution** : transaction atomique, mise à jour des soldes, audit, clé d'idempotence.

Les services financiers revérifient les règles au moment de la confirmation, pas seulement au moment de la proposition. Les réponses `1/2/3` ne sont interprétées que dans l'état correct et avec un pending actif.

## 13. Gestion des erreurs et ambiguïtés

| Situation | Comportement |
|---|---|
| Montant manquant ou ambigu | Question de clarification ; aucune écriture |
| Type d'opération absent ou non déductible | Clarification ; aucun type par défaut |
| Moyen de paiement inconnu | Champ manquant ; seuls la vente à crédit et le transfert interne ont des règles dédiées |
| Client manquant pour crédit ou remboursement | Clarification obligatoire |
| Date future ou invalide | Refus ou clarification |
| Réponse fournisseur invalide ou JSON rejeté | Aucune écriture ; message générique |
| Issue d'appel IA incertaine | Vérification d'état avant toute nouvelle tentative ; `unknown_after_call` ; aucun retry aveugle |
| Quota atteint | Blocage du nouvel appel IA ; fonctions déterministes maintenues ; aucune bascule automatique |
| Langue non validée | Réponse honnête en français ; aucune écriture déclenchée par la commande de langue |
| Déclaration de solde par chat | Orientation vers l'écran Rapprochement ; aucune transaction créée |

# Partie IV - Intelligence artificielle

## 14. Rôle de l'IA

L'IA intervient uniquement dans la **compréhension et l'explication**, jamais dans l'exécution financière :

- compréhension d'un message formulé en langage naturel ;
- extraction d'informations structurées (montant, type, moyen de paiement, date) ;
- interprétation d'une demande (écriture, consultation, explication, aide) ;
- reformulation d'une question ou d'une réponse ;
- explication d'un résultat financier à partir d'un snapshot vérifié ;
- assistance conversationnelle dans la limite des langues validées.

Principe directeur : **l'IA comprend et explique ; le backend valide et exécute.**

## 15. Architecture IA

```mermaid
flowchart TD
  W["Web / WhatsApp"] --> A["Adaptateur de canal"]
  A --> N["Message normalisé"]
  N --> L["Politique linguistique"]
  L --> R{"Routeur d'intention"}
  R -->|"Règles déterministes"| V["Validation backend"]
  R -->|"Compréhension bornée"| G["AI Gateway"]
  G --> P["Providers via RodiumAI"]
  P --> V
  V --> D["Brouillon / question"]
  D --> C["Aperçu + confirmation explicite"]
  C --> S["Services financiers déterministes"]
  S --> O["Réponse textuelle canonique"]
```

### 15.1 Composants

| Composant | Rôle | Statut |
|---|---|---|
| **Message Processor** | Routage des commandes, extraction déterministe, aide, langues | Opérationnel |
| **Conversation Manager** | États `IDLE`, `PROCESSING`, `AWAITING_CLARIFICATION`, `AWAITING_PROPOSAL_CONFIRMATION`, `AWAITING_CANCELLATION_CONFIRMATION`, `EXPIRED` | Opérationnel |
| **AI Gateway** | Un seul appel HTTP, sans retry ; réservation des quotas ; validation de la liste blanche ; borne d'entrée ; mesure de latence ; lecture de `usage` et `x-request-id` ; estimation de coût ; enregistrement d'usage | **Implémenté - à valider** (`backend/app/services/ai_gateway/`) |
| **Registre des modèles** | Autorisation explicite par fonctionnalité (`understand_message`, `extract_sale`, `analyze_financial_snapshot`, `transcribe_audio`) | Opérationnel côté code ; échec fermé ; **liste alignée dans `render.yaml`, validation production à confirmer** |
| **Providers** | RodiumAI, fournisseur d'accès principal ; extraction simulée par défaut ; transcription `none` par défaut | Conditionnel |
| **Validation des sorties** | JSON strict, Pydantic `extra="forbid"`, `validate_operations`, champs manquants | Opérationnel |
| **Erreurs normalisées** | `provider_disabled`, `configuration_error`, `authentication_error`, `rate_limited`, `timeout`, `invalid_response`, `schema_rejected`, `budget_exceeded`, `unsupported_language`, `unknown_after_call` | Implémenté - à valider |

### 15.2 Fournisseur et modèles

**RodiumAI est le fournisseur d'accès principal validé** (décision Team Lead M5-0.7). Trois notions distinctes doivent être respectées : fournisseur d'accès (RodiumAI, base `https://api.rodiumai.io/v1`), éditeur du modèle (Google, OpenAI, Anthropic, Mistral…) et identifiant exact du catalogue (par exemple `google/gemini-3.8-flash`).

Les candidats vérifiés dans le catalogue public le 30 novembre 2026 sont notamment `google/gemini-3.8-flash`, `anthropic/claude-haiku-5-5` (rôle spécialisé : classification, routage, extraction structurée), `google/gemini-3.5-transcribe`, `openai/gpt-transcribe`, `google/gemini-3.5-flash-lite` et `mistral/voxtral-mini-3b-2507` (hors MVP). Le modèle `google/gemini-3.5-transcribe-live` est indisponible dans le catalogue et ne doit pas être sélectionné. **Aucun modèle n'est activé du seul fait de sa présence dans le catalogue** : seul un modèle vérifié et explicitement autorisé est appelable, la liste vide refuse tout. Par décision M5, la liste restait vide en attente de validation ; le dépôt renseigne désormais une liste dans `render.yaml`, sous réserve de validation explicite du Team Lead et d'une recette réelle. Les alias `rodiumai/smart`, `rodium/*` et équivalents sont interdits. Aucun fournisseur direct Gemini, OpenAI, Anthropic ou Mistral n'est activable sans décision explicite.

**Application C1.** Le registre est désormais en échec fermé (`model_is_allowed` renvoie `False` si le modèle n'est pas vérifié ou si la liste d'autorisation est vide). `render.yaml` renseigne `AI_GATEWAY_ALLOWED_MODELS=rodium:anthropic/claude-haiku-5-5,rodium:google/gemini-3.8-flash,rodium:google/gemini-3.5-transcribe`, `RODIUM_MODEL=anthropic/claude-haiku-5-5`, `RODIUM_FALLBACK_MODELS=google/gemini-3.8-flash`, `RODIUM_FAST_MODEL=google/gemini-3.8-flash`, `RODIUM_STT_MODEL=google/gemini-3.5-transcribe`. `anthropic/claude-haiku-5-5` n'a pas de capacité STT ; `google/gemini-3.5-transcribe` est réservé à la transcription. Aucun appel réel n'a été effectué ; la validation en production reste **À confirmer**.

### 15.3 Routage et contrôle

L'ordre de routage est : bouton de confirmation lié au pending, commandes d'annulation/correction, aide, consultations déterministes, déclaration de solde, extraction déterministe, passerelle IA, refus hors périmètre. Le commerce est toujours résolu côté serveur ; aucun `business_id` issu du texte n'est accepté. Les réponses déterministes (confirmation, solde, montant, erreur, expiration, indisponibilité) ne dépendent jamais du modèle.

## 16. Gestion des tokens et des coûts

### 16.1 Ce qui est implémenté

Le dépôt contient une chaîne de traçabilité structurée :

| Élément | Contenu | Statut |
|---|---|---|
| `AIUsageRecord` | Fournisseur d'accès, éditeur, modèle, fonctionnalité, type d'appel, tokens entrée/sortie/total/cache, coût estimé et devise, latence, statut, mesure des tokens, nature du coût, `provider_request_id`, `correlation_id` | Implémenté (migration 0028) |
| `AIQuota` | Compteur mensuel par commerce et fonctionnalité, avec période, fuseau, limite et usage ; quota global `feature="__all__"` | Implémenté |
| `AIPrice` | Tarif versionné par fournisseur/modèle pour un million de tokens, avec devise et dates d'effet | Modèle implémenté ; **aucune grille de prix chargée par défaut** |
| Passerelle | Réservation atomique avant appel, quota par fonctionnalité **et** quota global, refus de modèle non autorisé, borne d'entrée, un seul appel, `unknown_after_call` sur timeout | Implémenté - à valider en conditions réelles |
| Administration | `GET /api/admin/ai-quotas`, `PATCH /api/admin/ai-quotas`, `GET /api/admin/ai-prices`, `PUT /api/admin/ai-prices` (Super Admin), `GET /api/admin/analytics/ai-usage`, écran Admin AI affichant usage, coût estimé/réel, nature du coût, quotas et alertes | Implémenté - à valider |

### 16.2 Dimensions suivies

Conformément à la décision D4, l'imputation se fait par **commerce**, utilisateur lorsque pertinent, **fournisseur d'accès (RodiumAI)**, **éditeur du modèle**, modèle exact, fonctionnalité, type d'appel (LLM, STT ; TTS désactivé), consommation (tokens d'entrée, de sortie, tokens mis en cache, secondes audio), estimation de coût, devise et période.

Les tokens mis en cache sont enregistrés séparément lorsqu'ils sont rapportés par le fournisseur et ne sont pas doublement comptés dans l'estimation. Lorsque le fournisseur ne rapporte pas de tokens, la passerelle peut produire une estimation heuristique marquée `estimated` ; sinon la mesure est `unavailable`. Le coût est marqué `estimated` lorsqu'un tarif réel est disponible, sinon `unavailable` : **aucun montant n'est présenté comme un coût confirmé sans donnée de facturation**. La dimension « secondes audio » n'est pas encore enregistrée dans la table d'usage, et les colonnes `access_provider` / `model_provider` existent mais ne sont pas encore alimentées par l'écriture d'usage : la couverture complète des onze dimensions D4 reste incomplète.

### 16.3 Ce qui reste incomplet

- Les **valeurs numériques des quotas** (journaliers, mensuels, globaux, par fonctionnalité, par fournisseur, de concurrence) ne sont pas fixées : la ligne créée par défaut est illimitée (`limit = None`). Les paliers d'alerte, le TTL de réservation et la devise de reporting restent à valider.
- Les **grilles tarifaires ne sont pas chargées** dans `ai_prices` par défaut ; l'ancien tableau de bord analytique affiche encore `cost_estimate: None` et une note indiquant qu'aucun tarif n'est disponible. Le nouvel écran Admin AI et la passerelle sont en place, mais la valeur affichée dépend des données réellement renseignées.
- Le rôle de RodiumAI comme fournisseur d'accès est validé ; les **identifiants exacts à autoriser par capacité** restent à valider.
- Aucun appel facturé, benchmark réel ni mesure de coût et de latence n'a été exécuté dans le cadre des missions documentaires M5.
- Les scénarios chiffrés de `docs/M5_03_POLITIQUE_COUTS_QUOTAS.md` reposent sur des hypothèses explicitement non validées (50/200/800 opérations par mois) et des plans tarifaires vérifiés le 30 novembre 2026. Ils constituent des **planchers théoriques**, pas un budget approuvé, et ne doivent pas être repris comme prévisions.
- Le montant de **2 500 FCFA** est mentionné comme tarif d'entrée envisagé, mais sa **périodicité n'est pas définie** : ni abonnement mensuel, ni frais d'activation, ni frais d'inscription par décision validée.

### 16.4 Règles de contrôle

Un quota ou une limite atteinte bloque le nouvel appel IA ; les fonctions financières déterministes continuent ; aucune bascule automatique n'est autorisée pour contourner une limite. Les statuts `402`, `403` et `429` sont considérés comme terminaux dans l'architecture cible. Une divergence avait été signalée dans les documents M5 (repli automatique sur `429`/`5xx` dans l'analyse financière). Le code de l'arbre de travail limite désormais le repli aux erreurs génériques et préserve `402`/`403`/`429` vers l'API ; **à confirmer par recette avant production**, sans modification dans le cadre de la présente mission.

## 17. Sécurité de l'IA

1. Le LLM ne modifie pas directement la base financière : aucun accès SQL, aucun token utilisateur, aucun outil d'écriture, aucune fonction métier exposée.
2. Le backend valide toutes les propositions : schéma strict `extra="forbid"`, règles financières, champs manquants.
3. Les écritures financières nécessitent une confirmation explicite et un pending actif ; idempotence et audit systématiques.
4. Aucun montant, solde, prix, client ou moyen de paiement n'est inventé : toute phrase libre doit s'appuyer sur des faits vérifiés.
5. Les données transmises aux modèles sont limitées au contexte nécessaire : snapshot minimisé, aucune identité client pour l'analyse explicative, masquage des numéros et e-mails, aucun secret ni `raw_payload`.
6. Les secrets API restent côté serveur (`RODIUM_API_KEY`, clés de transcription, identifiants Meta, SMTP) ; le frontend ne contient aucune clé.
7. L'isolation inter-commerces est vérifiée par des tests d'accès croisé ; le `business_id` est résolu côté serveur.
8. Le texte est la réponse canonique ; la voix est facultative et ne peut masquer une indisponibilité.
9. Aucun prompt, audio, transcription complète ni réponse brute n'est journalisé par défaut.

## 18. Gestion multilingue

| Langue | Code | Détection de commande | Préférence | Aide / menu | Compréhension financière | Réponses chiffrées | Statut |
|---|---|---|---|---|---|---|---|
| Français | `fr` | Oui | Oui | Oui | Oui, règles déterministes | Oui | **Validé localement** - langue prioritaire |
| Anglais | `en` | Oui | Oui | Oui | Non validée pour les écritures | Consultations en lecture seule | **Fondation partielle** |
| Éwé | `ewe` | Commande reconnue | Oui | Non | Non | Non | **Indisponible** |
| Mina | `mina` | Commande reconnue | Oui | Non | Non | Non | **Indisponible** |

**Éwé et Mina sont deux langues distinctes** : elles ne sont jamais fusionnées dans les préférences, les statistiques ou les réponses. Aucune autre appellation linguistique n'est introduite par ce document.

L'anglais couvre les commandes explicites (« Switch to English. »), l'aide, le menu, les salutations, les consultations en lecture seule (soldes, ventes, dépenses) et les confirmations `yes`/`no` d'un aperçu existant. Les aperçus et confirmations financiers restent en français, avec un message explicite. Les écritures en anglais, les questions de clarification en anglais, l'analyse IA en anglais et le bilan en anglais ne sont pas revendiqués.

Pour l'Éwé et le Mina, seules les commandes explicites, l'enregistrement séparé de la préférence et une réponse honnête sont implémentés. Aucune ressource linguistique validée, aucun corpus natif, aucune voix et aucune compréhension financière ne sont disponibles.

## 19. Voix et audio

| Étape | État réel | Détails |
|---|---|---|
| Réception audio WhatsApp | **Opérationnel** | Webhook signé HMAC, déduplication atomique, filtre `phone_number_id`, téléchargement média protégé contre SSRF |
| Speech-to-Text | **Partiel / Conditionnel** | Abstraction `none` (par défaut), `simulated`, `rodium` ou `openai` ; candidats vérifiés `google/gemini-3.5-transcribe` et `openai/gpt-transcribe` ; un vocal de synthèse française a été traité avec un transport simulé, aucune voix humaine réelle testée |
| Compréhension du message transcrit | **Opérationnel en français** | La transcription réintègre le pipeline texte ; même règles, mêmes confirmations |
| Text-to-Speech | **Indisponible** | Aucun provider câblé ; décision D2 : TTS facultatif, texte toujours disponible, aucune voix simulée |
| Réponse vocale | **Indisponible** | Aucune synthèse réelle ; le texte canonique est toujours renvoyé |

Limites : plafonds de taille (10 Mo par défaut) et de durée (300 secondes par défaut), MIME autorisés, suppression du fichier audio après transcription réussie (D5), aucun test WER/CER ni mesure de latence, et aucune validation Mina/Éwé. Une transcription incertaine passe par la clarification et l'aperçu ; aucune écriture n'a lieu sans confirmation.

# Partie V - Architecture technique

## 20. Architecture globale

```mermaid
flowchart LR
  U["Commerçant"] --> W["Frontend React / Vite"]
  U --> WA["WhatsApp"]
  WA --> H["Webhook signé Meta"]
  W --> CF["Cloudflare Pages + Function /api"]
  CF --> API["Backend FastAPI - Render"]
  H --> API
  API --> C["Conversation Manager"]
  C --> G["AI Gateway"]
  G --> R["RodiumAI"]
  C --> F["Moteur financier déterministe"]
  F --> DB[("PostgreSQL")]
  G --> DB
  API --> ADM["Espace administrateur"]
  ADM --> DB
```

Séparation stricte : réception → normalisation → traitement → envoi (D9). Le moteur conversationnel ne connaît pas le format propriétaire de Meta ; la réponse textuelle est canonique (D2).

## 21. Backend

| Élément | Technologie / rôle |
|---|---|
| API | FastAPI, documentation OpenAPI sur `/docs` |
| Validation | Pydantic, schémas stricts (`extra="forbid"`) |
| Accès données | SQLAlchemy ; sessions transactionnelles |
| Migrations | Alembic, révisions jusqu'à `0028_ai_usage_costs` dans l'arbre de travail |
| Base locale de test | SQLite isolée via `BIZ_TEST_DB_PATH` ; PostgreSQL 16 validé en conditions locales |
| Sécurité | JWT, hachage de mots de passe, permissions RBAC, MFA administrateur, rate limiting, audit |
| Tâches | Scripts de seed, migration, sauvegarde, vérification de production, benchmark API |
| Tests | Pytest ; 84 fichiers de tests et 819 fonctions de test présents dans l'arbre de travail (dénombrement statique) ; la CI exécute la suite sur PostgreSQL et SQLite. Les documents historiques citent des effectifs différents selon les dates |

Les services réellement présents couvrent : transactions, ventes, comptes financiers, créances, rapprochement, bilan hebdomadaire, analyse financière, conversation, confirmation, intégrations, usage IA, administration, support, stock et fournisseurs (isolés). Le point d'entrée est `backend/app/main.py`.

## 22. Frontend

Le frontend est une application React + Vite. Les routes marchandes sont : accueil/tableau de bord, transactions, crédits, rapprochement, analyses, rapports, paramètres, assistant WhatsApp et catalogue. Une landing publique précède l'authentification. Le mode démonstration utilise `src/data/demo.js` avec un bandeau permanent ; en mode réel, les données proviennent de l'API et le store refuse toute action de démonstration.

L'espace administrateur est un sous-arbre séparé (`/espace-pilotage`), avec ses propres sessions et routeur. Les écrans présents couvrent tableau de bord, commerces, entreprises, transactions, WhatsApp, intégrations, audit, rôles, paramètres, support, rapports, monitoring, incidents, langues, abonnements, finances et IA.

Limites documentées : le README décrit un jeton JWT conservé dans `localStorage`, ce qui convient au développement mais expose au JavaScript de la page en cas de XSS ; le client navigateur actuel utilise une session cookie `HttpOnly` avec CSRF, et des cookies `Secure`/`SameSite` ainsi qu'une CSP sont requis en production - état exact à confirmer. L'interface est **en français uniquement** : aucun fichier de traduction n'est présent, le sélecteur de langue des paramètres est désactivé en mode réel et les codes `en`, `ewe`, `mina` du backend ne traduisent pas l'interface. Le téléchargement PDF des rapports utilise l'impression du navigateur, pas un générateur dédié. Les rappels WhatsApp et l'invitation de membres sont des placeholders ; l'écran administrateur « Abonnements » est le seul écran explicitement « non configuré ».

## 23. Base de données

Les entités principales sont : commerçant/utilisateur, commerce, session et code de vérification, produit et catégorie, client, vente et lignes de vente, transaction, compte financier et clôture, créance et remboursement, conversation et `PendingConfirmation`, événement webhook, journal d'audit, analyse financière, tickets de support, MFA, compteurs de limitation, et les trois tables IA (`ai_usage_records`, `ai_quotas`, `ai_prices`). Les migrations 0019 à 0028 ajoutent notamment corrections et annulations, unicité des comptes, immuabilité de l'audit, MFA, support, et suivi des coûts IA.

**Isolation multi-tenant.** Chaque écriture est rattachée à un `business_id` résolu côté serveur à partir de l'identité authentifiée. Aucun identifiant de commerce issu d'un message n'est accepté. Les requêtes métier filtrent par commerce ; des tests d'accès croisé existent (`test_phase16_multi_tenant_isolation.py`). Les références `merchant_id`/`user_id` des tables IA sont volontairement souples (aucune clé étrangère) pour permettre la traçabilité d'appels système.

## 24. API

Les routes sont enregistrées dans `backend/app/main.py`. Les familles principales sont :

| Famille | Objectif | Protection |
|---|---|---|
| `/api/auth`, `/api/onboarding` | Inscription, connexion, vérification, mot de passe, numéro, préférences | Jetons, codes hachés, TTL, audit |
| `/api/transactions`, `/api/sales` | Écritures financières, corrections, annulations | Auth marchand, commerce courant, idempotence |
| `/api/financial-accounts`, `/api/receivables`, `/api/customers` | Comptes, soldes, clôtures, créances, clients | Auth marchand, isolation |
| `/api/reconciliations`, `/api/reports` | Rapprochement et bilan hebdomadaire | Auth marchand, lecture |
| `/api/ai/analyses` | Analyses explicatives | Auth marchand, provider configuré |
| `/api/conversations`, `/api/pending-confirmations` | État conversationnel et confirmations | Auth marchand, isolation |
| `/api/simulate/whatsapp`, `/webhooks/whatsapp`, `/api/whatsapp/*` | Assistant, webhook Meta, liaison, statut | Signature HMAC pour Meta, déduplication, secret serveur |
| `/api/admin/*` | Administration, rôles, audit, intégrations, quotas IA | Permissions RBAC ; quotas modifiables par Super Admin |
| `/health`, `/health/ready`, `/privacy` | Santé et confidentialité | Exemptées du proxy Cloudflare |

**Pagination (C13).** Les listes `transactions`, `sales`, `conversations`, `customers` et `products` acceptent `limit` (1 à 500, défaut 200) et `offset` (≥ 0). Les réponses restent des listes JSON, ce qui préserve les contrats frontend existants. Le détail d'une conversation limite les messages retournés (`messages_limit`, 1 à 500, défaut 200). `GET /api/customers` accepte en outre `search` (nom, insensible à la casse), indispensable pour retrouver un client au-delà de la première page sans en recréer un doublon. L'interface web n'expose pas encore de contrôle de pagination : elle charge la première page, limite documentée dans `PROJECT_STATUS.md`.

**Supervision IA.** `GET /api/admin/ai-models` expose la politique de modèles (vérifiés, autorisés, statut), `GET /api/admin/ai-prices` et `PUT /api/admin/ai-prices` les tarifs versionnés. Ces routes sont protégées par les permissions Super Admin et auditées.

**Migrations et CI (C10-C12).** La CI lit la tête Alembic dynamiquement, migre une base PostgreSQL isolée, vérifie la révision et les tables, puis exécute les tests. `app/tests/test_migrations_chain.py` couvre une installation neuve, un upgrade `0027 → 0028` avec conservation des données et un downgrade/re-upgrade. La révision `0001` conserve son bootstrap `create_all` documenté comme snapshot historique ; aucune migration appliquée n'a été réécrite.

Les contrats détaillés sont dans `docs/ENDPOINTS.md`.

## 25. Intégrations externes

| Intégration | Code | Configuration | Test réel | Statut |
|---|---|---|---|---|
| WhatsApp Cloud API | Oui : client Graph, webhook signé, reprise, déduplication, texte, audio, liaison par code | Identifiants Meta absents | Non : Meta simulé | **Prêt à configurer, non validé en réel** ; le chat Web utilise `/api/simulate/whatsapp`, qui répond 404 tant que le provider n'est pas `simulated` |
| RodiumAI | Oui : analyse de clôture, extraction de vente, reformulation, transcription | Clé à renseigner dans l'environnement | Appels réels documentés le 25/11/2026 hors WhatsApp réel | **Validé en réel, hors WhatsApp réel ; liste de modèles à autoriser** |
| Transcription | Oui : abstraction compatible `/audio/transcriptions` | `none` par défaut | Un vocal de synthèse traité ; aucune voix humaine | **Fonctionnel à éprouver sur de vraies voix** |
| E-mail transactionnel | Oui : SMTP et mode console | SMTP local validé, fournisseur externe absent | SMTP local uniquement | **Fonctionnel localement** |
| PostgreSQL | Oui : SQLAlchemy + Alembic | PostgreSQL 16 en validation | Migrations et parcours API validés localement | **Validé en conditions locales** |
| Cloudflare Pages / Function | Oui : proxy `/api` vers le backend | `API_ORIGIN` à renseigner dans Pages | Documenté | **Implémenté ; à confirmer sur l'environnement cible** |
| SMS | Non | Non | Non | **Absent - non requis si l'e-mail suffit** |
| Sauvegarde/restauration | Oui : scripts et sauvegardes chiffrées présents | Documentation dédiée | Documenté | **Implémenté ; à confirmer en production** |

## 26. Infrastructure et hébergement

L'architecture de référence documentée est :

- **Backend** : Render, service Docker `bizsense-backend`, blueprint `render.yaml`, démarrage avec migration Alembic et vérification `/health/ready`.
- **Frontend** : Cloudflare Pages ; la fonction `functions/api/[[path]].js` relaie `/api/*` vers l'origine réelle stockée dans `API_ORIGIN`. Le nom de domaine personnalisé et le DNS sont à confirmer (`docs/CLOUDFLARE_PAGES.md`).
- **Base de données** : PostgreSQL géré (Neon dans la documentation de déploiement) ; la branche de déploiement actuelle est `dev` selon `render.yaml`.
- **Variables d'environnement** : listées dans `docs/ENVIRONMENT_VARIABLES.md` ; valeurs sensibles jamais versionnées, `backend/.env.example` ne contenant que des placeholders.
- **HTTPS** : assuré par les plateformes d'hébergement ; le webhook Meta exige une URL publique HTTPS.
- **CORS** : origines de développement autorisées ; la configuration de production est à confirmer.
- **Logs et supervision** : journalisation structurée avec `X-Request-ID`, observabilité, audit immuable, sauvegardes chiffrées et scripts de vérification.
- **Production** : `APP_ENV=production` refuse une configuration incomplète (secret faible, CORS vide, SMTP absent, WhatsApp incomplet). Le commit réellement déployé et la configuration active restent **À confirmer** (accès au tableau de bord nécessaire).

Aucune modification de configuration de production n'a été effectuée dans le cadre de cette mission.

# Partie VI - Exigences non fonctionnelles

## 27. Sécurité

- **Authentification** : par numéro WhatsApp + code (HMAC-SHA256, 10 minutes, 5 essais) ou e-mail + mot de passe ; vérification du compte ; reset à usage unique ; MFA administrateur.
- **Autorisations** : RBAC avec permissions explicites ; `ADMIN_SETTINGS_WRITE`, `ADMIN_ROLE_MANAGE` et `ADMIN_PII_PHONE_READ` non délégables ; noms des titulaires à confirmer.
- **Isolation des données** : filtrage par `business_id` côté serveur, tests d'accès croisé, aucune identité déduite du texte.
- **Validation** : schémas stricts, bornes de taille, MIME autorisés, protection SSRF, refus des champs inconnus.
- **Journalisation** : audit des écritures, corrections, annulations, liaisons, changements de quota et accès motivés aux données personnelles ; journaux sans secret ni contenu brut.
- **Protection des secrets** : clés côté backend uniquement, jamais dans le frontend, les logs, les réponses ou le corpus ; révocation en cas d'exposition.

## 28. Performance

| Exigence | État / approche |
|---|---|
| Temps de réponse des endpoints courants | À mesurer lors du pilote (p50/p95) - aucune valeur inventée |
| Appels IA | Un seul appel par fonctionnalité, sans retry après timeout ; les documents M5 valident 5 s de connexion et 30 s de réponse comme valeurs de développement, tandis que le code utilise 90 s (analyse), 25 s (compréhension/extraction) et 60 s (transcription) : **à harmoniser** |
| Requêtes | Agrégation côté base, index sur les colonnes de filtrage, réservation atomique des quotas |
| Concurrence | Limite par commerce envisagée ; valeur à définir ; limiteur actuellement en mémoire, Redis requis au-delà d'un worker |
| Charge | Aucune mesure réelle disponible ; le protocole de pilote prévoit la mesure des temps de réponse et du taux d'erreur |

## 29. Disponibilité et fiabilité

- Gestion explicite des erreurs fournisseurs et des timeouts ; statut `unknown_after_call` sur timeout d'appel IA.
- Idempotence des écritures financières et des événements webhook ; reprise après redémarrage pour le webhook Meta.
- Aucune écriture financière répétée aveuglément ; vérification d'état avant nouvelle tentative.
- Sauvegardes chiffrées avec scripts de vérification ; procédure de restauration documentée (`docs/BACKUP_AND_RESTORE.md`).
- Les objectifs chiffrés de RPO/RTO et la disponibilité réelle sont **À confirmer** dans le dépôt de référence.

## 30. Confidentialité

- Minimisation : aucun prompt, audio conservé inutilement, transcription complète ou réponse brute dans les journaux ; fichier audio supprimé après transcription réussie (D5).
- Données commerciales et financières : isolation stricte ; numéros masqués dans le back-office jusqu'à consultation motivée et journalisée.
- Rétention : politique de conservation distincte pour l'audio et les transcriptions textuelles ; modalités de consentement **à préciser**.
- Données de pilote : consentement écrit ou vocal enregistré avec accord, droit de retrait et suppression sur demande, aucune donnée utilisée pour entraîner des modèles ou à des fins publicitaires.
- Les fournisseurs IA reçoivent uniquement le contexte nécessaire ; la désactivation du stockage de contenu chez un fournisseur ne doit pas être interprétée comme une absence de rétention chez l'éditeur sous-jacent.

## 31. Évolutivité

L'architecture sépare les canaux, la conversation, la passerelle IA et le moteur financier, ce qui permet d'ajouter un canal ou un fournisseur sans modifier les règles financières. La réservation atomique des quotas prépare une montée en volume maîtrisée ; le passage à plusieurs workers nécessite un limiteur partagé (Redis) et une configuration explicite des listes d'autorisation. Les modules stock et fournisseurs, conservés mais isolés, pourront être réintégrés sur décision du Product Lead. Aucune capacité de charge chiffrée n'est revendiquée.

# Partie VII - Modèle économique

## 32. Proposition de valeur

Un commerçant utiliserait BizSense AI plutôt qu'une gestion uniquement manuelle parce que le service :

- réduit le temps de saisie en acceptant un langage naturel depuis WhatsApp ;
- donne une réponse immédiate à la question « combien d'argent est disponible ? » ;
- distingue automatiquement ventes encaissées, ventes à crédit et créances ;
- rend visible un écart de caisse et propose des pistes de contrôle, sans prétendre le résoudre ;
- conserve une historisation des opérations et des décisions ;
- fonctionne sur un poste ou un téléphone, sans logiciel lourd.

Cette proposition reste à éprouver auprès des commerçants : aucune valeur d'utilité, de gain de temps ou de disposition à payer n'est mesurée à ce jour.

## 33. Modèle de revenus

Les pistes envisageables, sans prix définitif, sont :

| Piste | Mécanisme | Point de vigilance |
|---|---|---|
| Offre gratuite limitée | Quotas d'appels et fonctionnalités restreints | Doit rester compatible avec le contrôle des coûts |
| Abonnement individuel | Montant récurrent par commerçant avec quotas inclus | Périodicité et montant à valider |
| Offre professionnelle | Fonctionnalités avancées et limites plus élevées | Périmètre à définir |
| Services ou fonctionnalités premium | Analyse approfondie, rapports enrichis, canaux supplémentaires | Dépend des fournisseurs et des capacités réellement activées |

Le document M5-0.3 mentionne un montant de **2 500 FCFA** comme tarif d'entrée envisagé, mais précise que sa périodicité et sa nature juridique ne sont pas définies. Il ne doit donc être présenté ni comme un abonnement mensuel, ni comme des frais d'activation, ni comme un prix validé. L'orientation non approuvée est une **formule à limites d'utilisation**, seule dont le coût de service est borné par construction et compatible avec la règle D3.

## 34. Structure des coûts

| Poste | Nature | Données disponibles |
|---|---|---|
| Infrastructure | Backend Render, frontend Cloudflare Pages | Aucun montant documenté |
| Base de données | PostgreSQL géré, sauvegardes | Aucun montant documenté |
| WhatsApp | Cloud API, numéro Business, templates | Non configuré ; aucun montant documenté |
| Consommation IA | LLM de compréhension, extraction, analyse ; tokens d'entrée/sortie, cache | Grilles publiques vérifiées le 30/11/2026 ; scénarios théoriques non validés |
| Transcription et synthèse vocale | Secondes audio, tokens audio | TTS désactivé ; aucun coût réel mesuré |
| Maintenance et support | Correctifs, recette, accompagnement pilote | Non chiffré |

Les scénarios de M5-0.3 fournissent des formules et des ordres de grandeur dérivés d'hypothèses non validées ; ils ne constituent pas un budget. Aucun taux de change officiel n'est documenté et aucune conversion RODI/USD n'est effectuée.

## 35. Viabilité économique

La viabilité repose sur trois leviers :

1. **Deterministic-first** : les règles locales gratuites traitent la majorité des parcours ; l'appel IA n'intervient qu'en cas de besoin.
2. **Quotas etBudget** : réservation atomique avant appel, quota par commerce et plafond global, blocage sans bascule automatique lorsque la limite est atteinte, traçabilité par commerce/fournisseur/fonctionnalité.
3. **Mesure avant décision** : ne fixer un prix qu'après collecte des volumes réels, de la part vocale, de la durée des audios, des coûts fixes et de la disposition à payer.

Le coût IA théorique apparaît très inférieur au tarif d'entrée envisagé à faible usage dans les scénarios documentés, mais l'usage élevé consomme une part nettement plus large de ce montant. Cette observation est une sensibilité de modèle, pas une conclusion commerciale.

# Partie VIII - Organisation et plan de réalisation

## 36. Organisation de l'équipe

Les rôles confirmés par les documents sont :

| Rôle | Responsabilité documentée |
|---|---|
| **Team Lead** | Arbitrage des décisions M5 et du périmètre, validation des orientations techniques et des points ouverts |
| **Product Lead** | Définition du périmètre MVP et de la promesse produit ; contribution Phase 2 du 24 novembre 2026 |
| **AI Tech Lead** | Rôle cité dans le présent cahier des charges ; aucune mention ni responsabilité individuelle correspondante n'a été trouvée dans le dépôt : **à confirmer** (rôle, titulaire et périmètre) |

Aucun nom de personne n'est associé à ces rôles dans les documents consultés : **À confirmer**. Les responsabilités individuelles non confirmées ne sont pas inventées. Aucune orientation technique attribuée à un mentor n'est documentée dans le dépôt ; le support des mentors est envisagé pour vérifier la pertinence du problème, la clarté de l'approche et la faisabilité des intégrations (`docs/BizSense_AI_Pitch_Bootcamp_Phases1-2.pptx`, slide 13). Les orientations techniques enregistrées sont attribuées au Team Lead (D1-D12, M5-0.7).

## 37. Répartition des responsabilités

Matrice RACI indicative, construite uniquement à partir des responsabilités confirmées. `R` = réalisateur, `A` = approbateur, `C` = consulté, `I` = informé, `?` = à attribuer.

| Activité | Team Lead | Product Lead | AI Tech Lead | Équipe / ? |
|---|---|---|---|---|
| Décision de périmètre MVP | A | R | C | I |
| Règles financières et invariants | A | C | I | R / ? |
| Architecture IA et liste des modèles | A | C | ? | R / ? |
| Politique de quotas et coûts | A | C | ? | R / ? |
| Intégration WhatsApp / Meta | A | C | C | R / ? |
| Frontend et espace administrateur | I | C | I | R / ? |
| Sécurité, audit, conformité | A | I | C | R / ? |
| Validation linguistique (Éwé, Mina) | A | C | C | R / locuteurs natifs à désigner |
| Pilote commerçants | A | R | C | R / référents terrain à désigner |
| Déploiement | A | I | C | R / ? |

Les cellules `?` identifient des responsabilités restant à attribuer explicitement par le Team Lead.

## 38. Phases du projet

| Phase | Objectif | État |
|---|---|---|
| 1. État actuel du MVP | Moteur financier, Web, assistant simulé, administration, documentation | **Existant** - en cours de consolidation |
| 2. Consolidation fonctionnelle | Huit opérations sur Web et WhatsApp, complétude, bilan | **En cours** - critères définis dans `DECISION_PERIMETRE_MVP.md` |
| 3. Optimisation et refactoring | Réduction de la dette technique, simplification des modules isolés | **Envisagé** - planning à valider |
| 4. Finalisation des intégrations | RodiumAI (liste de modèles), Meta Cloud API, transcription réelle, SMTP externe | **En attente** - identifiants et autorisations requis |
| 5. Tests et sécurité | Suite complète, tests d'isolation, revue des divergences 402/403/429, cookies httpOnly | **En cours** |
| 6. Déploiement | Validation de la configuration de production et du commit déployé | **À planifier** - aucun déploiement dans cette mission |
| 7. Expérimentation auprès des commerçants | Pilote 3-5 commerçants à Lomé, 2-4 semaines | **Préparé** - aucun commerçant contacté |
| 8. Améliorations futures | Anglais financier, Éwé/Mina, proactive, TTS, modules stock/fournisseurs | **Envisagé** - décisions préalables requises |

## 39. Livrables

| Phase | Livrables attendus |
|---|---|
| Consolidation | API et écrans pour les huit opérations ; bilan `COMPLET`/`PARTIEL`/`INSUFFISANT` ; documentation des écarts |
| Optimisation | Refactoring documenté, tests de non-régression, registre de dette technique mis à jour |
| Intégrations | Liste d'autorisation des modèles validée ; recette Meta réelle ; transcription testée sur voix humaines ; SMTP externe vérifié |
| Tests et sécurité | Rapport de suite complète, tests d'accès croisé, correction des divergences M5, revue des secrets |
| Déploiement | Configuration de production validée, `/health/ready` vert, preuve du commit déployé |
| Pilote | Protocole signé, consentements, journaux de bord, indicateurs mesurés, décision documentée |
| Améliorations | Corpus et validation native des langues, modèle de consentement proactif, décision sur stock/fournisseurs |

## 40. Critères de validation

Une fonctionnalité est considérée comme terminée et validée lorsque :

1. son comportement correspond à une fiche du catalogue fonctionnel ;
2. les règles métier et financières concernées sont respectées, y compris isolation multi-tenant ;
3. les tests automatisés couvrant le parcours passent, sans régression des invariants ;
4. aucune écriture financière n'est possible sans validation backend et confirmation explicite ;
5. les erreurs et ambiguïtés produisent une réponse honnête, sans invention ;
6. les journaux et l'audit contiennent les traces nécessaires, sans secret ni contenu sensible ;
7. le statut de la fonctionnalité est mis à jour dans ce document avec son niveau de preuve ;
8. pour une intégration externe, un test réel avec identifiants autorisés est effectué - sinon le statut reste « non exécuté ».

## 41. Risques et dépendances

| Type | Risque | Dépendance / mitigation |
|---|---|---|
| Technique | Repli automatique contraire à D3 sur `402`/`403`/`429` | Revue du factory d'analyse et de la passerelle ; statuts terminaux |
| Technique | Quota applicatif contourné sous concurrence | Réservation atomique ; limiteur partagé avant plusieurs workers |
| Technique | Jetons dans `localStorage` | Cookies `httpOnly`/`Secure`/`SameSite` et CSP avant production |
| Technique | Modèle STT utilisé pour la transcription alors qu'il est de génération | Vérifier `RODIUM_STT_MODEL` et l'endpoint audio |
| Financier | Aucun tarif chargé et aucun coût réel mesuré | Renseigner des grilles vérifiées ; ne pas inventer de coût |
| Financier | Périodicité du tarif d'entrée non définie | Décision du Team Lead avant tout chiffrage commercial |
| Humain | Rôles et titulaires non confirmés | Nomination explicite et mise à jour de la matrice RACI |
| Linguistique | Éwé et Mina annoncés à tort comme supportés | Maintenir le statut « indisponible » ; corpus natif distinct |
| Linguistique | Écriture financière en anglais non validée | Limiter l'anglais aux lectures seules et aux confirmations `yes`/`no` |
| Opérationnel | WhatsApp réel non validé | Recette Meta complète avant annonce d'un bot opérationnel |
| Opérationnel | Commit déployé non confirmé | Accès au tableau de bord et preuve de déploiement |
| Opérationnel | Pilote interrompu par un écart inexpliqué | Critères d'arrêt du protocole ; support joignable |

# Partie IX - Annexes

## Annexe A - Glossaire technique et métier

| Terme | Définition |
|---|---|
| **Argent attendu** | Solde calculé à partir du solde de départ et des opérations enregistrées sur la période |
| **Argent réel déclaré** | Solde déclaré par le commerçant, distinct d'un montant vérifié |
| **Écart** | Solde réel déclaré moins argent attendu |
| **Complétude** | Qualité de couverture de la période : `COMPLET`, `PARTIEL`, `INSUFFISANT` |
| **Créance** | Montant dû par un client à la suite d'une vente à crédit |
| **Contre-écriture** | Opération confirmée liée à une annulation par `reversal_of_id` |
| **PendingConfirmation** | Aperçu en attente de confirmation explicite, avec expiration |
| **Idempotence** | Propriété empêchant qu'une même demande produise deux écritures |
| **AI Gateway** | Point de passage unique des appels IA, avec quotas, validation et traçabilité |
| **Capability / fonctionnalité IA** | `understand_message`, `extract_sale`, `analyze_financial_snapshot`, `transcribe_audio` |
| **Fournisseur d'accès** | RodiumAI, point d'entrée des appels IA |
| **Éditeur du modèle** | Google, OpenAI, Anthropic, Mistral - distinct du fournisseur d'accès |
| **Token d'entrée / de sortie / en cache** | Unités de consommation rapportées ou estimées pour un appel IA |
| **STT / TTS** | Speech-to-Text / Text-to-Speech |
| **Multi-tenant** | Isolation stricte des données entre commerces |
| **D1-D12** | Douze arbitrages validés par le Team Lead pour l'architecture IA M5 |

## Annexe B - Catalogue des fonctionnalités (synthèse)

| ID | Fonctionnalité | Statut |
|---|---|---|
| F-01 | Gestion des ventes | Opérationnel ; extraction IA conditionnelle |
| F-02 | Gestion des dépenses | Opérationnel |
| F-03 | Gestion des liquidités | Opérationnel |
| F-04 | Gestion des créances | Opérationnel |
| F-05 | Gestion des paiements | Opérationnel |
| F-06 | Suivi des mouvements de caisse | Opérationnel |
| F-07 | Rapports hebdomadaires | Opérationnel |
| F-08 | Explication des écarts | Conditionnel (provider) |
| F-09 | Assistant conversationnel | Opérationnel (fr) ; partiel (en) |
| F-10 | Gestion des langues | Partiel |
| F-11 | Notifications proactives | Indisponible |
| F-12 | Fonctionnalités vocales | Partiel / conditionnel ; TTS indisponible |
| F-13 | Administration et supervision | Opérationnel ; IA à valider |
| F-14 | Sécurité et confidentialité | Opérationnel ; production à confirmer |
| F-15 | Catalogue produits | Opérationnel |

## Annexe C - Diagrammes des parcours principaux

Les diagrammes d'architecture, de flux IA, d'authentification et de vente sont intégrés aux sections 15, 20 et 9 au format Mermaid. Le diagramme ci-dessous résume le cycle hebdomadaire de rapprochement.

```mermaid
flowchart TD
  A["Opérations confirmées"] --> B["Soldes attendus backend"]
  C["Soldes réels déclarés"] --> D["Calcul de l'écart"]
  B --> D
  D --> E["Statut de complétude"]
  E --> F["Bilan hebdomadaire"]
  F --> G["Causes possibles et questions de contrôle"]
  G --> H["Vérification par le commerçant"]
```

## Annexe D - Tableaux des exigences fonctionnelles

| ID | Exigence | Priorité | Statut |
|---|---|---|---|
| FR-01 | Enregistrer les huit opérations MVP depuis le Web | Haute | Opérationnel |
| FR-02 | Enregistrer les huit opérations MVP depuis WhatsApp | Haute | Opérationnel en données simulées ; Cloud à configurer |
| FR-03 | Calculer les soldes côté backend | Haute | Opérationnel |
| FR-04 | Distinguer ventes à crédit et encaissements | Haute | Opérationnel |
| FR-05 | Bilan hebdomadaire avec statut de complétude | Haute | Opérationnel |
| FR-06 | Aperçu et confirmation explicite avant toute écriture | Haute | Opérationnel |
| FR-07 | Correction et annulation tracées | Haute | Opérationnel |
| FR-08 | Isolation multi-tenant | Haute | Opérationnel et testée |
| FR-09 | Liaison WhatsApp par code à usage unique | Haute | Opérationnel |
| FR-10 | Assistant conversationnel en français | Haute | Opérationnel |
| FR-11 | Consultations en lecture seule en anglais | Moyenne | Partiel |
| FR-12 | Analyse explicative d'un écart | Moyenne | Conditionnel |
| FR-13 | Suivi des quotas et coûts IA | Moyenne | Implémenté - à valider |
| FR-14 | Préférence linguistique persistée | Moyenne | Partiel |
| FR-15 | Notifications proactives | Basse | Indisponible |

## Annexe E - Tableaux des exigences non fonctionnelles

| ID | Exigence | Cible | Statut |
|---|---|---|---|
| NFR-01 | Aucun secret dans le frontend ou les logs | Respecté par conception ; à revérifier en production | Opérationnel |
| NFR-02 | Temps de réponse p50/p95 mesurés au pilote | À définir | À confirmer |
| NFR-03 | Timeouts par capacité configurables | Valeurs de développement non validées | Implémenté - à valider |
| NFR-04 | Un seul appel IA, pas de retry aveugle | Respecté dans la passerelle | Implémenté - à valider |
| NFR-05 | Quota atomique avant appel | Réservation en transaction | Implémenté - à valider |
| NFR-06 | Sauvegardes chiffrées et restauration documentée | Scripts présents | Implémenté - à confirmer |
| NFR-07 | Audit des écritures et accès sensibles | Journalisation structurée | Opérationnel |
| NFR-08 | Cookies `httpOnly` en production | Recommandation documentée | À faire |
| NFR-09 | Limiteur partagé entre workers | Redis requis | À faire si multi-worker |
| NFR-10 | Rétention audio/transcriptions définie | Consentement et politique distincts | À valider |

## Annexe F - Liste des décisions restant à prendre

| # | Décision attendue | Responsable | Référence |
|---|---|---|---|
| 1 | Validation du périmètre MVP recentré et de l'arrêt des modules stock/fournisseurs | Team Lead | `DECISION_PERIMETRE_MVP.md` |
| 2 | Liste d'autorisation des modèles par capacité | Team Lead | `M5_07_ARCHITECTURE_RODIUMAI.md` §3 |
| 3 | Valeurs numériques des quotas, paliers d'alerte et devise de reporting | Team Lead | `M5_03_POLITIQUE_COUTS_QUOTAS.md` §6, §11 |
| 4 | Nature et périodicité du montant de 2 500 FCFA | Team Lead | `M5_03` §9 |
| 5 | Timeouts et budget global d'un tour validés pour la production | Team Lead | D11 |
| 6 | Régime de rétention des transcriptions textuelles | Team Lead | D5 |
| 7 | Règle de bascule éventuelle, avec garde-fous | Team Lead | D3 |
| 8 | Correction des divergences 402/403/429 et du modèle STT | AI Tech Lead | `M5_07` §8, §13 |
| 9 | Attribution nominative des rôles et des responsabilités RACI | Team Lead | §36-37 |
| 10 | Configuration Meta et recette WhatsApp réelle | Team Lead / équipe intégration | `WHATSAPP_SETUP.md` |
| 11 | Locuteurs natifs distincts pour Éwé et Mina | Team Lead | D8 |
| 12 | Confirmation du commit déployé et de la configuration de production | Team Lead | `AI_MODERNIZATION_2026-11-30.md` §11 |
| 13 | Politique de consentement, horaires et templates pour le proactif | Product Lead / Team Lead | §19, F-11 |
| 14 | Coûts fixes à intégrer au modèle de rentabilité | Team Lead | `M5_03` §10.4 |
| 15 | Valider en production la liste d'autorisation et les identifiants alignés de `render.yaml`, sans appel réel n'ayant été effectué | Team Lead / AI Tech Lead à confirmer | §15.2, `M5_07_ARCHITECTURE_RODIUMAI.md` §3 |
| 16 | Harmoniser les timeouts entre les valeurs de développement M5 et celles du code | Team Lead | D11, §28 |
| 17 | Décision appliquée : annulation par contre-écriture, original `confirmed`, `FINANCIAL_RULES.md` réconcilié, sans changement financier | Team Lead | §9.10, `docs/FINANCIAL_RULES.md`, `docs/ARCHITECTURE_DECISIONS.md` ADR-02 |
| 18 | Confirmer l'existence et le périmètre du rôle AI Tech Lead | Team Lead | §36-37 |

## Annexe G - Références documentaires internes

| Document | Objet |
|---|---|
| `docs/DECISION_PERIMETRE_MVP.md` | Périmètre officiel du MVP et critères de sortie |
| `docs/FINANCIAL_RULES.md` | Règles financières de référence du backend |
| `docs/ASSISTANT_ACTION_CATALOG.md` | Catalogue des actions de l'assistant et statuts |
| `docs/ASSISTANT_MULTILINGUAL_STATUS.md` | Statut exact des quatre langues |
| `docs/AI_IO_ARCHITECTURE.md` | Architecture IA cible et décisions D1-D12 |
| `docs/AI_MODERNIZATION_2026-11-30.md` | État réel de la chaîne conversationnelle |
| `docs/M5_01_*` à `docs/M5_09_*` | Études, arbitrages, coûts, corpus et architecture RodiumAI - documents protégés, non modifiés |
| `docs/M5_CORPUS_GELE_2026-11-30.md`, `docs/M5_CLOTURE_IMPLEMENTATION.md` | Corpus gelé (60 cas, validation humaine intégrale) et clôture documentaire M5 ; seule une nouvelle version datée avec hash SHA-256 peut le modifier - non modifiés ici |
| `docs/REVUE_ET_VALIDATION_M5.md` | Registre des décisions validées |
| `docs/INTEGRATIONS_STATUS.md` | Statut des intégrations et preuves de test |
| `docs/ENDPOINTS.md`, `docs/DATAMODEL.md` | Contrats API et modèle de données |
| `docs/PRODUCTION_ARCHITECTURE.md`, `docs/DEPLOYMENT.md`, `docs/CLOUDFLARE_PAGES.md` | Infrastructure et déploiement |
| `docs/BACKUP_AND_RESTORE.md`, `docs/OBSERVABILITE.md`, `docs/SECURITY_AND_ACCESS.md` | Exploitation, supervision et sécurité |
| `docs/PILOTE_COMMERCIAL_PROTOCOLE.md` | Protocole d'expérimentation auprès des commerçants |
| `README.md` | Démarrage, fonctionnalités connectées et limites connues |

---

*Cahier des charges version 1.0 établi à partir de l'audit du dépôt BizSense AI au 30 novembre 2026. Aucune base de données, aucun document M5 protégé, aucune donnée de production et aucune configuration de production n'a été modifié. Aucune migration n'a été ajoutée ni modifiée pour production ; aucun déploiement n'a été effectué. La phase de clôture applique des corrections techniques ciblées (tests, sécurité, traçabilité IA) documentées dans `docs/PROJECT_STATUS.md` et `docs/TECHNICAL_DECISIONS.md`.*
