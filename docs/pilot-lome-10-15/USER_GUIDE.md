# Guide commerçant — BizSense AI

## 1. Le principe essentiel

**Rien n'est enregistré tant que tu n'as pas confirmé.** BizSense prépare un aperçu ; tu vérifies type, montant, moyen de paiement, date, client ou fournisseur, catégorie et opérations multiples. Un « merci » n'est pas une confirmation. Un chiffre inventé n'est pas acceptable : si une information manque, BizSense te pose une question.

Montants en FCFA, positifs et exacts. Tu peux écrire `25 000`, `30 mille`, `trente mille`, `1,5 million`, `2,5k`, `quinze mille`, `1 250 000`. Pour une correction, donne le montant exact. Si tu hésites entre `5 000` et `6 000`, dis-le au lieu d'un chiffre incertain.

## 2. Enregistrer une vente

Exemples :

- `J'ai vendu 25 000 en cash`
- `Vente de 15 000 par mobile money`
- `J'ai vendu 4 sacs de riz à 5 000 chacun cash`
- `Vente de 3 cartons à 12 000 chacun cash`
- `J'ai vendu trente mille cash`

Si BizSense demande *cash ou mobile money*, réponds `cash` / `espèces` ou `momo` / `mobile money`. Si la vente est réellement à crédit, précise `à crédit`, le client, et les remboursements séparément. Ne dis pas « payé » si l'argent n'a pas été reçu.

## 3. Vente à crédit et remboursement

- `J'ai vendu 10 000 à crédit à Koffi`
- `Koffi me doit 7 500`
- `Koffi m'a remboursé 5 000 en cash`
- `Koffi m'a remis 5 000 cash sur sa dette`
- `Remboursement de Ama 3 000 cash`

Une vente à crédit augmente les ventes et les créances ; elle n'augmente pas la caisse. Un remboursement reçu réduit le reste dû et augmente la caisse selon le moyen indiqué. Ne renseigne un nom client que si nécessaire ; ne donne pas ses numéros, courriels ou données personnelles inutiles.

## 4. Dépenses et achats

- `J'ai payé 2 000 de transport en cash`
- `Dépense loyer 15 000 cash`
- `J'ai payé l'électricité 7 000 cash`
- `J'ai payé le salaire 20 000 cash`
- `J'ai payé la facture d'eau 3 500 cash`
- `Frais mobile money 500 cash`

Précise le moyen `cash` ou `momo`. La catégorie aide l'analyse mais une catégorie manquante ne justifie pas un chiffre inventé. Un paiement fournisseur n'est pas automatiquement une dépense encore payée ; suis le type proposé. Un achat de stock n'est pas perdu : il est une sortie de trésorerie pour un actif, sauf si ton commerce l'enregistre simplement en dépense.

## 5. Plusieurs opérations dans un message

Sépare par `;`, `puis`, `ensuite`, `et`, ou un retour à la ligne. Indique le type et le paiement pour chaque opération.

Exemple :

`Hier j'ai vendu 30 mille cash, payé 2 mille de transport cash et Koffi m'a remis 5 mille cash sur sa dette.`

Une date en tête s'applique aux opérations sans date propre. Une date propre à une opération reste prioritaire. Une précision `payé 40 000 en cash` complète l'opération, elle ne crée pas une deuxième dépense. Un total `et le tout me fait X`, une somme ambiguë ou plusieurs montants dans une même opération peut nécessiter clarification.

Vérifie chaque ligne : opération 1, 2, 3… ; montants ; date ; catégorie ; moyen ; client. Une correction `opération 2 montant 5000` ne modifie pas l'opération 1.

## 6. Répondre à un aperçu

- `1`, `oui`, `ok`, `confirmer` : enregistrer
- `2`, `modifier`, `modifie` : corriger
- `3`, `annuler`, `non` : annuler l'aperçu
- `montant 3000`
- `catégorie transport`
- `type dépense`
- `moyen cash` ou `moyen momo`
- `client Koffi`
- `opération 2 montant 5000`
- `opération 2 catégorie stock`
- `montant 15 000 et catégorie électricité`
- `En fait, c'était 40 000 cash`
- `Pas 25 000 mais 30 000`
- `Je voulais dire vingt mille`

Un aperçu non confirmé expire ; renvoie l'opération si nécessaire. Une correction ne crée pas une écriture avant confirmation. Une réponse `1` à un message déjà traité ne crée pas une deuxième écriture ; en cas de doute, vérifie l'historique.

