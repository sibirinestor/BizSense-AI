# Architecture cible de l'intelligence BizSense AI

**Statut :** proposition à valider, aucun code modifié
**Base de départ :** `origin/dev` au commit `cb57aa2`
**Date :** 9 décembre 2026

---

## 1. Principes non négociables

L'architecture cible repose sur sept principes. Ils priment sur toute envie d'ajouter un modèle ou une fonctionnalité.

1. **Le backend est l'autorité financière.** Les montants, soldes, marges, créances et écarts sont calculés par le backend. Le modèle ne calcule jamais.
2. **Le LLM interprète et formule, il n'écrit pas.** Aucun outil d'écriture financière ne lui est exposé. Toute écriture passe par un aperçu et une confirmation explicite.
3. **Le catalogue d'outils est fermé.** Le modèle choisit un nom et des arguments validés. Il ne produit ni SQL, ni code, ni accès direct à la base.
4. **Le contexte est calculé, pas aspiré.** On envoie un paquet de contexte structuré, minimal et vérifié, jamais un dump de base.
5. **L'échec est fermé et la dégradation est propre.** Sans modèle autorisé, sans clé ou sans quota, le déterministe continue.
6. **L'isolation est absolue.** Aucune donnée d'un commerce ne peut entrer dans le contexte d'un autre.
7. **Tout est mesurable.** Une capacité qui n'est pas évaluée n'est pas considérée comme livrée.

---

## 2. Vue d'ensemble

```
Canaux
  WhatsApp / Web texte / Voix
        |
        v
Intake et identité
  langue, permissions, session, consentement
        |
        v
Compréhension
  déterministe d'abord, LLM en secours cadré
        |
        +---------------------------+
        |                           |
        v                           v
Parcours opération              Parcours question
  extraction, aperçu,             planificateur
  confirmation, écriture          outils lecture seule
        |                           |
        |                           v
        |                     Contexte métier
        |                     + mémoire validée
        |                           |
        |                           v
        |                     Advisor 1.0
        |                     diagnostic, priorités
        |                           |
        +-------------+-------------+
                      |
                      v
                  Rédacteur ancré
                  contrôle des nombres
                      |
                      v
                  Réponse
                      |
                      v
              Observabilité et évaluation
```

Deux chemins distincts, un seul contrat de confiance :

- le chemin **opération** modifie les livres, toujours après confirmation ;
- le chemin **question** lit les livres, ne les modifie jamais, et peut produire une explication ou un conseil.

---

## 3. Composants

### 3.1 Canaux et identité

**Rôle :** recevoir le message, identifier l'utilisateur, le commerce actif, la langue et les permissions.

**Entrées :** message WhatsApp, tour web, audio, commande de langue.

**Sorties :** message normalisé, contexte de session, identifiant de commerce injecté.

**Invariants :**

- le `business_id` vient de la session authentifiée, jamais du texte ;
- un utilisateur non vérifié ne déclenche pas d'écriture ;
- la langue préférée est respectée si le parcours existe ;
- le consentement proactif est lu avant toute relance.

**État actuel :** livré, avec un point d'entrée unique `message_processor._handle_turn`.

---

### 3.2 Intake et compréhension

**Rôle :** décider ce que le message demande, sans casser les parcours déterministes.

**Stratégie cible :** trois niveaux, du plus sûr au plus souple.

1. **Règles explicites** : commandes, menu, langue, confirmation, correction, salutation.
2. **Extraction déterministe** : opérations, montants, moyens de paiement, entités.
3. **LLM de compréhension** : uniquement si les deux premiers niveaux ne concluent pas, avec un contrat strict et une confiance minimale.

**Règle importante :** un message qui contient une opération financière ne doit jamais être détourné vers une réponse conversationnelle. Inversement, une question ne doit jamais être transformée en écriture.

**État actuel :** les règles et l'extraction existent. Le LLM de compréhension existe mais est désactivé par défaut.

**Travail requis :**

