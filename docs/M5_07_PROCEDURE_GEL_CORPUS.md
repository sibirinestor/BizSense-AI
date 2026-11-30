# M5-0.7 — Procédure de gel du corpus

**Date de préparation :** 30 novembre 2026  
**Version candidate :** `M5-CORPUS-2026-11-30-RC1`  
**Statut :** **NON GELÉ** — procédure préparée, validation humaine non effectuée.

## 1. État de départ

| Élément | Valeur |
|---|---|
| Corpus source | `docs/M5_04_PROTOCOLE_BENCHMARK_IA.md` |
| SHA-256 source actuelle | `391e62d41ea886553b53ba05bd2b589d9ca5e99a3d2abe11bc19113652445e62` |
| SHA-256 du dossier de validation | `57246a5557412e0b91e4bba476fe33d7efb3708b05b2f10d7467ff1553fa0f71` |
| Nombre de cas | 60 |
| Décisions humaines renseignées | 0 |
| Réserves restantes | T-046, T-049 |

Cette empreinte est une **empreinte candidate**, pas une empreinte de gel : elle change
dès qu’un cas ou une décision est modifié.

## 2. Conditions préalables

Le gel est interdit tant que :

1. une ligne du dossier porte encore `À VALIDER` ;
2. T-046 et T-049 n’ont pas de décision explicite ;
3. les huit références LLM n’ont pas été confirmées ;
4. le nom ou le rôle des validateurs et la date ne sont pas renseignés ;
5. la mention « canal optionnel » de M5-04 §2.1 et la dette de volume M5_03 §9
   n’ont pas été traitées ou formellement acceptées comme dette documentaire ;
6. le Team Lead n’a pas autorisé le gel.

## 3. Procédure

1. Remplir les 60 décisions humaines : `VALIDÉ` ou `À CORRIGER`.
2. Pour chaque `À CORRIGER`, renseigner le commentaire, le validateur et la correction
   attendue ; ne pas modifier la vérité terrain sans nouvelle validation.
3. Trancher T-046 et T-049 ; conserver l’énoncé original et la variante testable.
4. Confirmer les huit références LLM dans une section distincte.
5. Vérifier une dernière fois : 60 identifiants, 7 colonnes logiques, montants entiers
   positifs, paiements valides, effets conformes à `financial_rules`.
6. Renseigner la date de validation et les rôles des validateurs.
7. Calculer l’empreinte du corpus validé et du dossier :

```bash
sha256sum docs/M5_04_PROTOCOLE_BENCHMARK_IA.md \
          docs/M5_07_VALIDATION_HUMAINE_CORPUS.md
```

8. Recopier les deux empreintes dans le journal de gel ci-dessous.
9. Archiver une copie en lecture seule du corpus et du dossier ; ne pas réécrire
   l’archive.
10. Déclarer la version `M5-CORPUS-2026-11-30-v1.0` uniquement après les étapes 1 à 9.

## 4. Journal de gel — à compléter

| Champ | Valeur |
|---|---|
| Version gelée | À COMPLÉTER |
| Date de validation | À COMPLÉTER |
| Validateur métier (nom ou rôle) | À COMPLÉTER |
| Team Lead (nom ou rôle) | À COMPLÉTER |
| SHA-256 du corpus | À COMPLÉTER |
| SHA-256 du dossier | À COMPLÉTER |
| Réserves acceptées | À COMPLÉTER |
| Décision de gel | À COMPLÉTER |

## 5. Règle de changement

Toute modification d’un énoncé, d’un montant, d’un paiement, d’un effet ou d’une décision
après gel crée une nouvelle version candidate et une nouvelle empreinte. Aucun cas ne peut
être modifié silencieusement. Un corpus gelé ne peut pas être utilisé pour un benchmark
si une décision humaine manque encore.

## 6. Ce que le gel n’autorise pas

- Aucun appel API facturé.
- Aucun benchmark fournisseur.
- Aucune activation de modèle ou de fournisseur.
- Aucune écriture financière.
- Aucune mise en production.

Le gel porte uniquement sur la version validée du corpus.

*Aucun appel API, aucun benchmark, aucun coût, aucune validation simulée, aucun commit,* 
*push ou déploiement.*
