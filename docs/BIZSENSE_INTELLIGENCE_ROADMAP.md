# Roadmap d'intelligence BizSense AI

**Statut :** proposition à valider, aucun engagement de date
**Base :** `origin/dev` au commit `cb57aa2`
**Date :** 9 décembre 2026

---

## 1. Point de départ

La roadmap part de ce qui existe réellement, pas de ce qui est souhaité.

Acquis :

- socle déterministe fiable ;
- confirmation explicite des écritures ;
- 12 outils de lecture ;
- planificateur et rédacteur implémentés mais désactivés ;
- rapports et Advisor descriptif ;
- proactivité sous consentement ;
- voix entrante conditionnelle ;
- passerelle IA avec quotas et liste blanche.

Manques bloquants :

- montants en mots mal lus dans certains chemins ;
- multi-opérations partiellement découpé ;
- contexte métier pauvre ;
- mémoire absente de `dev` ;
- Advisor limité au constat ;
- pas de preuve terrain ni de tableau de bord qualité ;
- production non redéployée depuis les dernières fusions.

La roadmap corrige d'abord les fondations, puis active l'intelligence, puis construit la différenciation.

---

## 2. Principes de séquencement

1. **Fiabilité avant intelligence.** Un modèle qui raisonne sur un montant faux est un risque, pas un progrès.
2. **Mesure avant activation.** Aucune fonctionnalité LLM ne passe en production sans corpus gelé et seuils.
3. **Lecture avant écriture.** L'Advisor et la mémoire ne doivent jamais élargir le pouvoir d'écriture du modèle.
4. **Petits lots.** Chaque chantier est une branche isolée, réversible, testée.
5. **Aucune régression silencieuse.** Un repli doit être visible dans les métriques.
6. **Pas de promesse en avance.** Une capacité reste « non disponible » tant qu'elle n'est pas prouvée.

---

## 3. Phase 0 : stabiliser et mesurer

**Durée indicative :** 1 à 2 semaines
**Objectif :** rendre l'existant observable et déployable avant d'ajouter de l'intelligence.

### Périmètre

- vérifier la configuration de production : clés, providers, liste blanche, quotas ;
- redéployer le backend Render depuis `dev` selon la procédure manuelle ;
- documenter la configuration réellement active ;
- construire un premier tableau de bord : latence, coût, taux de repli, erreurs ;
- figer un corpus de 100 à 200 phrases représentatives ;
- ajouter des tests de non-régression sur les montants ;
- mesurer l'état de départ sur le corpus.

### Livrables

- fiche de configuration active ;
- rapport de déploiement ;
- corpus gelé versionné ;
- tableau de bord initial ;
- baseline chiffrée.

### Critères de sortie

- backend de production aligné sur `dev` ;
- corpus exécutable en une commande ;
- baseline publiée ;
- aucun secret dans le dépôt.

### Risques

- déploiement manuel Render ;
- quotas ou crédits insuffisants ;
- configuration divergente entre local, staging et production.

---

## 4. Phase 1 : fiabiliser la compréhension

**Durée indicative :** 2 à 3 semaines
**Objectif :** garantir que les montants et les opérations sont correctement lus avant de parler d'intelligence.

### Périmètre

1. **Montants en mots**
   - brancher `find_word_amounts` et `parse_french_number` sur le chemin d'extraction ;
   - gérer « mille », « millions », « quinze mille », « trente mille », « deux mille cinq cents » ;
   - éviter les doublons entre montant numérique et montant en mots ;
   - tester les devises, les virgules et les espaces insécables.

2. **Multi-opérations**
   - découper vente, dépense, remboursement et transfert dans un même message ;
   - ne jamais perdre silencieusement une opération ;
   - demander une clarification si le découpage est ambigu ;
   - afficher toutes les opérations dans un seul aperçu.

3. **Champs manquants**
   - améliorer la détection du moyen de paiement ;
   - gérer les ventes à crédit avec client ;
   - gérer les remboursements partiels ;
   - ne pas demander une information déjà présente.

