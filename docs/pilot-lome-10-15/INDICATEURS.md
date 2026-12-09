# Indicateurs et mesure

## Deux niveaux de preuve

1. **Tests automatisés gelés** : données synthétiques, reproductibles, sans LLM externe pour les tests de noyau. Ils mesurent le code, pas le pilote réel. Ne pas présenter ces résultats comme des résultats commerçants.
2. **Pilote réel** : 10 à 15 commerces consentis ; comparer BizSense à la source carnet/outil ; échantillons et périodes précisés ; données privées non publiées. Rien n'est mesuré tant que pilote non lancé.

## Résultats automatisés actuels (branche `feat/ai-finalization`, données synthétiques)

À mettre à jour avec sortie test finale, date et commit ; ne pas confondre nombre de tests avec nombre de commerces.

- **Corpus gelé 190 cas** : 50 montants + 50 scénarios + 30 multi + 20 corrections + 20 diagnostics + 20 données manquantes/incohérentes.
- **Seuils mission** : montants exacts **≥ 95 %** ; multi-opérations **≥ 90 %** ; réussite globale **≥ 90 %** ; traçabilité diagnostics **100 %**.
- **Résultat corpus local initial** : 50/50 montants, 50/50 scénarios, 30/30 multi ; corrections 20/20 ; diagnostics 20/20 ; données 20/20 ; total corpus listés 190/190, si confirmé dans sortie finale.
- **Régression P0-1 / P0-2** : créances `outstanding_amount`, statuts canoniques + alias `partial`, exclusion incohérente ; signes reversals ventes/dépenses/stock/fournisseurs/remboursements/activité ; ventilations + `repayments_total`, `repayments_count`, `history` reconstruite ; isolation `business_id`.
- **Confirmation** : corpus corrections vérifie aucune `Transaction` avant confirmation ; corrections ne touchent pas les autres opérations ; correction incomprise ne modifie rien ; reversal conserve originale ; idempotence testée par tests projet.
- **Diagnostic** : `BusinessDiagnostic` contient `kind`, `title`, `observation`, `evidence`, `period_start`, `period_end`, `possible_causes`, `confidence`, `confidence_reason`, `limits`, `action`. Sortie `as_message` contient `Diagnostic`, `Période`, `Observation`, `Preuves`, `Causes possibles`, `Confiance`, `Limites`, `Action recommandée`, `à vérifier`.
- **Context Engine** : profil + produits bornés, max 5, max 1 200 caractères contexte, historique 8 × 500 + total 6 000, scope `business_id`, web + WhatsApp, best-effort, aucune donnée client/montant/secret.
- **Voice** : tests voice channel, pending, sale, corrections, transcription, intelligence, idempotence, no-write-without-confirmation ; résultat final à rejouer.
- **Proactivité** : consentement requis ; no-write ; dédup ; isolation ; suggestions data-grounded ; `fact` / `estimate` / `hypothesis` ; test projet + finalisation.
- **IA budgets** : tests `test_ai_budgets`, `test_ai_usage_service`, `test_admin_ai_usage` ; 73 passed + 2 skipped locaux à confirmer ; reservation idempotente, `AIBudgetExceeded`, `AIBudgetCurrencyMismatch`, `set_budget`, `reserve_budget`, `regularize`, `release`, `consume`, pricing. Localement `ai_prices` non configuré ; coûts `non disponible`, pas zéro.
- **Sauvegarde technique** : `scripts/backup_database.py` + `scripts/verify_backup.py` testés sur cluster **PostgreSQL 18.7 temporaire isolé** ; SHA256 ok ; restore ; `tables_compared: 45` ; `alembic_version` `0037_product_image_url` ; lignes test 1 + rest insertion ; **pas** base production ; **pas** PostgreSQL 16 requis test ici. Conservation offsite chiffrée + restauration base réellement utilisée restent `non validé`.
- **Full tests** : résultat final à insérer ; tests préexistants non modifiés pour forcer le succès ; test cassé corrigé ouvert si pertinent.

## Indicateurs produit et confiance

