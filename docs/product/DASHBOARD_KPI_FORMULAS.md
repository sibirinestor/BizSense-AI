# Dashboard financier — formules KPI documentées

> Audit backend + frontend + QA réalisé avant modification (HEAD `478f677`).
> Ce document fige les définitions affichées sur l’**Aperçu** : toute divergence
> future entre l’écran et ce document est un bug, pas une interprétation.

## Sources de vérité (inchangées)

| Surface | Source |
|---|---|
| Résumé hebdomadaire | `activity_aggregator.aggregate_activity` → `WeeklySummary.activity` (backend) |
| Mois (rapports) | `build_period_report("monthly")` : split Sale-first `_revenue_split` + seaux FIN-D4 |
| Overview (jour, 7 jours, mois, custom) | `statsForRange` local sur transactions **confirmées et corrigées uniquement** (`pending`/`cancelled` exclus), bornes ISO du fuseau métier |
| Solde disponible | Σ `theoreticalBalance` des comptes financiers backend (`cash` + `mobile_money`) ; jamais de 0 inventé si aucun compte |

Le frontend applique les totaux backend hebdomadaires (`applyBackendWeeklyTotals`)
quand le résumé correspond exactement aux bornes affichées ; sinon repli local
signalé « totaux partiels » au-delà de 200 opérations chargées.

## Définitions affichées

- **Solde disponible** — stock d’argent théorique (caisse + mobile money),
  hors crédits clients non remboursés. Ni CA, ni bénéfice. Le delta de CA
  n’est jamais collé sur cette carte.
- **CA brut** — ventes confirmées (cash + mobile + crédit) avant retours,
  reversals exclus de la somme brute et comptés en retours.
- **Retours** — reversals de ventes + dépenses `retour_vente` acceptées,
  nets de leurs reversals. Comptés **une seule fois** : ils réduisent le CA
  net et sortent en trésorerie (`accepted_returns`), mais ne sont jamais
  soustraits une deuxième fois du CA.
- **CA net** — CA brut − retours. Comprend les ventes à crédit (pas encore
  encaissées) ; exclut les remboursements clients (sinon double compte).
- **Dépenses de la période** — dépenses courantes au sens backend FIN-D4
  `operating_expenses`, **même assiette en local et via le résumé
  hebdomadaire** : charges courantes hors achats de stock, paiements
  fournisseurs, frais Mobile Money reconnus, remboursements sortants,
  retours acceptés et retraits personnels. (Les frais et remboursements
  sortants restent dans les sorties de trésorerie ci-dessous.)
- **Flux net de trésorerie** — entrées (ventes encaissées cash+mobile +
  remboursements clients + apports) − sorties (dépenses + retours acceptés
  remboursés + achats de stock + paiements fournisseurs + retraits
  personnels). **Transferts internes exclus des deux côtés** (neutres).
  C’est le seul des trois concepts qui regarde la caisse.
- **Crédits clients en cours** — encours ouvert du jour (snapshot courant,
  pas de fin de période), règle backend D3/G2 consommée telle quelle.
  « En retard » = échéance strictement avant la date du commerce.
- **Ventes par moyen de paiement** — répartition des ventes **enregistrées**
  (encaissées cash/mobile + vendues à crédit), signées (reversals déduits) ;
  les parts portent sur ce total enregistré, le crédit n’étant encaissé
  qu’au remboursement. Une famille inconnue n’est imputée à aucune autre ;
  si la somme des familles ne couvre pas toutes les ventes enregistrées,
  le bloc est masqué entièrement.
- **Valeur du stock** — Σ `quantity × purchasePrice` sur les produits suivis,
  affichée **uniquement si tous les produits suivis ont prix et quantité
  connus** (sinon masquée, jamais un total partiel présenté comme total).
  Au prix d’achat courant : estimation patrimoniale, pas de l’argent disponible.
- **Taux de recouvrement** — remboursé / accordé sur les créances **échues
  au plus tard aujourd’hui** (`dueDate ≤ aujourd’hui`), affiché seulement
  pour une période courant jusqu’à aujourd’hui : les soldes de créances
  sont ceux du jour (snapshot courant), pas ceux d’une fin de période
  passée — l’afficher sur une période historique serait faux.
  Un remboursement fait entrer de l’argent sans créer de nouveau CA.

## Décisions explicites (points ambigus tranchés)

1. **Bénéfice brut estimé : non affiché sur l’Aperçu.** Le frontend ne reçoit
   pas les `cost_price_snapshot` des lignes vendues ; le backend les expose
   seulement en rapports daily/monthly (et `None` dès qu’un coût manque).
   Aucun proxy inventé (les achats de stock de la période ne sont pas un COGS).
2. **« Dépenses » legacy backend non utilisées comme KPI principal** quand les
   seaux FIN-D4 existent : `expenses_total` hebdomadaire exclut frais MoMo et
   retours acceptés ; les seaux nommés priment.
3. **Comparaisons de périodes** : même longueur, immédiatement précédente
   (semaine pleine vs semaine pleine ; mois en cours vs mois dernier ramené
   à la même durée écoulée ; 7 jours ; veille pour aujourd’hui ; même durée
   pour le custom ≤ 366 jours). Pourcentage masqué si la référence
   est ≤ 0, absente, pour la journée en cours (écart absolu seul), ou en
   données partielles (comparaison entière masquée). Les alertes de variation
   de l’assistant sont également supprimées pour la journée en cours.
4. **Graphique quotidien** : séries signées par les reversals, alignées sur
   les totaux. Les achats de stock adaptés y restent des « sorties » du jour
   (flux de caisse), distincts des « dépenses » KPI ci-dessus.
5. **Opérateurs mobile** : le backend ne connaît que `cash`/`mobile_money`.
   Flooz/T-Money/Orange Money ne s’affichent que si un compte réel les nomme
   (nom ou provider) ; sinon « Mobile Money » générique, et jamais un 0 forcé.

## Seuils de l’assistant financier

Aucune anomalie n’est émise sans écart mesuré (`src/lib/dashboard.js`) :
dépenses ≥ +25 % vs période précédente comparable, CA ≤ −25 %, part du crédit
≥ 50 % des ventes enregistrées, tout retard de crédit réel, clôture backend
non `COMPLET` ou écart non nul, données partielles (≥ 200 opérations sans
totaux backend : les alertes de variation sont alors supprimées). Chaque
recommandation est rattachée à son point d’attention et à un écran existant.