4. **Formulations locales**
   - « 30 mille », « 2 sacs à 1500 », « j'ai payé le transport », « on m'a remis » ;
   - « c'est une dépense », « non, c'était à crédit » ;
   - corrections après aperçu.

### Livrables

- extraction fiabilisée ;
- tests unitaires et scénarios ;
- corpus de phrases multi-opérations ;
- rapport de couverture.

### Critères de sortie

- 95 % de montants exacts sur le corpus ;
- 90 % de multi-opérations correctement découpées ;
- 0 opération perdue silencieusement sur les scénarios testés ;
- taux de clarification en baisse sur les phrases courantes.

### Risques

- régressions sur les parcours existants ;
- confusion entre montant total et prix unitaire ;
- phrases volontairement ambiguës.

---

## 5. Phase 2 : activer la conversation ancrée

**Durée indicative :** 2 à 3 semaines
**Objectif :** faire fonctionner le planificateur et le rédacteur en staging, puis en production pilote.

### Périmètre

1. **Paquet de contexte**
   - construire un service de contexte métier ;
   - inclure profil, période, activité, trésorerie, créances, stock, qualité ;
   - borner la taille ;
   - tester l'isolation.

2. **Planificateur**
   - activer en staging avec Claude Haiku 5.5 ;
   - liste blanche explicite ;
   - quota et timeout ;
   - mesurer la sélection d'outils ;
   - comparer avec Gemini 3.8 Flash sur la compréhension rapide.

3. **Rédacteur**
   - vérifier l'ancrage numérique ;
   - améliorer la clarté ;
   - conserver le repli déterministe ;
   - mesurer la qualité perçue.

4. **Suivi de conversation**
   - étendre `conversation_context.py` ;
   - gérer « et hier ? », « et la semaine dernière ? », « et mes dépenses ? », « pourquoi ? » ;
   - conserver la période et le thème précédents.

### Livrables

- service de contexte ;
- activation staging documentée ;
- rapport comparatif des modèles ;
- tests de non-invention ;
- tableau de bord qualité.

### Critères de sortie

- 90 % de réussite sur 50 scénarios de questions ;
- 0 nombre inventé sur le corpus ;
- taux de repli inférieur à 10 % sur les intentions couvertes ;
- latence p95 inférieure à 8 secondes pour une réponse analytique ;
- coût par conversation documenté.

### Risques

- dépendance à la qualité du provider ;
- coût imprévu ;
- réponses plates malgré un modèle correct ;
- injection de prompt via données.

---

## 6. Phase 3 : Advisor 1.0

**Durée indicative :** 3 à 4 semaines
**Objectif :** passer du constat à la décision assistée, sans sortir du périmètre de prudence.

### Périmètre

1. **Moteur de signaux**
   - ventes en baisse ;
   - marge qui se contracte ;
   - trésorerie tendue ;
   - créances qui vieillissent ;
   - stock à risque ;
   - données incomplètes.

2. **Classement**
   - impact ;
   - urgence ;
   - fiabilité de la donnée ;
   - effort de l'action.

3. **Explication**
   - chaque constat est relié à des chiffres ;
   - chaque cause possible est présentée comme hypothèse, pas comme certitude.

4. **Actions**
   - une à trois actions concrètes ;
   - ton tutoyé, sans jargon ;
   - pas de promesse de résultat.

5. **Revue hebdomadaire**
   - synthèse des signaux ;
   - priorités de la semaine ;
   - question de clarification si nécessaire.

### Livrables

- service Advisor 1.0 ;
- nouvel outil `get_business_priorities` ;
- format de sortie structuré ;
- tests de prudence ;
- rapport d'évaluation humaine.

### Critères de sortie

- 100 % des observations reliées à une preuve ;
- 0 conseil fiscal, juridique ou comptable normatif ;
- 70 % des recommandations jugées utiles par un panel ;
- 50 % des utilisateurs pilotes appliquent au moins une action ;
- aucune donnée inventée.