| Indicateur | Définition | Cible pilote | Source | Fréquence |
|---|---|---|---|---|
| Montants exacts | montants opérationnels corrects / montants comparés ; erreur d'unité `mille`, `million`, `k`, virgule comptée séparément | **≥ 95 %** pilote + corpus | réconciliation source + corpus | J1/J7/J14 |
| Opérations type / paiement / date / catégorie | champs corrects / champs vérifiés | ≥ 90 % global pilote ; champs critiques sans anomalie critique | carnet + transactions + historique | J7/J14 |
| Multi-opérations | messages N-op entièrement corrects / messages N-op testés ; compter manquantes, dupliquées, type/paiement/date/montant | **≥ 90 %** | corpus + pilote échantillon | J1/J7/J14 |
| Réussite globale | scénarios corrects / scénarios applicables ; périmètre listé ; NR exclus explicitement | **≥ 90 %** | corpus + pilote | J14/J28 |
| Clarifications appropriées | ambiguïtés détectées + questions précises / ambiguïtés testées ; faux positifs mesurés | aucune opération incomplète confirmée ; clarté | logs + réconciliation | J7/J14 |
| Corrections | corrections réussies sans effet collatéral / corrections tentées ; opération N ; montant, type, catégorie, paiement, client, date | ≥ 95 % sans perte ; zéro double effet | pending payload + historique + carnet | J7/J14 |
| Données manquantes | vrai positifs / attendus + faux positifs + silences incorrects | pas de zéro/estimation inventée ; clarté | scénarios + réponses | J1/J7 |
| Données incohérentes | incohérences détectées / incohérences seedées ; `settled_with_positive_outstanding`, `open_status_with_zero_outstanding`, `unknown_status`, reversal incorrect, mismatch montant, source vs BizSense | P0 si chiffre financier faux ; détection maximisée | `assess_receivable`, diagnostic, réconciliation | J7/J14 |
| Doublons / opérations non confirmées | doublons / total ; écriture sans confirmation / total ; replay vocal ; aperçu + confirmation répétée | **0** | historique + transactions + audit | continu |
| Montants inventés / erreurs confirmées | chiffres inventés + erreurs confirmées ; source absente vs `0` vs incohérent | **0 chiffre inventé ; toute anomalie critique bloque** | rédacteur rejet + réconciliation + incident | continu |
| Fuite inter-commerce | accès/donnée exposée d'un `business_id` à un autre / tests + incidents ; contexte + outils + historique | **0** | tests isolation + audit + incident | continu |
| Diagnostic traçabilité | diagnostics contenant période + observation + preuves + causes marquées + confiance + limites + action + chiffres sourcés / total | **100 %** synthetic + pilote | `BusinessDiagnostic` + vérification | J1/J7/J14 |
| Diagnostic qualité | causes correctes vs hypothèses + fausses alertes + silences ; calibration confiance | calibration ; aucune cause présentée comme certaine | pilote + revue métier | J14/J28 |
| Données corrigibles | données manquantes puis complétées sans inventer ; corrections post-confirmation propres | amélioration + zéro anomalie non résolue critique | diagnostic + pilote | J14/J28 |

## Indicateurs commerce et adoption

| Indicateur | Définition | Cible | Source |
|---|---|---|---|
| Commerces recrutés / actifs | volontaires inscrits / utilisant ≥1 opération ou consultation sur 7 jours | pilote 10-15 ; activation à mesurer | statut pilote + usage |
| Utilisation | opérations + questions + corrections / jour ; sessions ; usage autonome ; features utilisées/ignorées | régularité réelle, pas volume forcé | logs minimisés |
| Temps | saisie vs vérification vs correction ; temps parlé/gagné perçu ; time-to-first-value | réduire effort sans sacrifier confiance | observation + questionnaire |
| Réconciliation | opérations source vs BizSense ; écarts résolus / total ; journée témoin + semaine | tout écart investigué ; zéro anomalie critique ; taux mesuré | carnet + transactions + reversals |
| Correction satisfaction | corrections sans perte + compréhension | amélioration + zéro corruption | questionnaire + incidents |
| Satisfaction / intention | 1-5 ; intention continuer ; verbatims consentis | sans seuil inventé ; décision humaine | questionnaire J14/J28 |
| Support | tickets, P0/P1/P2, résolution, causes, incidents ; satisfaction | P0/P1 bloquants résolus ; charge acceptable | tickets |
| Confiance | perception chiffres + diagnostic + voix + proactivité ; confirmation comprise | confiance fondée, pas flatterie | questionnaire |

## Voix

- Taux transcription correcte ; montants vocaux exacts ; noms/dates/paiement corrects ; corrections vocales ; clarification ; abandon ; latence perçue.
- Toute opération vocale suit confirmation ; mesurer `in_progress`, `outcome_unknown`, replay, doublon, rejet sûr, clé idempotence ; taux double-écriture **0**.
- Ne pas inventer qualité STT sans audio pilote consenti ; résultat automatisé synthétique distinct.

## Proactivité

