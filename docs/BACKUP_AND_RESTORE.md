# Sauvegarde et restauration

> **Statut : outillage fourni et testé sur PostgreSQL 16.**
>
> - `backend/scripts/backup_database.py` produit un dump `custom` + empreinte SHA-256.
> - `backend/scripts/verify_backup.py` restaure dans une base isolée et compare
>   ligne à ligne le contenu des 24 tables (test réalisé : 24/24 identiques).
> - `.github/workflows/backup.yml` planifie une sauvegarde quotidienne gratuite
>   (artefact GitHub, rétention 30 jours) **si** le secret `DATABASE_URL` est configuré.
>
> **Ce qui reste à faire pour un pilote réel** : choisir une destination chiffrée hors
> GitHub/Render, activer la surveillance « sauvegarde absente » et rejouer la
> restauration sur la base réellement utilisée. Tant que ce n'est pas fait, la
> sauvegarde existe techniquement mais n'a pas de garantie de conservation.

## Vérification en une commande

```bash
cd backend
export DATABASE_URL="postgresql+psycopg://user:pass@host:5432/bizsense"

# 1. Dump horodaté + empreinte
python scripts/backup_database.py --output-dir ./backups --keep 14

# 2. Base jetable vide (jamais la production)
createdb -h 127.0.0.1 -U postgres bizsense_restore

# 3. Restauration + comparaison d'intégrité
python scripts/verify_backup.py \
  --dump "$(ls -t backups/*.dump | head -1)" \
  --source-url "$DATABASE_URL" \
  --target-url "postgresql+psycopg://postgres@127.0.0.1:5432/bizsense_restore"
```

Sortie attendue : `"status": "ok"` et `"tables_compared": 24`. Toute divergence renvoie
un code de sortie non nul et la liste des tables concernées.

### Automatisation gratuite (0 FCFA)

Le workflow `.github/workflows/backup.yml` tourne chaque nuit à 03:00 UTC et publie
l'artefact `bizsense-backup-<run_id>` (30 jours). Mise en place :

1. Dépôt GitHub → *Settings → Secrets and variables → Actions*.
2. Ajouter `DATABASE_URL` (URL PostgreSQL **externe** fournie par l'hébergeur).
3. Onglet *Actions* → « Sauvegarde base de données » → *Run workflow* pour un premier essai.
4. Télécharger l'artefact, puis rejouer `verify_backup.py` en local chaque mois.

Limites à connaître : un artefact GitHub n'est pas un archivage (expiration à 30 jours,
disponibilité liée au compte GitHub), et les minutes Actions gratuites sont plafonnées.

## Ce qu'il faut sauvegarder

| Élément | Pourquoi | Comment |
| --- | --- | --- |
| Base PostgreSQL | Toutes les opérations, ventes, créances, clôtures, comptes | `pg_dump` (voir ci-dessous) |
| Rôles et droits PostgreSQL | Sans eux, une restauration échoue ou perd les droits | `pg_dumpall --globals-only` |
| Variables d'environnement et secrets | `AUTH_SECRET_KEY` perdu = toutes les sessions invalidées ; secrets Meta/SMTP/IA à récupérer | Coffre-fort de secrets de l'hébergeur, export chiffré hors ligne |
| Code applicatif | Reconstruction | Dépôt Git + image Docker étiquetée par commit |
| Frontend statique | Reconstruction | `npm ci && VITE_API_URL=... npm run build` |
| Modèles WhatsApp approuvés | Recréation lente côté Meta | Capture d'écran / documentation interne |

Aucune donnée métier n'est stockée ailleurs que dans PostgreSQL : les médias WhatsApp
transités ne sont pas conservés par le backend.

## Sauvegarde

### Format personnalisé (recommandé)

```bash
export PGHOST=127.0.0.1 PGPORT=5432 PGUSER=bizsense PGDATABASE=bizsense
export PGPASSWORD="$(cat /run/secrets/pg_password)"   # jamais en clair dans un script versionné

pg_dump --format=custom --no-owner --no-privileges \
        --file="/var/backups/bizsense-$(date -u +%Y%m%dT%H%M%SZ).dump"
```

`--format=custom` permet la restauration sélective, la compression et `pg_restore -l`.
Utilisez un client `pg_dump` de **même version majeure** que le serveur (16).

### Rôles globaux

```bash
pg_dumpall --globals-only --no-role-passwords --file=/var/backups/bizsense-globals.sql
```

Les mots de passe ne sont pas exportés : conservez-les dans le coffre-fort de secrets.

### Texte brut (dépannage uniquement)

```bash
pg_dump --format=plain --no-owner | gzip > /var/backups/bizsense.sql.gz
```

Restaurable avec `psql`, mais plus lent et sans restauration partielle.

### Chiffrement et sortie du serveur

Une sauvegarde laissée sur le serveur applicatif ne protège pas d'une perte de machine, et
une sauvegarde non chiffrée expose toutes les données des commerçants.

```bash
age -r "age1exemplefictif..." -o /var/backups/bizsense.dump.age /var/backups/bizsense.dump
aws s3 cp /var/backups/bizsense.dump.age s3://exemple-bizsense-backups/ --sse AES256
```

Alternative sans dépendance supplémentaire : `gpg --encrypt --recipient ops@example.com`.
La clé privée de déchiffrement doit être conservée **hors** du serveur (coffre hors ligne,
autre compte cloud), sinon le chiffrement ne protège de rien.

### Automatisation

Planifiez la sauvegarde avec `cron`, un timer systemd ou le mécanisme de l'hébergeur :

```cron
# Tous les jours à 01:15 UTC
15 1 * * * /usr/local/bin/bizsense-backup.sh >> /var/log/bizsense-backup.log 2>&1
```