### Risques

- conseils génériques ;
- surcharge cognitive ;
- inquiétude inutile du commerçant ;
- conflit entre prudence et utilité.

---

## 7. Phase 4 : Business Memory

**Durée indicative :** 3 à 4 semaines, après revue de la PR #36
**Objectif :** donner une continuité utile sans construire un dossier intrusif.

### Prérequis

- revue humaine de la PR #36 ;
- décision : fusion, adaptation ou réimplémentation ;
- modèle de données tenant-scoped ;
- politique de suppression ;
- test d'isolation.

### Périmètre

1. **Faits validés**
   - profil du commerce ;
   - fournisseur habituel ;
   - jour de loyer ;
   - préférences de réponse ;
   - décisions explicites.

2. **Mémoire épisodique**
   - décisions récentes ;
   - actions recommandées et suivies ;
   - corrections récurrentes.

3. **Habitudes calculées**
   - jours forts ;
   - produits récurrents ;
   - clients réguliers ;
   - présentées comme tendances, jamais comme certitudes.

4. **Contrôles**
   - source ;
   - date ;
   - confiance ;
   - expiration ;
   - suppression ;
   - audit.

### Livrables

- mémoire intégrée ;
- interface de consultation et suppression ;
- tests d'isolation ;
- politique de conservation ;
- rapport de conformité.

### Critères de sortie

- 0 fuite entre commerces ;
- 95 % de précision sur les faits stockés ;
- suppression effective en moins de 24 heures ;
- aucune donnée sensible ;
- mémoire utilisée dans au moins 30 % des conversations pilotes.

### Risques

- mémoire fausse ou obsolète ;
- sur-collecte ;
- complexité produit ;
- conflit avec la PR #36.

---

## 8. Phase 5 : proactivité, voix et langues

**Durée indicative :** 3 à 4 semaines
**Objectif :** étendre les canaux sans dégrader la confiance.

### Périmètre

1. **Proactivité**
   - politique de fréquence ;
   - plage horaire ;
   - seuil de pertinence ;
   - désinscription ;
   - mesure de l'utilité.

2. **Voix**
   - STT fiable ;
   - clarification des transcriptions ambiguës ;
   - réponse texte ;
   - synthèse vocale seulement si la qualité est prouvée.

3. **Langues**
   - français consolidé ;
   - anglais complet sur les parcours principaux ;
   - éwé et mina après validation humaine, pas par simple traduction automatique.

### Critères de sortie

- taux de désinscription proactif inférieur à 5 % ;
- 90 % de transcriptions exploitables sur le corpus ;
- anglais validé sur les scénarios principaux ;
- aucune promesse de langue non disponible.

---

## 9. Phase 6 : différenciation mesurée

**Durée :** continu
**Objectif :** transformer la fiabilité en avantage perçu.

### Axes

- plan d'action hebdomadaire personnalisé ;
- comparaison de périodes expliquée ;
- détection d'anomalies ;
- conseils de trésorerie ;
- préparation de la journée ;
- apprentissage des formulations locales ;
- benchmark public de fiabilité.

### Ce qui ne doit pas devenir une promesse

- prédiction de vente ;
- score de crédit ;
- conseil fiscal ;
- garantie de rentabilité ;
- automatisation comptable complète.

---

## 10. Matrice de priorité

### P0 : bloquant

| Chantier | Pourquoi |
|---|---|
| Montants en mots | erreur financière directe |
| Multi-opérations | perte silencieuse d'opérations |
| Configuration et déploiement | capacités invisibles |
| Corpus et métriques | aucune preuve sans mesure |
| P0-2 sur les signes des écritures inverses | cohérence des rapports |

### P1 : fort impact

| Chantier | Pourquoi |
|---|---|
| Paquet de contexte | qualité des réponses |
| Activation du planificateur | intelligence réelle |
| Advisor 1.0 | différenciation |
| Business Memory après PR #36 | continuité |
| Suivi de conversation | naturel |

### P2 : plus tard

