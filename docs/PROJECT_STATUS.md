# État réel du produit - BizSense AI

> Photographie au 30 novembre 2026, après la consolidation du Team Lead. Les statuts décrivent le
> **dépôt**, pas une validation en production. Aucun appel fournisseur payant n'a été effectué pour
> établir ce document.

| Statut | Signification |
|---|---|
| **Opérationnel** | Implémenté et couvert par des tests locaux. |
| **Partiel** | Le parcours principal fonctionne, une partie est limitée ou non couverte. |
| **Conditionnel** | Dépend d'une clé, d'un fournisseur ou d'une configuration explicite. |
| **Indisponible** | Non implémenté ou volontairement hors périmètre. |

## 1. Fonctionnalités opérationnelles

| Domaine | Ce qui fonctionne | Preuves / limites |
|---|---|---|
| Inscription et connexion | Compte marchand, vérification e-mail/WhatsApp, code OTP, réinitialisation, changement d'e-mail et de numéro | Tests d'authentification et de sécurité ; limiteur partagé en base |
| Session web | Cookie `HttpOnly` + CSRF, déconnexion, expiration, redirection 401 | `apiClient.js`, tests frontend |
| Onboarding WhatsApp-first | Lien d'accès personnel, échange sans connexion directe, confirmation du numéro, création du commerce | Tests d'onboarding ; dépend de WhatsApp Cloud en réel |
| Enregistrement d'une vente | Vente au comptant, Mobile Money, à crédit ; confirmation ; idempotence | Moteur financier déterministe |
| Enregistrement d'une dépense | Dépense avec moyen de paiement, date, catégorie | Règles de moyen de paiement testées |
| Soldes et comptes | Comptes caisse / Mobile Money, apports, retraits, transferts internes | Transfert neutre sur le total des liquidités |
| Créances | Client, vente à crédit, remboursement partiel ou total, solde dû | Une vente à crédit non payée n'est pas une liquidité |
| Rapprochement | Aperçu, clôture journalière, écarts | Calcul backend, pas de calcul local |
| Rapports | Bilan hebdomadaire, séries, crédits | `reportsApi`, services déterministes |
| Corrections et annulations | Correction tracée, annulation avec motif, audit | Aucune suppression physique |
| Assistant conversationnel (français) | Texte, intentions déterministes, aperçu, confirmation explicite, aides | Fournisseur IA désactivé par défaut |
| Catalogue | Produits et catégories, activation/désactivation | Routes et écran web |
| Administration | Tableau de bord, commerces, rôles, audit, support, réglages, quotas IA | RBAC + journal d'audit |
| Supervision IA | Usage, quotas, tarifs, modèles autorisés, états fournisseurs | `GET /api/admin/ai-models`, quotas, prix |
| Pagination API | `limit`/`offset` bornés sur transactions, ventes, conversations, clients, produits | Défaut 200, maximum 500 ; réponses inchangées |
| Recherche client | `GET /api/customers?search=` | Évite de recréer un client au-delà de la première page |
| Migrations | Chaîne linéaire, tête `0028_ai_usage_costs`, installation neuve et upgrade testés | `test_migrations_chain.py` |

## 2. Fonctionnalités partielles

| Fonctionnalité | Limite actuelle |
|---|---|
| Compréhension IA des messages | Dépend d'un provider configuré et d'une allowlist ; en cas d'absence, repli déterministe ou demande de reformulation |
| Extraction de vente par IA | Fournisseur `simulated` par défaut ; l'appel réel RodiumAI n'est pas validé |
| Transcription vocale | Chaîne STT câblée (`none`, `simulated`, `rodium`, `openai`) ; aucune voix humaine réelle testée, pas de mesure WER/CER |
| Coûts IA | Coût `estimated` si un tarif versionné existe, `actual` si déclaré, sinon `unavailable` ; aucune grille chargée par défaut |
| Tarification | Publication versionnée via API Super Admin ; aucune seed de prix |
| Anglais | Commandes, aide et consultations en lecture seule ; écritures financières non validées |
| Interface web | En français uniquement ; sélecteur de langue désactivé en mode réel |
| Listes web | Première page seulement (200 éléments) ; pas de contrôle de pagination dans l'interface |
| Réglages Super Admin | Branchés au runtime (maintenance, confidentialité, devise, fuseau, langue) ; les valeurs dépendant de l'infrastructure restent à configurer dans l'environnement |
| Migrations | Le bootstrap `create_all` de `0001` reste un snapshot historique documenté, non réécrit |

