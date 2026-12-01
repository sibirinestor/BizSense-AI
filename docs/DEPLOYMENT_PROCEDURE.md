# Procédure de déploiement et de retour arrière

## Pré-requis

- Sauvegarde PostgreSQL vérifiée (`scripts/backup_database.py` + `scripts/verify_backup.py`).
- Branche locale synchronisée avec `origin/dev`.
- Tests backend et frontend verts.
- Migrations Alembic appliquées localement (SQLite + PostgreSQL si possible).

## Étapes

1. **Sauvegarde** : exécuter `backup_database.py` sur la base de production,
   vérifier l'empreinte SHA-256.
2. **Validation du commit** : `git status` propre (ou stash documenté),
   `git log` cohérent.
3. **Tests automatisés** : backend complet + PostgreSQL + concurrence ;
   frontend tests + build.
4. **Vérification des migrations** : `alembic heads` (un seul head),
   `alembic upgrade head` sur une base jetable.
5. **Déploiement backend** : push sur `origin/dev` (Render déploie via Docker).
   Surveiller les logs Render et `/health/ready`.
6. **Contrôle de santé** : `GET /health/ready` → 200, schéma à jour.
7. **Déploiement frontend** : Cloudflare Pages redéploie automatiquement
   depuis `dev`.
8. **Tests post-déploiement** : `scripts/verify_production.py` (non destructif),
   test manuel du webhook WhatsApp (GET challenge).
9. **Procédure de retour arrière** :
   - Revenir au commit précédent (`git revert` ou redéploiement de l'image
     Docker antérieure).
   - Si migration appliquée : `alembic downgrade <revision>` uniquement après
     analyse d'impact et sauvegarde.
   - Restaurer la base depuis le dump vérifié si nécessaire (`verify_backup.py`).

## Règles

- Aucune migration destructive sans analyse et autorisation.
- Aucun déploiement production sans autorisation explicite.
- Jamais de secrets dans le dépôt ou les logs.
- Toujours tester dans un environnement isolé avant production.