| Chantier | Pourquoi |
|---|---|
| Synthèse vocale | coût et complexité |
| Éwé et mina | validation humaine nécessaire |
| Prévisions avancées | risque de fausse certitude |
| Apprentissage automatique en ligne | risque éthique et technique |

---

## 11. Métriques et seuils

### Métriques de confiance

| Métrique | Cible | Mesure |
|---|---|---|
| Nombres inventés | 0 | contrôle automatique |
| Fuite entre commerces | 0 | tests d'isolation |
| Écriture sans confirmation | 0 | audit des états |
| Montants exacts | ≥ 95 % | corpus gelé |
| Multi-opérations correctes | ≥ 90 % | corpus dédié |
| Réponses reliées à une preuve | 100 % | revue |

### Métriques d'usage

| Métrique | Cible | Mesure |
|---|---|---|
| Réussite des 50 scénarios | ≥ 90 % | harnais |
| Confirmations sans correction | ≥ 85 % | production |
| Taux de repli | < 10 % | journaux |
| Utilisateurs hebdomadaires actifs | croissance | analytics |
| Recommandations jugées utiles | ≥ 70 % | panel |
| Actions appliquées | ≥ 50 % | suivi |

### Métriques techniques

| Métrique | Cible | Mesure |
|---|---|---|
| Latence déterministe p95 | < 2 s | traces |
| Latence analytique p95 | < 8 s | traces |
| Coût par conversation | défini après pilote | comptabilité IA |
| Disponibilité | ≥ 99 % | monitoring |
| Erreurs de quota | < 1 % | alertes |

---

## 12. Dépendances et décisions

### Dépendances bloquantes

- validation de la PR #36 avant mémoire ;
- arbitrages D1, D4 et D5 avant extension des rapports ;
- P0-2 avant de considérer les ventilations comme fiables ;
- redéploiement production avant toute preuve terrain ;
- liste blanche et clés avant toute activation LLM.

### Décisions à prendre

1. Quel périmètre pilote pour l'activation ?
2. Quel budget IA mensuel par marchand ?
3. Fusion ou adaptation de Business Memory ?
4. Quel niveau de détail dans le paquet de contexte ?
5. Quels outils de diagnostic en premier ?
6. Quelle politique de conservation de la mémoire ?
7. Quelle place pour la voix dans le produit ?
8. Quand considérer une phase comme terminée ?

---

## 13. Estimation d'ensemble

| Phase | Effort | Dépendance |
|---|---|---|
| Phase 0 | 1 à 2 semaines | aucune |
| Phase 1 | 2 à 3 semaines | Phase 0 |
| Phase 2 | 2 à 3 semaines | Phase 1 |
| Phase 3 | 3 à 4 semaines | Phase 2 |
| Phase 4 | 3 à 4 semaines | PR #36, Phase 2 |
| Phase 5 | 3 à 4 semaines | Phase 3 |
| Phase 6 | continu | Phase 3 et 4 |

Total indicatif : 14 à 20 semaines pour un développeur à temps plein, hors aléas de revue et de déploiement. Ce n'est pas un engagement. C'est un ordre de grandeur pour décider.

---

## 14. Ce que la roadmap refuse explicitement

- Activer le LLM en production avant la correction des montants.
- Ajouter un modèle sans liste blanche.
- Construire une mémoire sans politique de suppression.
- Promettre des prévisions.
- Donner au modèle un accès d'écriture.
- Fusionner la PR #36 sans revue.
- Déclarer une phase terminée sans preuve mesurée.

---

## 15. Recommandation

Commencer par la Phase 0 et la Phase 1. Elles ne sont pas spectaculaires, mais elles déterminent si tout le reste sera crédible.

Ensuite, activer la Phase 2 en staging, mesurer, puis construire l'Advisor 1.0. La mémoire vient après la revue de la PR #36, pas avant.

Le plan détaillé, chantier par chantier, se trouve dans `BIZSENSE_INTELLIGENCE_IMPLEMENTATION_PLAN.md`.