## 3. Fonctionnalités conditionnelles

| Fonctionnalité | Condition |
|---|---|
| WhatsApp Cloud | `WHATSAPP_PROVIDER=cloud` + quatre secrets Meta valides |
| Envoi d'e-mails | `EMAIL_PROVIDER=smtp` + hôte, identifiants et expéditeur réels |
| Analyse financière IA | `FINANCIAL_ANALYSIS_PROVIDER=rodium`, clé RodiumAI, modèle vérifié et allowlist |
| Compréhension / extraction IA | Provider `rodium`, allowlist et clé |
| Transcription | Provider STT configuré et clé associée |
| Quotas IA | Limites publiées par le Super Admin ; sans limite, la ligne est illimitée |
| Tarifs IA | Grille publiée par le Super Admin ; sans grille, coût indisponible |
| Déploiement | Render (backend), Cloudflare Pages (frontend), Neon (PostgreSQL), secrets renseignés |

## 4. Fonctionnalités indisponibles

- Text-to-Speech et réponses vocales.
- Compréhension financière en éwé et en mina ; aucune ressource linguistique validée.
- Paiements en ligne, abonnements facturés et intégration de facturation fournisseur.
- Application mobile native.
- Graphes de connaissances, prévisions ou recommandations financières autonomes.
- Multi-instance avec état partagé (verrous WhatsApp inter-instances, cache de réglages distribué).
- Ingestion automatique des factures RodiumAI pour un coût réel.

## 5. Problèmes connus restant à traiter

1. **Validation production non réalisée.** La configuration `render.yaml` est cohérente avec le
   registre, mais aucun appel réel n'a confirmé les identifiants, les délais ni les coûts.
2. **Grille tarifaire absente.** L'écran Admin AI affiche « coût indisponible » tant qu'aucun tarif
   n'est publié. Aucun tarif ne doit être inventé.
3. **Coût réel.** Les colonnes existent (`actual_cost`, `billing_reference`, `cost_kind`) mais aucune
   source de facturation fiable n'alimente `actual_cost`.
4. **`access_provider` / `model_provider`.** Colonnes présentes, non encore renseignées par toutes
   les écritures d'usage ; la couverture des dimensions de coût reste partielle.
5. **Secondes audio.** Non enregistrées dans la table d'usage.
6. **Verrou WhatsApp mono-processus.** Deux instances peuvent traiter en parallèle deux messages
   distincts du même expéditeur (la déduplication d'un même message reste garantie en base).
7. **Pagination d'interface.** Les listes web n'exposent ni « page suivante » ni total ; elles
   chargent la première page.
8. **Documentation historique hétérogène.** Plusieurs rapports de phases coexistent dans `docs/` ;
   ils sont conservés comme archive et ne décrivent pas tous l'état actuel.
9. **Frontend : état global volumineux.** `src/lib/store.jsx` concentre session, chargement et
   mutations. Aucun refactoring massif n'a été engagé ; seuls les couplages produisant un bug réel
   ont été corrigés.
10. **Tests de charge et de latence.** Non exécutés sur des données réelles.

## 6. Indicateurs de référence

| Indicateur | Valeur constatée |
|---|---|
| Révisions Alembic | 28, tête unique `0028_ai_usage_costs` |
| Fichiers de tests backend | 84 fichiers dans `backend/app/tests/` (819 fonctions de test) |
| Tests frontend | 176 cas `node --test` |
| Fournisseur d'accès IA | RodiumAI uniquement |
| Modèles vérifiés | 7 entrées catalogue, dont 1 indisponible |
| Langues | `fr` prioritaire, `en` partiel, `ewe` et `mina` indisponibles et distincts |

Les chiffres de tests backend sont mis à jour dans le rapport de consolidation ; ils ne valent que
pour la révision indiquée.