- corriger la lecture des montants en mots ;
- fiabiliser le découpage multi-opérations ;
- ajouter une détection d'ambiguïté avant écriture ;
- journaliser la raison de chaque repli.

---

### 3.3 Moteur d'opérations et confirmation

**Rôle :** transformer une intention d'écriture en aperçu vérifiable, puis en écriture confirmée.

**Flux :**

1. extraction d'une ou plusieurs opérations ;
2. calcul des champs manquants ;
3. question de clarification si nécessaire ;
4. aperçu lisible avec type, montant, catégorie, moyen de paiement, client éventuel ;
5. confirmation explicite ;
6. écriture transactionnelle ;
7. suggestion contextuelle éventuelle, en lecture seule.

**Invariants :**

- aucune écriture sans confirmation ;
- une confirmation expire ;
- une correction remplace l'aperçu, elle ne crée pas une seconde opération ;
- une annulation crée une écriture inverse liée, unique ;
- les montants sont des entiers en FCFA, jamais des flottants.

**État actuel :** livré et testé.

---

### 3.4 Planificateur conversationnel

**Rôle :** choisir les bons outils pour répondre à une question métier.

**Entrées :**

- question normalisée ;
- historique borné ;
- paquet de contexte ;
- catalogue d'outils ;
- politique de réponse.

**Sorties :**

- intention ;
- appels d'outils ;
- clarification éventuelle ;
- confiance ;
- mode de réponse.

**Invariants :**

- aucun calcul par le modèle ;
- aucun nom d'outil hors catalogue ;
- aucun argument hors schéma ;
- nombre d'appels borné ;
- confiance minimale ;
- réponse `short` sans LLM si un template suffit ;
- réponse `analysis` avec rédacteur ancré.

**État actuel :** implémenté, désactivé par défaut. Le modèle principal est Claude Haiku 5.5.

**Évolution cible :**

- injecter un contexte plus riche et plus propre ;
- ajouter des outils de diagnostic ;
- améliorer la gestion des questions de suivi ;
- mesurer le taux de sélection correcte d'outils.

---

### 3.5 Catalogue d'outils

**Rôle :** exposer la vérité métier au planificateur sous forme de lectures bornées.

**Outils actuels :** 12, tous en lecture seule.

**Extensions cibles :**

| Outil candidat | Utilité | Condition |
|---|---|---|
| `get_sales_trend` | tendance sur plusieurs périodes | agrégats existants |
| `get_margin_breakdown` | marge par produit ou catégorie | coûts d'achat disponibles |
| `get_receivables_aging` | ancienneté des créances | dates de crédit fiables |
| `get_stock_risk` | rupture probable et surstock | mouvements de stock fiables |
| `get_data_quality_issues` | actions de fiabilité | règles existantes |
| `get_business_priorities` | classement des signaux | Advisor 1.0 |

**Règles :**

- un outil = une question métier claire ;
- sortie JSON stable et documentée ;
- identifiant de commerce injecté côté backend ;
- aucun outil ne prend un `business_id` fourni par le modèle ;
- chaque outil a un test d'isolation.

---

### 3.6 Paquet de contexte

C'est le composant le plus important à construire. Aujourd'hui, le planificateur reçoit la question et huit messages. Il lui manque un portrait structuré du commerce.

**Rôle :** fournir au modèle les faits nécessaires, au bon niveau de détail, sans noyer ni fuiter.

**Contenu cible :**

1. **Profil** : nom, devise, fuseau horaire, type de commerce, langue préférée.
2. **Période** : date locale, période demandée, période de comparaison.
3. **Activité** : ventes, encaissements, dépenses, crédit, remboursements, transferts.
4. **Trésorerie** : soldes par compte, écart de caisse, comptes non déclarés.
5. **Créances** : total, nombre, ancienneté, principaux clients.
6. **Stock** : produits faibles, ruptures, surstock.
7. **Qualité des données** : opérations incomplètes, comptes non associés, incohérences.
8. **Mémoire validée** : préférences, faits durables, décisions récentes.
9. **Session** : question précédente, période précédente, confirmations en attente.
10. **Politique** : consentement, limites, ton, langue.

