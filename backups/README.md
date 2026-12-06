# Sauvegardes BizSense

Ce dossier est **ignoré par Git** pour ses données et clés d'accès R2 ; seul le
script `backup_prod.sh` est versionné (pour les tests CI), jamais les données,
configurations ni archives. La phrase de passe de chiffrement est stockée **hors de ce
dossier**, dans `$HOME/.config/bizsense/` par défaut.

## Ce qui tourne

`backup_prod.sh`, lancé par cron chaque jour à **03:17** :

1. `pg_dump` de la base de production (format custom, compressé) ;
2. contrôles : taille minimale et nombre d'objets listés par `pg_restore` ;
3. chiffrement AES-256 (gpg), puis déchiffrement de contrôle et `pg_restore --list`
   pour vérifier que l'archive est réellement restaurable ;
4. publication du `.gpg` et de son empreinte, sans jamais publier le dump clair ;
5. purge locale et distante au-delà de `KEEP_DAYS` (30 par défaut).

Le dump en clair reste dans un répertoire temporaire privé (`mktemp`, mode 700)
crée par le script, et est supprimé par le `trap` même en cas d'échec.

Journal : `logs/backup.log`. Erreurs inattendues de cron : `logs/cron.log`.

## Quarantaine du dump clair historique

Le dump `bizsense-prod-20261128T032433Z.dump` a été déplacé dans
`quarantine/` (dossier 700, fichier 600), **sans être supprimé**. Il ne doit plus
être utilisé : l'archive `.gpg` correspondante reste la référence. Sa suppression
définitive exige une autorisation explicite et une restauration chiffrée
vérifiée.

## Fichiers de configuration (chmod 600, jamais versionnés)

| Fichier | Contenu |
|---|---|
| `.prod.env` | `DATABASE_URL` de la production (sans schéma `+psycopg`) |
| `.r2.env` | `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` |
| `$HOME/.config/bizsense/backup-passphrase` | phrase de passe gpg, **hors du dossier des archives** (surchargeable via `BACKUP_PASSPHRASE_FILE`) |

Le script refuse une phrase de passe située dans le dossier `backups/` : un vol
du répertoire ne doit jamais livrer la clé. Après la migration, l'ancien fichier
`backups/.backup-passphrase` a été déplacé vers l'emplacement ci-dessus ; ne le
recréez pas ici.

Si le mot de passe de la base est renouvelé sur Render, mettre à jour `.prod.env`.

## Restaurer

```bash
# 1. récupérer la dernière archive
backups/.tools-venv/bin/python backups/upload_r2.py --list
backups/.tools-venv/bin/python - <<'PY'
import sys; sys.path.insert(0, "backups")
import os, upload_r2 as u
u.client().download_file(os.environ["R2_BUCKET"], "bizsense/<fichier>.dump.gpg", "/tmp/restore.gpg")
PY

# 2. vérifier l'empreinte de l'archive chiffrée, puis la déchiffrer
gpg -d --batch --passphrase-file "$HOME/.config/bizsense/backup-passphrase" /tmp/restore.gpg > /tmp/restore.dump
sha256sum /tmp/restore.gpg   # comparer avec le contenu du .dump.gpg.sha256 correspondant

# 3. générer le SQL sans propriétaires/privilèges puis retirer l'incompatibilité PG17+ connue
pg_restore --no-owner --no-privileges --file=/tmp/restore.sql /tmp/restore.dump
grep -v '^SET transaction_timeout = 0;$' /tmp/restore.sql > /tmp/restore.pg16.sql
diff -u /tmp/restore.sql /tmp/restore.pg16.sql || true   # attendu : seule cette ligne retirée

# 4. restaurer dans une base cible vide/ jetable confirmée (ÉCRITURE — autorisation explicite)
psql "$TARGET_DATABASE_URL" -v ON_ERROR_STOP=1 --single-transaction -f /tmp/restore.pg16.sql
```

Attention : les dumps produits par PostgreSQL 17+ contiennent
`SET transaction_timeout = 0;`, que PostgreSQL 16 refuse. La méthode vérifiée
pour BizSense est `pg_restore --no-owner --no-privileges` vers un fichier SQL,
puis suppression **exacte** de cette seule ligne (contrôlée par `diff`) avant
`psql`. Ne pas restaurer directement vers PG16 avec `pg_restore -d` tant que
cette instruction est présente. Le dump source n'est jamais modifié.

## Commandes utiles

```bash
backups/.tools-venv/bin/python backups/upload_r2.py --list          # objets sur R2
backups/.tools-venv/bin/python backups/upload_r2.py --prune-days 30 # purge manuelle
KEEP_DAYS=60 backups/backup_prod.sh                                 # sauvegarde ponctuelle
crontab -l                                                          # voir la planification
crontab -r                                                          # tout désactiver
```