- Notifications envoyées / commerce / semaine ; `kind` ; `category` ; `priority` ; `basis` ; ouverture ; action recommandée puis confirmation ; fausse alerte ; doublon ; utilité ; désactivation ; quiet hours ; données manquantes.
- Aucune notification proactive = écriture sans confirmation ; les montants proactifs sont ceux calculés backend.
- Séparer `fact`, `estimate`, `hypothesis` ; ne pas convertir une suggestion en incident prouvé.

## Coûts IA

**Objectif : coûts IA mesurés et plafonnés.** Ne pas déclarer atteint sur la base d'une prévision.

- Prix modèle principal + secondaire `anthropic/claude-haiku-5-5`, `google/gemini-3.8-flash` : source officielle + devise + date, pas prix inventé. Aucun prix configuré localement ; `estimate_cost` renvoie `(None, None)` ; coûts `unavailable` / `non mesuré`, jamais zéro.
- Usage `AIUsageRecord` : input/output tokens, cached, tool, audio selon disponible, provider, model, feature, call type, merchant, user, channel, correlation id, source message, statut erreur, reservation. Mesurer par `merchant_id`, feature (`understand_message`, `conversation_plan`, `answer_compose`, transcription, etc. selon `contracts.py`), modèle, jour/semaine.
- Coûts `billed_amount`, `currency`, `cost_source`, `estimated_cost`, `actual_cost` si disponible ; distinguer `non mesuré`, `estimé`, `facturé`. Ne pas convertir devise sans taux réel.
- Budgets `AIBudget` scope type/feature/merchant, période mensuelle, `limit_amount`, `used_amount`, `reserved_amount`, currency ; `AIBudgetReservation` `reserved`, `regularized`, `released`, `expired`, montants, idempotence. `AIBudgetExceeded` ; `AIBudgetCurrencyMismatch`. `AI_GATEWAY_ALLOWED_MODELS`, quotas appels + budgets monétaires ; `AI_BUDGETS_VALIDATION.md`.
- Métriques : coût / commerce / mois ; / jour ; / opération enregistrée ; / question ; / voix ; / diagnostic ; input+output ; retries (une retentative du rédacteur = coût possible) ; rejets hors liste ; `budget_exceeded` ; coût `unavailable` ; budget restant ; `reserved`, `regularized`, `released`, `expired` ; coût plafond.
- **Caps pilote** : à fixer en devise + plafond global + plafond par commerce + plafond feature + comportement `AIBudgetExceeded`, pas valeurs inventées. Avant ouverture vérifier aucun appel hors budget, prix absent refusé selon politique, réservations idempotentes, restitution budget sur erreur, pas appel provider si modèle non allowlisté.
- Rapport coût : données `non mesuré` tant que pilote + prix + factures + usage non disponibles ; coût IA n'est pas coût financier du commerçant.

## Sauvegarde et opération

- Sauvegarde quotidienne chiffrée hors site ; SHA256 ; restauration vers base vide + source vs restauration tables + lignes + `alembic_version` + `sha256` + `status=ok` + `tables_compared`.
- RPO/RTO mesurés, pas inventés ; test restauration base réellement utilisée ; rôles/globals ; secrets coffre ; monitoring sauvegarde absente ; backup sans destination chiffrée hors GitHub/Render ne protège pas pilote réel.
- Disponibilité, erreurs, logs redacted, latence, incidents ; rate limits ; production non testée.

## Définitions

- **Cas correct** : tous contrôles obligatoires du corpus passent ; `NR` = non testé, jamais compté comme réussi.
- **Montant exact** : valeur FCFA entière exacte, pas approximation, arrondi, conversion inventée, montant dupliqué ; quantité × prix unitaire seulement si explicitement non ambigu ; `price_ambiguous` reste clarification.
- **Source vérifiée** : chiffre relié à transactions `confirmed`, reversals, bornes période, `business_id`, créance `outstanding_amount`, calcul backend ; donnée manquante identifiée.
- **Traçabilité diagnostic** : origine, période, observation, preuves chiffrées disponibles, causes marquées `à vérifier`, confiance + raison, limites, action, recommandation prudente ; aucune cause/prévision inventée.
- **Stop go** : section `SUPPORT.md` ; final `docs/BIZSENSE_AI_FINALIZATION_REPORT.md` ; **statut `READY FOR CLOSED PILOT` seulement si toutes conditions et aucun blocage critique, en particulier finance, confirmation, fuite, sauvegarde, anomalie.**

## Collecte minimale pilote (hors dépôt)

Code P__, période, nombre, numérateurs/dénominateurs, type erreur anonymisé, kind diagnostic, cause `hypothèse vérifiée/ non`, canal, feature, coût si consenti, incident, commentaire nettoyé. Pas montants privés ni identités dans dépôt public.
