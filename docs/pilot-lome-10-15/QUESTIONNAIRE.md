# Questionnaire pilote

Réponses associées au **code anonymisé** P01…P15. Ne pas renseigner nom, téléphone, courriel, adresse, pièce d'identité, données bancaires, secrets, montants privés ni contenu client non nécessaire. Le commerçant reste libre de refuser toute question. Une réponse vide = inconnu, pas zéro.

## 1. Profil non identifiant

1. Code commerce : `P__`
2. Commune / ville : Lomé — quartier *facultatif et non publié* : ____
3. Type de commerce : ____
4. Opérations/jour en période active : ☐ <3 ☐ 3-10 ☐ 11-30 ☐ 31-50 ☐ >50
5. Canal testé : ☐ web ☐ WhatsApp ☐ voix ☐ plusieurs
6. Carnet/outil de comparaison : ☐ papier ☐ tableur ☐ autre système ☐ aucun
7. Habitudes de montants : `mille`, `million`, `k`, chiffres séparés, montants écrits, dictée vocale : ____
8. Cas disponibles : vente espèces, mobile money, crédit, remboursement, dépense, stock, fournisseur, transfert, multi-op, correction : ____
9. Contraintes d'accessibilité ou langue : ____ *(ne pas renseigner donnée médicale)*

## 2. Avant onboarding

1. Qu'attendez-vous de BizSense AI ?
2. Quelle erreur vous ferait perdre confiance immédiatement ?
3. Quelles opérations ne doivent jamais être enregistrées sans votre validation ? *(réponse attendue : toutes)*
4. Quelles données préférez-vous ne pas communiquer ?
5. Quelle source reste votre référence comptable ?
6. Quels vocabulaires de montants ou d'opérations utilisez-vous dans le commerce ?
7. Quel est votre plus grand problème de suivi quotidien ?
8. Quelle décision vous prendrez-vous si le diagnostic contient une cause « possible » ?

## 3. Après session J1

Échelle : 1 = très difficile, 5 = très facile. **NR** = non testé.

- [ ] Comprendre la règle « rien sans confirmation »
- [ ] Enregistrer une vente espèces / mobile money
- [ ] Enregistrer une dépense
- [ ] Lire les montants et FCFA
- [ ] Répondre `1`, `2`, `3`, `montant…`, `catégorie…`, `moyen…`
- [ ] Corriger une opération en attente
- [ ] Enregistrer une vente à crédit et un remboursement
- [ ] Enregistrer un message multi-opérations
- [ ] Consulter ventes / dépenses / créances / trésorerie
- [ ] Lire un diagnostic et distinguer faits vs hypothèses
- [ ] Annuler un test sans effet financier inattendu

1. Facilité de démarrage : 1 / 2 / 3 / 4 / 5 / NR
2. Clarté des écrans et réponses : 1 / 2 / 3 / 4 / 5 / NR
3. Vitesse perçue : ☐ plus rapide ☐ pareil ☐ plus lent ☐ NR
4. Premier blocage rencontré : ____
5. Une phrase que BizSense n'a pas comprise : ____ *(anonymiser tout nom/montant personnel ; exemples synthétiques préférés)*
6. Une formulation de montant non comprise : ____
7. Ce qu'il faudrait changer en premier : ____
8. Est-ce qu'une donnée manquante a été clairement signalée ? ☐ oui ☐ non ☐ NR
9. Est-ce qu'un chiffre semble inventé, erroné ou attribué à la mauvaise opération ? **Critère d'arrêt** : ☐ non ☐ suspicion ☐ confirmé ; détail non chiffré : ____

## 4. Revue J7

### Exactitude sur échantillon vérifié contre carnet

Préciser pour chaque métrique `numérateur / dénominateur` ; ne pas déclarer un pourcentage sans dénominateur. Données synthétiques exclues des résultats pilote réels. Ne pas mettre de montants privés dans le formulaire versionné.

1. **Montants exacts** : ___ / ___ ; erreurs : type d'erreur, pas montant privé : ____
2. **Type opération** : ___ / ___
3. **Moyen paiement** : ___ / ___
4. **Date** : ___ / ___
5. **Client / fournisseur / catégorie** : ___ / ___
6. **Multi-opérations** : ___ messages complets / ___ ; opérations manquantes/dupliquées : ____
7. **Corrections** : ___ corrections réussies / ___ ; correction sans effet : ____
8. **Données manquantes** : ___ détections correctes / ___ ; silence incorrect : ____
9. **Données incohérentes** : ___ détections correctes / ___
10. **Faux positifs** : ___ / ___ ; cas : ____
11. **Doublons** : ___ doublons / ___ opérations confirmées
12. **Écritures non confirmées** : ___ *(cible 0)*
13. **Fuite inter-commerce** : ___ *(cible 0)*
14. **Montants erronés confirmés** : ___ *(tout cas exige arrêt + investigation)*
15. **Réconciliation journée témoin** : carnet ___ vs BizSense ___ *(résultat sans valeurs privées :* ____* )*
16. **Corrections post-confirmation** : ___ ; historique + reversal correct : ☐ oui ☐ non ☐ NR