Le script doit : échouer bruyamment (code de sortie non nul), vérifier la taille minimale
du fichier, chiffrer, téléverser, puis supprimer la copie locale non chiffrée. Surveillez
l'absence de sauvegarde récente : une tâche qui échoue silencieusement est pire que pas de
tâche.

### Politique de rétention

| Type | Fréquence | Conservation |
| --- | --- | --- |
| Quotidienne | 1/jour | 14 jours |
| Hebdomadaire | 1/semaine (dimanche) | 8 semaines |
| Mensuelle | 1/mois | 12 mois |
| Avant migration ou mise à jour majeure | à la demande | 90 jours |
| Avant toute opération destructive | à la demande | jusqu'à validation |

Sur un hébergeur managé (Supabase, Render), activez d'abord les sauvegardes du fournisseur,
puis ajoutez un export indépendant : les sauvegardes d'un fournisseur ne survivent pas à la
perte du compte.

## Restauration

### 1. Restaurer dans une base neuve (procédure de référence)

```bash
createdb -h 127.0.0.1 -U postgres bizsense_restore
pg_restore --no-owner --role=bizsense \
           --dbname=bizsense_restore /var/backups/bizsense.dump
psql -d bizsense_restore -f /var/backups/bizsense-globals.sql   # si les rôles manquent
```

Restaurez toujours dans une base **neuve** d'abord, puis basculez : cela évite d'écraser un
état partiellement fonctionnel.

### 2. Restaurer dans une base existante

```bash
pg_restore --clean --if-exists --no-owner --role=bizsense \
           --dbname=bizsense /var/backups/bizsense.dump
```

`--clean` supprime les objets existants : à n'utiliser qu'après sauvegarde de l'état courant.

### 3. Vérifier l'intégrité

```sql
-- tête de migration identique à celle du code
SELECT version_num FROM alembic_version;

-- toutes les tables attendues existent
SELECT count(*) FROM information_schema.tables
WHERE table_schema = 'public' AND table_type = 'BASE TABLE';

-- index et contraintes présents
SELECT count(*) FROM pg_indexes WHERE schemaname = 'public';
SELECT contype, count(*) FROM pg_constraint
JOIN pg_namespace n ON n.oid = connamespace
WHERE n.nspname = 'public' GROUP BY contype;

-- volumes par table, à comparer avec la source
SELECT format('SELECT %L AS table, count(*) FROM %I;', tablename, tablename)
FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename \gexec
```

Contrôles complémentaires :

- `alembic current` = `alembic heads` ;
- l'application démarre et `GET /health/ready` renvoie `status: ready`,
  `checks.database: true` ;
- un compte de test peut se connecter (`POST /api/auth/login`) puis lire `/api/auth/me` ;
- le tableau de bord Admin (`GET /api/admin/dashboard`) répond 200 ;
- aucune valeur de rôle en majuscules (`SELECT count(*) FROM users WHERE role <> lower(role);`).

### 4. Bascule

1. mettre l'application en maintenance (ou couper le trafic) ;
2. restaurer ;
3. vérifier (étape 3) ;
4. faire pointer `DATABASE_URL` vers la base restaurée ;
5. redémarrer, vérifier `/health/ready`, rouvrir le trafic.

## Objectifs de reprise

Ces objectifs sont des **cibles à tenir**, pas un état constaté :

| Niveau | Sauvegarde en place | RPO (perte max.) | RTO (remise en service) |
| --- | --- | --- | --- |
| Minimal | dump quotidien chiffré, hors site | ≤ 24 h | ≤ 4 h |
| Recommandé | dump quotidien + archivage WAL (PITR) | ≤ 15 min | ≤ 2 h |
| Critique | réplique en lecture + PITR + restauration testée | ≤ 5 min | ≤ 1 h |

Le RTO suppose : accès aux secrets, image Docker disponible, procédure de restauration
déjà testée, et une personne disponible. Sans exercice préalable, le RTO réel est inconnu.

## Test de restauration

À exécuter **au moins une fois par trimestre** et après tout changement d'hébergement :

1. prendre la dernière sauvegarde de production chiffrée ;
2. la restaurer dans une base jetable sur une machine différente ;
3. exécuter tous les contrôles de la section 3 ;
4. consigner : date, taille, durée de restauration, version PostgreSQL, résultat.

Consignez aussi les échecs. Un test non consigné n'a pas eu lieu.

## Perte du serveur

1. **Constater** : serveur injoignable, base indisponible, ou corruption détectée.
2. **Isoler** : couper le trafic (DNS/proxy), ne pas redémarrer en boucle sur une base
   suspecte, ne pas lancer de migration.
3. **Chiffrer** : dernier instant connu de bon fonctionnement (détermine le RPO réel).
4. **Provisionner** un serveur neuf (même version majeure PostgreSQL 16).
5. **Restaurer** les rôles, puis la dernière sauvegarde valide (section « Restauration »).
6. **Vérifier** l'intégrité, puis redémarrer l'application et `GET /health/ready`.
7. **Rouvrir** le trafic, surveiller erreurs et connexions.
8. **Reconstituer** les données postérieures à la sauvegarde à partir des traces
   disponibles (journaux WhatsApp, reçus, exports), avec validation humaine.
9. **Post-mortem** : cause, RPO/RTO réels, actions correctives.

## Mise en place (à faire)

- [ ] Créer le bucket ou l'espace de sauvegarde hors du serveur applicatif ;
- [ ] générer une paire de clés de chiffrement, clé privée hors ligne ;
- [ ] installer et planifier le script de sauvegarde ;
- [ ] configurer l'alerte « aucune sauvegarde depuis 36 h » ;
- [ ] appliquer la politique de rétention ;
- [ ] exécuter un premier test de restauration et le consigner ;
- [ ] fixer une date de revue trimestrielle.