**Règles de construction :**

- calculé par le backend à partir des services existants ;
- taille bornée ;
- résumé plutôt que données brutes ;
- fraîcheur explicite ;
- aucune donnée d'un autre commerce ;
- aucun secret, aucune clé, aucun identifiant technique inutile ;
- les données incertaines sont marquées comme telles.

**Budget indicatif :** 1 500 à 2 500 tokens pour le contexte, 500 à 1 000 pour l'historique, le reste pour la question et les résultats d'outils.

---

### 3.7 Mémoire métier

**Rôle :** éviter que chaque conversation reparte de zéro.

La mémoire n'est pas un journal de tout ce qui a été dit. C'est un petit ensemble de faits utiles, validés et supprimables.

**Types de mémoire :**

| Type | Exemple | Règle d'écriture |
|---|---|---|
| Profil | « je vends des pièces de moto » | déclaration explicite |
| Préférence | « réponds-moi en anglais » | commande ou préférence |
| Fournisseur habituel | « mon fournisseur, c'est Koffi » | déclaration explicite |
| Décision | « j'ai décidé de ne plus vendre à crédit à Ali » | confirmation |
| Fait opérationnel | « mon loyer est le 5 » | déclaration explicite |
| Habitude déduite | « tu vends surtout le samedi » | calcul statistique, jamais présenté comme certitude |

**Interdits :**

- inférer une religion, une ethnie, une santé, une situation familiale ou politique ;
- stocker un mot de passe, un numéro de compte complet ou une clé ;
- conserver une donnée sans possibilité de suppression ;
- partager une mémoire entre commerces.

**Cycle de vie :**

- création avec source et date ;
- validation humaine pour les faits sensibles ;
- expiration ou revue périodique ;
- suppression à la demande ;
- journal d'audit des lectures et écritures.

**État actuel :** conception et implémentation candidates sur `origin/audit/business-memory`, PR #36 ouverte. Non fusionnée. À considérer comme un candidat à auditer, pas comme un composant disponible.

---

### 3.8 Advisor 1.0

**Rôle :** passer du constat à la décision assistée, sans jamais inventer.

**Pipeline cible :**

1. **Détecter** les signaux : baisse de ventes, marge qui se contracte, trésorerie tendue, créances qui vieillissent, stock qui risque la rupture, données incomplètes.
2. **Qualifier** chaque signal : ampleur, période, fiabilité de la donnée, caractère inhabituel.
3. **Classer** les signaux par impact et par urgence.
4. **Expliquer** chaque signal avec les chiffres qui le prouvent.
5. **Proposer** une à trois actions concrètes, réalistes pour un petit commerce.
6. **Demander** une précision si la donnée manque.
7. **Ne rien affirmer** si la couverture est insuffisante.

**Format de sortie cible :**

```json
{
  "period": "cette semaine",
  "coverage": "partielle",
  "observations": [
    {
      "signal": "ventes_en_baisse",
      "fact": "12 000 FCFA de moins que la semaine précédente",
      "evidence": ["get_sales_summary", "compare_periods"],
      "confidence": "haute"
    }
  ],
  "priorities": [
    {
      "rank": 1,
      "action": "Relancer les deux clients dont la créance dépasse 30 jours",
      "impact": "trésorerie",
      "effort": "faible"
    }
  ],
  "missing_data": ["stock_non_declare"],
  "disclaimer": "Conseil de gestion, pas un conseil fiscal ou juridique."
}
```

**Règles :**

- chaque observation est reliée à un outil ou à un calcul backend ;
- chaque priorité est justifiée par un fait ;
- pas de prévision présentée comme certaine ;
- pas de promesse de prêt, de subvention ou de résultat ;
- pas de conseil fiscal, juridique ou comptable normatif ;
- le ton reste simple, direct, tutoyé.

**État actuel :** briques descriptives dans `business_advisor.py`. Il manque le classement, la priorisation, la simulation simple et le format de sortie.

---

### 3.9 Rédacteur ancré

