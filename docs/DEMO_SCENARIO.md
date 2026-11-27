# Scénario de démonstration — Boutique Démo Lomé

Objectif : montrer, en 8 minutes, un commerce complet dont **tous les chiffres sont
calculés par le moteur financier** du backend — pas par une maquette.

Aucune donnée personnelle réelle n'est utilisée. Le compte existe uniquement dans la base
de démonstration.

## 1. Préparer la base de démonstration

```bash
cd backend
export DATABASE_URL="postgresql+psycopg://user:pass@host:5432/bizsense_demo"
alembic upgrade head
python scripts/seed_demo_business.py --reset
```

Le script passe par les services métier réels (`create_manual_transaction`,
`create_sale` + `confirm_sale`, `repay_receivable`) : idempotence, audit et soldes
sont ceux de l'application. Il refuse `--reset` en production.

Compte créé :

| Champ | Valeur |
| --- | --- |
| E-mail | `demo@bizsense.example` |
| Mot de passe | `DemoBizSense2026!` |
| Téléphone | `+22890000001` |
| Commerce | Boutique Démo Lomé (Lomé, commerce) |

## 2. Scénario joué par le script

| Étape | Opération | Montant | Effet |
| --- | --- | --- | --- |
| 1 | Apport initial en caisse (hors CA) | 50 000 | Trésorerie d'ouverture, **pas** un revenu |
| 2 | Vente comptant (épicerie) | 15 000 | Trésorerie +15 000, CA +15 000 |
| 3 | Dépense (transport) | 3 000 | Trésorerie −3 000, charges +3 000 |
| 4 | Vente à crédit (sac de riz) | 5 000 | Créance +5 000, **aucune** encaisse |
| 5 | Remboursement partiel | 2 000 | Trésorerie +2 000, créance 3 000 |
| 6 | Retrait personnel | 10 000 | Trésorerie −10 000, **pas** une charge |

## 3. Résultats à annoncer (vérifiés par le script)

```text
Trésorerie caisse ........ 54 000 FCFA
Chiffre d'affaires ....... 20 000 FCFA  (15 000 comptant + 5 000 à crédit)
Encaissé sur ventes ...... 15 000 FCFA
Charges ..................  3 000 FCFA
Créances restantes .......  3 000 FCFA
Bénéfice net ............. non calculé (achats/stock/charges incomplets)
```

Le script échoue si l'un de ces montants diverge : la démonstration ne peut pas
afficher un chiffre faux.

## 4. Déroulé de la démonstration

1. **Connexion** : onglet *Téléphone*, saisir `+22890000001`, demander le code.
   - En local (`PHONE_VERIFICATION_EXPOSE_CODE=true`, `WHATSAPP_PROVIDER=simulated`), le
     code est renvoyé dans la réponse : aucun message réel n'est nécessaire.
   - Sinon, le code arrive sur le WhatsApp du numéro de démonstration.
2. **Vue d'ensemble** : trésorerie, ventes de la semaine, alerte créances.
3. **Transactions** : montrer la vente 15 000, la dépense 3 000, le retrait 10 000
   (marqué « hors charges »).
4. **Crédits** : la créance de 5 000, le remboursement de 2 000, le reste dû 3 000.
5. **Rapprochement** : déclarer 54 000 en caisse → aucun écart.
6. **Rapports** : CA ≠ trésorerie ≠ bénéfice ; bénéfice net explicitement non calculé.
7. **WhatsApp** (facultatif, mode simulé) : envoyer « j'ai vendu 15 000 » → aperçu,
   puis « 1 » pour confirmer. Montrer qu'aucune écriture n'a lieu avant confirmation.
8. **Assistant** : poser une question sur la semaine ; l'IA ne doit produire aucun
   montant absent des données.

## 5. Mode aperçu sans compte

Le bouton « Découvrir l'aperçu sans compte » ouvre le mode démonstration du frontend
(`src/data/demo.js`, Boutique Ama). Il ne touche jamais la base et reste isolé du mode
réel. Utile pour une démonstration purement visuelle, sans backend.

## 6. Remise à zéro

```bash
python scripts/seed_demo_business.py --reset   # repart de zéro
```

Ou supprimer la base de démonstration et la recréer. Ne jamais pointer ce script vers la
base d'un commerçant réel.