### Consultations / diagnostic

Pour chaque question testée, indiquer `id` non sensible, type, kind diagnostic, période, chiffre vérifié, cause vérifiée, confiance perçue, action. Ne pas recopier un montant privé dans le dépôt.

1. Quels chiffres sont justes ? Quels chiffres sont faux ? Type d'erreur : ____
2. Les causes possibles sont-elles présentées comme des hypothèses ? ☐ oui ☐ non
3. Les limites et données manquantes sont-elles visibles ? ☐ oui ☐ non
4. La confiance annoncée correspond-elle à la qualité des données ? 1-5 / NR
5. Les diagnostics sont-ils **traçables** : période + preuves + source + limites + action ? **cible 100 %** ; ___ / ___
6. BizSense invente-t-il un chiffre, une cause ou une prévision ? *(critère d'arrêt si chiffre financier inventé)* : ____

### Utilisation

1. Fréquence d'usage / jour : ____
2. Quelles fonctions sont utilisées réellement ? ____
3. Quelles fonctions sont ignorées et pourquoi ? ____
4. Temps gagné perçu : ____ ; temps perdu par vérification/correction : ____
5. Retraits, corrections, annulations : ____
6. Questions hors périmètre / réponses peu claires : ____ *(anonymiser)*
7. Confiance de mettre le commerce en usage réel : 1-5 / NR
8. Confiance de donner un accès vocal/proactif : 1-5 / NR

## 5. Revue J14 / J28

1. **Satisfaction** : 1-5 / NR ; verbatim *sans donnée personnelle* : ____
2. **Intention de continuer** : ☐ oui ☐ non ☐ après corrections ; conditions : ____
3. **Disponibilité à payer** : *facultative, aucune offre/service lancé* : ☐ non ☐ oui à proposer séparément ; ne pas fixer prix ici
4. **Usage autonome** : % sessions sans aide : ___ / ___
5. **Usage réel vs premier test** : ____
6. **Erreurs restantes** : sévérité critique / majeure / mineure + type, pas donnée privée
7. **Anomalies financières** : écart carnet, doublon, montant faux, perte, correction incorrecte, créance fausse, stock faux : ____
8. **Fuite données / accès inter-commerce** : ____ *(arrêt)*
9. **Coûts IA mesurés** : montant facturé ___ ; devise ___ ; période ___ ; coût par commerce ___ ; coût par opération ___ ; features ___ ; données source `ai_usage_records` ; si prix absents, répondre `non mesuré`, pas zéro
10. **Budgets** : plafond mensuel ___ ; budget consommé ___ ; budget bloqué ___ ; feature la plus coûteuse ___ ; si non configuré, `non disponible`
11. **Voix** : taux transcription correcte ___ / ___ ; montants vocaux ___ / ___ ; corrections vocales ___ / ___ ; temps parlé ___ ; frustration : ____
12. **Proactivité** : messages reçus ___ ; utiles ___ ; inutiles ___ ; fausses alertes ___ ; actions proposées puis confirmées ___ ; désactivations ___
13. **Sauvegarde** : restauration pilote testée ☐ oui ☐ non ; période/RPO/RTO réels ou `non mesuré` ; incident : ____
14. **Support** : tickets ___ ; résolus ___ ; temps résolution ___ ; incidents critiques ___ ; satisfaction support 1-5 / NR
15. **Migration / comparaison** : opérations réconciliées ___ / ___ ; écarts non résolus ___ ; D1/D4/D5 ouverts ____
16. **Décision** : ☐ poursuivre sans changement ☐ poursuivre après correctifs listés ☐ pause ☐ arrêt. Correctifs bloquants : ____

## 6. Questions ouvertes

1. Qu'avez-vous appris sur les besoins du commerçant qui n'était pas écrit ?
2. Quelles conventions restent à arbitrer (D1/D4/D5 ou autres), sans qu'on les invente ?
3. Quelles données manquantes empêchent un diagnostic fiable ?
4. Quelles opérations réelles n'ont pas été couvertes ?
5. Quels incidents, risques, limites et correctifs avant élargissement ?
6. Recommandations pour les commerces voisins, sans identifier les participants ?