## 7. Corriger une opération déjà confirmée

Une correction après confirmation ne réécrit pas silencieusement l'historique. Pour annuler une opération supportée, demande `annuler la dernière opération`, fournis le motif, vérifie et suis la confirmation. BizSense utilise une écriture inverse (*reversal*) pour inverser les effets ; l'opération d'origine reste historisée. Toutes les opérations ne sont pas annulables isolément ; utilise le flux de vente, remboursement, clôture ou support indiqué. Une correction de montant d'une écriture déjà confirmée n'est pas un simple `montant 3000` sur une nouvelle opération.

Si tu veux remplacer une valeur, vérifie l'opération originale + l'inverse + la nouvelle opération et évite une double correction. Demande au support si tu ne sais pas.

## 8. Consultations et diagnostics

Questions utiles :

- `Combien ai-je vendu cette semaine ?`
- `Et la semaine dernière ?`
- `Quelles sont mes principales dépenses ?`
- `Où part mon argent ?`
- `Quels sont mes produits les plus vendus ?`
- `Quelles créances sont en retard ?`
- `Quels clients me doivent ?`
- `Quel est mon solde ?`
- `Quelles sont mes données manquantes ?`

Diagnostics :

- `Pourquoi ma caisse baisse cette semaine ?`
- `Pourquoi mon argent manque ?`
- `Explique-moi cet écart de caisse`
- `Pourquoi mes dépenses augmentent ?`
- `Quelles créances sont en retard ?`
- `Mes créances augmentent, pourquoi ?`
- `Pourquoi mes ventes baissent ?`
- `Est-ce que mes données sont fiables ?`

Lis les sections **Période, Observation, Preuves, Causes possibles (à vérifier), Confiance, Limites, Action recommandée**. Un chiffre affiché doit provenir d'opérations confirmées ou d'un calcul backend ; une cause reste une hypothèse tant qu'elle n'est pas vérifiée. Une donnée manquante n'est pas remplacée par zéro, une estimation ou un montant inventé.

## 9. Proactivité

Si activée, tu peux recevoir alertes stock, créances, baisse/progression ventes, dépenses inhabituelles, produit le plus vendu, écart caisse, données manquantes, bilan jour et bilan semaine. Elles ne sont pas des écritures et n'impliquent pas une action sans ta confirmation. Certains produits peuvent être listés comme *fait*, *estimation* ou *hypothèse*.

- Activer : `Rappels → Activer les rappels`, ou commande de consentement disponible ; **non activé par défaut**.
- Désactiver : `Rappels → Désactiver les rappels`.
- État : `Rappels → État de mes rappels`.
- Consulter : bilan du jour, bilan de la semaine, créances en retard, stock.

## 10. Voix

Si activée, tu peux dicter une opération ou une question. La voix emprunte le même pipeline que le texte ; elle ne contourne pas la confirmation. Vérifie la transcription, les montants, noms et dates avant `1`. Prononce clairement ; si un nombre est mal transcrit, corrige en texte. Une dictée négative, ambiguë ou incomplète n'est pas transformée en opération positive sans clarification. Un tour vocal ne peut pas être rejoué en risquant une double écriture ; en cas d'erreur réseau, vérifie l'historique et contacte le support avant renvoyer, avec une **nouvelle clé** si la procédure l'exige.

## 11. Si un chiffre semble faux

1. N'envoyez pas `1` tant que l'aperçu n'est pas vérifié.
2. Répondez `2`, corrigez ou `3`, annulez l'aperçu.
3. Pour une écriture confirmée, relevez le carnet, les paiements, dates, montants, opération 1/2, reversal et paiements liés.
4. Comparez une période bornée et vérifiez les données manquantes ; ne « corrigez » pas la base à la main.
5. Contactez le support **sans** mot de passe, token, numéro de pièce d'identité, données bancaires ni données client inutiles. Bloquez l'écriture et conservez la source.
6. Si une anomalie financière critique ou une fuite inter-commerce est suspectée, déclenchez le critère d'arrêt pilote.

## 12. Commandes à retenir

`menu`, `bilan du jour`, `bilan de la semaine`, `combien ai-je vendu`, `mes dépenses`, `mes créances`, `mon stock`, `rappels`, `voix`, `annuler`, `modifier`, `confirmer`. Consulter les commandes affichées dans l'application reste prioritaire.
