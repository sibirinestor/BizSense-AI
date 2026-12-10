# Super Admin BizSense AI — Roadmap

## Fait dans ce chantier (additif, non déployé)
- RBAC : permissions `subscription:read/write`, `billing:read`, `content:write`, `report:read`, `support:manage` (+ non-délégabilité des écritures sensibles).
- Données : migration `0038` (`subscription_plans`, `business_subscriptions`, `platform_announcements`) ; modèles SQLite/PostgreSQL compatibles.
- API : overview enrichi, recherche permission-aware, plans/abonnements, facturation honnête, annonces, détail entreprise consolidé, révocation sessions marchand, résumé sécurité, export CSV audité.
- UI : pages Abonnements (réelle), Facturation, Contenu, Sécurité ; dashboard overview périodé + export ; recherche globale header ; navigation/labels/routes mises à jour.
- Tests : `test_admin_superadmin.py` (9) + navigation front adaptée ; `npm test` 274/274 ; build OK.

## Décision produit requise (bloquant)
1. **Prestataire de paiement** : choisir et intégrer un PSP réel (checkout + webhooks signés + journalisation des références, factures). Tant qu’il n’existe pas, la facturation reste `not_configured` (aucun encaissement simulé).
2. **Routage IA** : inchangé dans ce chantier (Haiku principal / Gemini secondaire conservés). Toute modification du routage doit être explicitement protégée (décision produit séparée, hors mission).
3. **Legacy plans JSON** : trancher la dépréciation de `/api/admin/subscriptions/plans` (settings) au profit de `/superadmin/plans` (table) — la UI suit déjà la table.

## Prochaines étapes recommandées (ordre)
1. Relecture sécurité + exécution suite backend complète (`pytest -q`) et `alembic upgrade` sur base jetable PostgreSQL pour valider `0038`.
2. UI onglets entreprise (endpoint détail déjà prêt) + job d’expiration des abonnements (trial/expiré) sans suppression.
3. Workflow d’abonnement : changement de plan/suspension tracé (nouvelle assignation + audit) plutôt que mutation silencieuse.
4. Alerting : branchement email/Slack sur signaux critiques (refus répétés, incidents élevés, budgets IA) — aucune alerte simulée.
5. Exports PDF/XLSX seulement si dépendance validée ; sinon CSV suffit.
6. Indexation recherche globale si volume confirmé (aujourd’hui `ilike` borné).

## Risques / garde-fous
- Ne jamais afficher de faux chiffres ni de secret ; tout montant sans source réelle = `not_configured`.
- Ne jamais modifier une transaction financière de commerçant depuis la console.
- Ne déployer/pousser/fusionner qu’avec autorisation explicite.
