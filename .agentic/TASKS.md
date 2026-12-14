# Task Board

| ID | Task | Owner | Status | Dependencies | Acceptance criteria |
|---|---|---|---|---|---|
| T-001 | Initialize project context | orchestrator | DONE | — | Project profile and state reflect verified repository facts |
| T-002 | Réponses IA pro / langage simple + listes de crédits clients | orchestrator + backend-engineer | DONE | T-001 | Voir critères T-002 ci-dessous |
| T-003 | Revue QA indépendante des questions crédit | qa-engineer | DONE | T-002 implémenté | PASS + rejeu final sur diff gelé (76 tests, EXIT:0) |
| T-004 | Revue sécurité/code review du diff | security-engineer + code-reviewer | DONE | T-002 implémenté | Sécurité F1–F3 corrigés ; code-review HIGH/MEDIUM corrigés + testés ; LOW-10/F4–F6 en backlog |

## Backlog noté (hors T-002)

- Perf : agrégation SQL `GROUP BY customer_id` au lieu du chargement Python
  complet ; tuple de statuts ouverts dupliqué à 3 endroits.
- Test préexistant sensible au lundi :
  `test_mission13...::test_daily_recap_is_created_once_and_never_duplicated`
  échoue le lundi (récap hebdo activé ce jour) — prouvé sans ce diff.
- Rapport mensuel d'un mois passé : les débiteurs listés sont ceux d'aujourd'hui
  (total préexistant inclus), pas ceux de fin de mois historique.
- Smoke LLM réel (planificateur + rédacteur RodiumAI) non exécuté : chemins
  couverts par doubles scriptés + fallback déterministe.

## T-002 — Critères d'acceptation mesurables

Contexte vérifié dans le code (2026-12-14) :
- Le pipeline déterministe `business_advisor._answer_receivables` ne reconnaît pas
  « Combien doit Thandi ? », « Qui a pris à crédit ? », « Liste des clients à crédit ».
- `assistant_insights` (repli) ne donne que des totaux, aucun nom de débiteur.
- L'outil planificateur `get_receivables` n'accepte pas de filtre client et le
  fallback `render_fallback` n'affiche que le total, jamais les noms.
- Les messages cités par l'utilisateur (mélange FR/EN, doublons « 12 jours / 2 semaines »)
  ne correspondent à aucune chaîne du dépôt : ce sont des exemples à surpasser,
  pas des chaînes à corriger telles quelles.

Critères :
1. Sans LLM (pipeline déterministe) :
   - « Qui me doit ? », « Quels clients ont pris à crédit ? », « Liste des clients à crédit »
     → liste agrégée par client (nom + montant dû), nombre de débiteurs, total.
     Aucun débiteur → message simple et pro indiquant 0 FCFA et comment ajouter un crédit.
   - « Combien doit Thandi ? » / « Que doit Thandi ? » / « Thandi doit combien ? »
     (client connu avec solde) → montant exact dû par ce client (plusieurs créances additionnées),
     mention « en retard » seulement si une échéance est dépassée.
   - Client connu sans solde ouvert → « ne doit rien » explicite (0).
   - Nom introuvable → ne pas affirmer 0 pour ce nom ; le dire simplement et donner la liste complète.
   - « Thandi me doit 5 000 FCFA » (opération, pas une question) → parcours d'enregistrement
     inchangé, jamais transformé en consultation.
2. Chemin planificateur LLM :
   - `get_receivables` accepte un argument optionnel `customer`, agrège par client,
     expose `debtor_count`, `truncated`, `customer_found`, échéance la plus proche.
   - `render_fallback` liste chaque débiteur (nom + montant), pas seulement le total.
   - Prompt planificateur : exemples de routage « Combien doit X ? » et « Qui a pris à crédit ? ».
   - Prompt rédacteur : français simple (phrases courtes, mots courants, tutoiement cohérent),
     réponse directe d'abord, citer chaque débiteur présent dans les résultats,
     aucun mélange FR/EN, aucun jargon technique.
3. Rapport mensuel (`build_period_report` monthly) : langage simple, montants formatés,
   liste des clients qui doivent encore de l'argent (ou « personne ne doit rien »).
4. Aucune écriture financière ajoutée par ces lectures ; `business_id` toujours injecté serveur.
5. Tests ciblés existants + nouveaux tests passent ; aucun test existant cassé par le diff.