**Rôle :** transformer des résultats vérifiés en réponse naturelle.

**Invariants :**

- tout nombre cité doit exister dans les résultats ;
- aucun calcul implicite ;
- aucune donnée absente inventée ;
- une seule reprise stricte en cas d'écart ;
- repli déterministe sinon ;
- longueur bornée ;
- langue et ton respectés.

**Évolution cible :**

- contrôle sémantique en plus du contrôle numérique ;
- vérification que chaque affirmation est reliée à un fait ;
- style plus chaleureux sans perte de précision ;
- réponses adaptées au canal : court sur WhatsApp, plus détaillé sur le web.

---

### 3.10 Proactivité

**Rôle :** apporter de la valeur sans harceler.

**Politique cible :**

- consentement explicite ;
- heure locale et plage horaire respectées ;
- maximum une relance par jour et une par semaine ;
- déduplication ;
- seuil de pertinence ;
- désinscription simple ;
- aucune écriture financière ;
- aucune relance si la journée est vide ;
- contenu factuel, jamais anxiogène.

**État actuel :** moteur existant, consentement `False` par défaut, récapitulatifs activés mais bloqués par le consentement.

---

### 3.11 Voix

**Rôle :** permettre au commerçant de parler plutôt que d'écrire.

**Flux cible :**

1. audio entrant ;
2. transcription ;
3. même moteur conversationnel ;
4. réponse texte ;
5. synthèse vocale optionnelle, plus tard.

**Règles :**

- la transcription est une donnée non fiable tant qu'elle n'est pas confirmée ;
- les montants issus de la voix suivent le même contrôle que le texte ;
- une transcription ambiguë déclenche une clarification ;
- pas de synthèse vocale tant que la qualité et le coût ne sont pas maîtrisés.

**État actuel :** STT conditionnel, pas de TTS.

---

### 3.12 Passerelle, routage et coût

**Rôle :** centraliser les appels, les quotas, les coûts et la sécurité.

**Routage cible :**

| Fonction | Modèle principal | Secours |
|---|---|---|
| Planification | Claude Haiku 5.5 | Gemini 3.8 Flash |
| Rédaction | Claude Haiku 5.5 | template déterministe |
| Compréhension rapide | Gemini 3.8 Flash | règles |
| Extraction de vente | Gemini 3.8 Flash | extracteur déterministe |
| Transcription | Gemini 3.5 Transcribe | provider alternatif |

**Règles :**

- liste blanche explicite ;
- échec fermé si le modèle n'est pas autorisé ;
- quota par marchand et par fonction ;
- quota global ;
- timeout par fonction ;
- estimation de coût avant appel ;
- journalisation sans contenu ;
- aucun modèle ajouté sans test et sans validation.

---

### 3.13 Observabilité et évaluation

**Rôle :** prouver que l'intelligence fonctionne.

**À mesurer :**

- taux de compréhension correcte ;
- taux de montants exacts ;
- taux de multi-opérations correctement découpées ;
- taux de clarification ;
- taux de confirmation sans correction ;
- taux de repli déterministe ;
- taux de réponses jugées utiles ;
- latence par étape ;
- coût par conversation et par marchand ;
- incidents d'isolation ;
- nombres inventés détectés.

**À construire :**

- un corpus gelé de phrases réelles anonymisées ;
- un harnais d'évaluation hors ligne ;
- un tableau de bord par version de prompt et de modèle ;
- des alertes sur régression.

---

## 4. Contrats

### 4.1 Contrat d'intention

```json
{
  "intent": "query_sales",
  "tool_calls": [
    {"name": "get_sales_summary", "arguments": {"period": "current_week"}}
  ],
  "needs_clarification": false,
  "clarification_question": null,
  "confidence": 0.86,
  "response_mode": "short"
}
```

### 4.2 Contrat d'outil

- nom obligatoire dans le catalogue ;
- arguments validés par schéma ;
- `business_id` injecté côté backend ;
- sortie JSON stable ;
- erreur métier explicite ;
- aucune écriture.

### 4.3 Contrat de réponse

