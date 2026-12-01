# Rapport de sécurisation Git — 29 novembre 2026

## Périmètre et règles appliquées

Mission strictement non destructive sur le dépôt principal `/home/nestor/Documents/Bizsense ai`. Aucun `reset --hard`, `clean`, `checkout` destructif, `stash`, merge, cherry-pick, suppression de branche/worktree, commit, push ou déploiement n'a été exécuté. Aucune base de production, Neon ou Render n'a été contactée. Les fichiers `.env` n'ont ni été lus ni copiés.

## 1. État réel vérifié avant intervention

| Vérification | Résultat |
|---|---|
| Branche | `dev` |
| HEAD | `cbfe887486e2f4c34a8dd4978e7dc0c51ab71852` |
| `origin/dev` | `cbfe887…` — identique au HEAD local |
| Entrées locales | 172 (76 fichiers suivis modifiés, 0 indexé, 96 non suivis) |
| `git diff --check` | exit 0 |
| Worktrees enregistrés | 14 (dont 7 prunables sous `/tmp`) |
| Bundles/snapshots antérieurs | Non considérés comme suffisants : tout a été recapturé |

L'état correspond exactement à celui décrit dans l'audit du 29 novembre 2026.

## 2. Snapshot de sauvegarde créé

Emplacement racine : **`/tmp/opencode/securisation-git-2026-11-29/`**

| Chemin | Contenu | Vérification |
|---|---|---|
| `etat/status-principal.txt` | Statut complet du dépôt principal (172 entrées) | 172 lignes |
| `etat/status-court.txt`, `etat/head.txt`, `etat/origin-dev.txt` | Contexte Git et HEAD | cohérents |
| `etat/branches.txt`, `etat/branches-distantes.txt`, `etat/refs.txt` | Toutes les branches locales/distantes et références | 9 fichiers d'état |
| `etat/commits.txt` | Historique complet (`%H\|%P\|%ad\|%an\|%s`) | généré |
| `etat/worktrees/*.status.txt`, `*.head.txt` | État et HEAD des 7 worktrees existants | 172 / 0 / 4 / 1 / 1 / 1 / 1 entrées |
| `patches/tracked-modifies.patch` | Diff complet HEAD → arbre de travail | 6 610 lignes ; `git apply --check` = 0 sur un HEAD propre |
| `patches/stages.patch` | Diff indexé | 0 ligne (aucun fichier indexé) |
| `patches/worktrees/*.patch` | Diffs non commités de chaque worktree | dont 3 fichiers du lot B3 |
| `untracked/liste.txt`, `untracked/fichiers-non-suivis.tar.gz` | 96 fichiers non suivis | 96 entrées dans l'archive ; 4 274 167 octets |
| `untracked/worktrees/*.tar.gz` | Fichiers non suivis des worktrees | rapports LOT21, LOT2, `node_modules` |
| `snapshot/arbre-travail.tar.gz` | Copie intégrale de l'arbre de travail | 4 473 entrées ; 28 630 604 octets |
| `bundle/bizsense-toutes-refs.bundle` | Bundle Git `--all` | **7 050 323 octets**, 38 refs, HEAD présent |
| `hashes/SHA256SUMS` | Empreintes de 49 artefacts | généré |

## 3. Vérifications réellement effectuées

- `git bundle verify` : **« Le colis enregistre l'historique complet »**, hash SHA-1.
- `git bundle list-heads` : 38 références, dont `cbfe887…` (3 refs pointent dessus : `dev`, `origin/dev`, `HEAD` du worktree principal).
- `tar -tzf` : 96 fichiers non suivis et 4 473 fichiers dans le snapshot complet.
- Recherche de `.env` dans les deux archives : **0 occurrence**.
- `git apply --check` du patch suivi dans un worktree neuf au HEAD `cbfe887` : **exit 0**. Le patch est donc applicable sans conflit.

## 4. Travail parallèle détecté pendant la mission

Le dépôt principal a continué d'évoluer pendant l'audit : 172 entrées au début, 176 puis **178** à la fin. Un agent parallèle a ajouté les fichiers suivants, **sans les modifier ni les supprimer** :

- `backend/alembic/versions/0026_suppliers_stock.py` (révision au-dessus de `0025_admin_mfa`) ;
- `backend/app/models/stock.py`, `backend/app/models/suppliers.py`, `backend/app/schemas/stock.py`, `backend/app/schemas/suppliers.py` ;
- modification de `backend/app/models/catalog.py`.

Un snapshot final figé a été créé pour couvrir ces ajouts :

| Chemin | Contenu |
|---|---|
| `etat/status-principal-final.txt` | 178 entrées (77 suivies modifiées, 101 non suivies) |
| `patches/tracked-modifies-final.patch` | 6 646 lignes |
| `snapshot/arbre-travail-final.tar.gz` | 28 636 019 octets, 0 fichier `.env` |
| `hashes/SHA256SUMS-final` | Empreintes du snapshot final |
| `incremental/2026-11-29/` | Copies isolées des fichiers apparus en cours de mission |
| `hashes/SHA256SUMS-incremental` | Empreintes de ces copies |

Juste après ce snapshot final, un fichier supplémentaire de l'agent parallèle est apparu : `backend/app/services/supplier_service.py`. Il a été copié dans `incremental/2026-11-29/` et les empreintes `SHA256SUMS-incremental` ont été régénérées (7 fichiers). Les trois rapports de cette mission sont également sauvegardés dans `docs-rapports/` avec `hashes/SHA256SUMS-rapports`. Le dernier relevé du dépôt principal compte ainsi **182 entrées** (77 suivies modifiées, 105 non suivies), dont ces trois rapports livrés. Cette valeur est ponctuelle : le dépôt continue d'évoluer en parallèle.

Le HEAD et les références n'ont pas changé : le bundle reste valable pour l'historique ; les fichiers de travail supplémentaires sont couverts par le snapshot final et les incréments.

## 5. Risques et éléments non vérifiés

- **Volatilité de `/tmp`** : les sauvegardes doivent être copiées vers un stockage durable dès que l'utilisateur le décidera ; aucun déplacement n'a été fait ici.
- **Cible mouvante** : un agent parallèle travaille encore dans `dev`. Le snapshot final est un état à un instant T, pas une garantie d'immobilité.
- Le bundle couvre les **références et commits**, pas les fichiers non commités : ceux-ci sont couverts par les patches et archives, donc **les deux jeux sont nécessaires**.
- Le contenu des fichiers `.env` n'a volontairement pas été vérifié ; seules leur existence et leur absence des archives ont été contrôlées.
- Aucune vérification réseau, distante ou de production n'a été effectuée.
- L'intention et le périmètre final du travail parallèle sur les fournisseurs/stocks n'ont pas été audités ici (ils relèvent d'une décision séparée).

## Conclusion

Le travail existant est intégralement sauvegardé à deux instants (initial et final), les références et l'historique sont dans un bundle vérifié, et toutes les modifications des agents parallèles ont été préservées. Aucune opération destructive ni aucun commit n'a été réalisé.