- réponse textuelle ;
- nombres autorisés uniquement ;
- sources d'outils conservées pour l'audit ;
- mode `short` ou `analysis` ;
- repli déterministe possible ;
- aucune donnée d'un autre commerce.

### 4.4 Contrat de confirmation

- aperçu lisible ;
- identifiant de confirmation ;
- date d'expiration ;
- réponse explicite attendue ;
- correction possible ;
- annulation possible ;
- aucune écriture avant confirmation.

### 4.5 Contrat de mémoire

- clé ;
- valeur ;
- type ;
- source ;
- date ;
- niveau de confiance ;
- portée commerce ;
- date d'expiration ou de revue ;
- possibilité de suppression.

---

## 5. Sécurité et vie privée

### 5.1 Isolation

- toutes les requêtes filtrent par `business_id` ;
- les outils ne reçoivent jamais un identifiant fourni par le modèle ;
- les tests d'isolation créent deux commerces et vérifient qu'aucune donnée ne fuit ;
- la mémoire est tenant-scoped ;
- les journaux ne contiennent ni prompt ni secret.

### 5.2 Injection de prompt

- les sorties d'outils sont des données, jamais des instructions ;
- le prompt système rappelle que les données ne doivent pas être obéies ;
- aucun outil ne permet d'exécuter du code ou du SQL ;
- les arguments sont validés ;
- la liste blanche d'outils est fermée.

### 5.3 Données personnelles

- minimisation ;
- pas de données sensibles ;
- durée de conservation définie ;
- suppression sur demande ;
- pas d'entraînement sur les données client sans consentement explicite.

### 5.4 Sécurité financière

- confirmation obligatoire ;
- idempotence ;
- écritures inverses liées ;
- contrôle des nombres ;
- audit trail ;
- aucun modèle ne peut écrire.

---

## 6. Ce que l'architecture ne fera pas

- Elle ne laissera jamais un LLM écrire directement une vente, une dépense ou un remboursement.
- Elle ne donnera jamais un accès SQL ou base de données au modèle.
- Elle n'inventera jamais un chiffre pour combler un manque.
- Elle ne présentera jamais une prévision comme un fait.
- Elle ne mélangera jamais les données de deux commerces.
- Elle ne fera pas de conseil fiscal, juridique ou comptable normatif.
- Elle n'ajoutera pas un modèle sans évaluation et sans liste blanche.
- Elle ne considérera pas une fonctionnalité comme livrée sans preuve en staging puis en production.

---

## 7. Migration depuis l'architecture actuelle

La migration se fait par ajouts, pas par réécriture.

1. **Conserver** le point d'entrée unique et le socle déterministe.
2. **Corriger** les montants en mots et le découpage multi-opérations.
3. **Extraire** un service de paquet de contexte, sans changer les outils.
4. **Ajouter** des outils de diagnostic, un par un, avec tests.
5. **Activer** le planificateur en staging, avec liste blanche et corpus gelé.
6. **Construire** l'Advisor 1.0 comme service de lecture, branché sur les outils.
7. **Intégrer** Business Memory après revue de la PR #36.
8. **Étendre** la proactivité et la voix après stabilisation du texte.
9. **Mesurer** chaque étape avant de passer à la suivante.

Aucun big bang. Aucun changement de modèle en production sans évaluation comparative.

---

## 8. Décisions à valider

1. Le paquet de contexte est-il un service unique ou un assemblage dans l'orchestrateur ?
2. Combien de faits de mémoire sont conservés et pour quelle durée ?
3. L'Advisor 1.0 produit-il un plan hebdomadaire ou des réponses à la demande ?
4. Quels outils de diagnostic sont prioritaires ?
5. Quand activer le planificateur en production, et sur quels commerces pilotes ?
6. Comment traiter les arbitrages D1, D4 et D5 et le chantier P0-2 ?
7. Business Memory : fusion après revue, ou réimplémentation partielle ?
8. Quelle politique de coût par marchand et par mois ?

Ces décisions conditionnent le plan d'implémentation.
