# Catalogue des actions de l'assistant BizSense AI

**Date :** 2026-11-30  
**Périmètre :** code du dépôt, sans appel fournisseur payant, sans modification du corpus M5.  
**Règle commune :** toute écriture financière passe par le moteur déterministe, un aperçu et une confirmation explicite. Le modèle ne calcule ni solde officiel, ni écriture en base.  
**Langues :** le français couvre tous les parcours. L'anglais ne couvre que l'aide, le menu, les confirmations `yes`/`no` et les consultations en lecture seule. L'Éwé et le Mina sont reconnus comme préférence mais indisponibles.

## Statuts utilisés

- **Opérationnel** : chemin implémenté, testé localement, utilisable avec la configuration actuelle.
- **Conditionnel** : nécessite une variable d'environnement ou un provider configuré.
- **Partiel** : une partie seulement est disponible ; la limite est explicite.
- **Absent** : aucune action exposée au modèle.

## A01 — Enregistrer une opération simple

| Champ | Valeur |
|---|---|
| Identifiant interne | `transaction.create` |
| Description | Vente, dépense, crédit, remboursement, transfert interne, achat de stock, paiement fournisseur, retrait ou apport. |
| Paramètres | `transaction_type`, `amount`, `currency`, `payment_method`, `occurred_at`, `description`, `category`, `customer_name`/`supplier_name`, `source_account`/`destination_account`. |
| Permissions | Identité WhatsApp liée à un commerce actif ; écriture limitée au `business_id` de la conversation. |
| Validations | Montant > 0, type explicite, date non future, moyen de paiement si nécessaire, client si crédit/remboursement, atomicité, confirmation explicite. |
| Erreurs | Montant manquant/ambigu, type manquant, date invalide, moyen inconnu, client manquant, opération incomplète. |
| Résultat au modèle | Aperçu construit par le backend, puis résultat réel après confirmation. Jamais un succès avant l'écriture. |
| Statut | **Opérationnel** — `transaction_extraction.py`, `confirmation_service.py`, `financial_rules.py`. |
| Tests associés | `test_phase2_confirmation.py`, `test_phase3_financial_audit.py`, `test_phase3_transaction_creation.py`, `test_phase16_multi_tenant_isolation.py`. |

## A02 — Enregistrer une vente détaillée

| Champ | Valeur |
|---|---|
| Identifiant interne | `sale.create` |
| Description | Vente avec lignes produit, quantité, prix unitaire, remise éventuelle, client et paiement. |
| Paramètres | `lines[]` (`product_text`, `quantity`, `unit`, `unit_price`), `amount_paid`, `paid_in_full`, `payment_method`, `customer_name`, `discount_total`. |
| Permissions | Même isolation que A01 ; vente à crédit exige un client. |
| Validations | Schéma Pydantic strict, aucun produit/prix inventé, prix unitaire ou total cohérent, stock si activé, confirmation. |
| Erreurs | Réponse provider invalide, vente incomplète, quantité/prix manquant, client manquant. |
| Résultat au modèle | Brouillon validé, aperçu, puis vente confirmée via `sale_service`. |
| Statut | **Opérationnel avec provider simulé** ; provider Rodium conditionnel à `RODIUM_API_KEY` et `RODIUM_MODEL`. |
| Tests associés | `test_phase3_task7_sales.py`, `test_phase3_task8_sale_conversation.py`, `test_phase8_mvp_conversation.py`. |

## A03 — Consulter les soldes

| Champ | Valeur |
|---|---|
| Identifiant interne | `balance.query` |
| Description | Soldes théoriques par compte et total. |
| Paramètres | Aucun ; portée déterminée par le commerce de la conversation. |
| Permissions | Lecture seule du commerce courant. |
| Validations | Calcul par `get_account_balances`; aucune valeur fournie par le modèle. |
| Erreurs | Aucun compte configuré ; données incomplètes signalées. |
| Résultat au modèle | Texte factuel avec montants backend. |
| Statut | **Opérationnel** — `assistant_insights.py`. |
| Tests associés | `test_phase8_mvp_conversation.py`, `test_phase6_weekly_and_assistant.py`, `test_ai_language_and_proxy.py` (lecture seule anglaise). |

## A04 — Consulter ventes et dépenses

| Champ | Valeur |
|---|---|
| Identifiant interne | `sales.query`, `expenses.query` |
| Description | Totaux des ventes/dépenses pour aujourd'hui ou la semaine. |
| Paramètres | Période implicite (`aujourd'hui` ou semaine courante). |
| Permissions | Lecture seule, commerce courant. |
| Validations | `aggregate_activity` reste l'unique agrégateur ; ventes à crédit distinguées des encaissements. |
| Erreurs | Aucune donnée : réponse zéro explicite, pas d'invention. |
| Résultat au modèle | Totaux espèces, Mobile Money, crédit, encaissements, postes de dépenses. |
| Statut | **Opérationnel** — `assistant_insights.py`. |
| Tests associés | `test_phase8_mvp_conversation.py`, `test_phase6_weekly_and_assistant.py`, `test_ai_language_and_proxy.py` (lecture seule anglaise). |

## A05 — Produire le bilan hebdomadaire

| Champ | Valeur |
|---|---|
| Identifiant interne | `weekly.summary` |
| Description | Bilan de la semaine avec complétude, comptes, écarts, créances et questions de contrôle. |
| Paramètres | `week_start` optionnel pour l'API ; commande WhatsApp « bilan de la semaine ». |
| Permissions | Lecture seule, commerce courant. |
| Validations | `build_weekly_summary`, règles de complétude canoniques, écarts non calculés si soldes réels manquants. |
| Erreurs | Commerce introuvable, période invalide, données insuffisantes. |
| Résultat au modèle | Résumé structuré et texte ; les causes restent des hypothèses. |
| Statut | **Opérationnel** — `weekly_summary_service.py`. |
| Tests associés | `test_phase6_weekly_and_assistant.py`, `test_financial_completeness_weekly.py`. |

## A06 — Expliquer un écart de clôture avec l'IA

| Champ | Valeur |
|---|---|
| Identifiant interne | `ai.reconciliation.explain` |
| Description | Analyse explicative d'une clôture à partir d'un snapshot figé. |
| Paramètres | `close_id`, clé d'idempotence, provider. |
| Permissions | Marchand authentifié et propriétaire du commerce ; provider configuré. |
| Validations | Snapshot backend, hash, validation stricte des montants, faits/hypothèses/manques, pas de fallback après issue incertaine. |
| Erreurs | Provider désactivé, configuration, authentification, quota, timeout, réponse invalide. |
| Résultat au modèle | Analyse persistée avec confiance calculée backend. |
| Statut | **Conditionnel** — nécessite `FINANCIAL_ANALYSIS_PROVIDER=rodium`, `RODIUM_API_KEY`, `RODIUM_MODEL`. Testé avec provider simulé, pas d'appel payant effectué. |
| Tests associés | `test_phase5_p0_ai_analysis.py`, `test_phase5_p0_ai_idempotency.py`, `test_phase5_p0_financial_analysis_provider.py`. |

## A07 — Corriger ou annuler une opération

| Champ | Valeur |
|---|---|
| Identifiant interne | `transaction.correct`, `transaction.cancel_last` |
| Description | Correction d'un aperçu en attente ; annulation de la dernière opération confirmée avec confirmation dédiée. |
| Paramètres | Champs corrigés (`amount`, `category`, `type`, `payment_method`) ou identifiant de transaction. |
| Permissions | Commerce courant ; opération non liée à une vente/créance pour l'annulation générique. |
| Validations | Pending actif, appartenance au commerce, confirmation, statut annulé conservé dans l'historique, recalcul des soldes. |
| Erreurs | Aucun pending, pending expiré, opération introuvable, flux dédié requis. |
| Résultat au modèle | Message réel après écriture ou refus ; aucun faux succès. |
| Statut | **Opérationnel** — `confirmation_service.py`, `transaction_service.py`. |
| Tests associés | `test_phase6_transaction_correction.py`, `test_phase3_financial_audit.py`, `test_phase2_confirmation.py`. |

## A08 — Aide, menu et langues

| Champ | Valeur |
|---|---|
| Identifiant interne | `assistant.help`, `assistant.menu`, `assistant.language.set` |
| Description | Afficher les capacités, le menu, changer la langue préférée. |
| Paramètres | Langue demandée (`fr`, `en`, `ewe`, `mina`). |
| Permissions | Lecture ; préférence limitée à l'utilisateur courant. |
| Validations | Commande de langue sur message entier, pas d'interception d'une opération, persistance dans `users.preferred_locale`, audit. |
| Erreurs | Langue inconnue ; Éwé et Mina reconnus mais indisponibles. |
| Résultat au modèle | Réponse d'aide ou message honnête sur le niveau de support. |
| Statut | **Partiel** — français complet ; anglais limité à l'aide, au menu, aux confirmations `yes`/`no` et aux consultations en lecture seule ; Éwé et Mina non opérationnels. |
| Tests associés | `test_ai_language_and_proxy.py`. |

## A09 — Transcrire une note vocale

| Champ | Valeur |
|---|---|
| Identifiant interne | `audio.transcribe` |
| Description | Télécharger un média Meta, vérifier taille/type/durée, transcrire puis réutiliser le pipeline texte. |
| Paramètres | `media_id`, MIME, taille, durée. |
| Permissions | Webhook signé HMAC, identité WhatsApp. |
| Validations | Allowlist MIME, taille maximale, durée maximale, protection SSRF, pas d'écriture avant confirmation. |
| Erreurs | Provider absent, téléchargement refusé, format non supporté, audio trop long, transcription vide. |
| Résultat au modèle | Texte transcrit ; indice `fr` ou `en` selon la préférence, `fr` par défaut. Le Mina et l'Éwé ne sont jamais transmis comme langue valide. |
| Statut | **Conditionnel** — `TRANSCRIPTION_PROVIDER=none` par défaut ; `rodium` ou `openai` si configuré. |
| Tests associés | `test_phase3_task4_voice_transcription.py`, `test_phase5_p0_media_ssrf.py`. |

## A10 — Lier un compte et s'inscrire

| Champ | Valeur |
|---|---|
| Identifiant interne | `whatsapp.link`, `whatsapp.onboarding` |
| Description | Connexion d'un numéro vérifié, inscription autonome avec consentement, codes à usage unique. |
| Paramètres | Code de liaison, nom, secteur, ville, confirmation. |
| Permissions | Numéro non encore rattaché ; aucune revendication automatique d'un compte Web. |
| Validations | Hash du code, expiration, usage unique, consentement, OTP, isolation des identités. |
| Erreurs | Code invalide/expiré, numéro déjà rattaché, conflit d'identité. |
| Résultat au modèle | Message d'onboarding ou de liaison ; aucun compte créé sans confirmation. |
| Statut | **Opérationnel** — tests phase 14/14b. |
| Tests associés | `test_phase14_whatsapp_signup.py`, `test_phase14b_onboarding_hardening.py`, `test_phase13_phone_auth.py`. |

## Actions volontairement absentes

| Capacité | Raison |
|---|---|
| Tool calling générique exposé au modèle | Aucun catalogue d'outils exécutables n'est transmis à un LLM. Le pipeline déterministe agit à la place. |
| Exécution SQL ou lecture directe de base par le modèle | Interdite par conception. |
| Génération vocale (TTS) | Aucun provider TTS n'est câblé. |
| Notifications proactives envoyées | Scheduler, consentement dédié, templates Meta et historique ne sont pas implémentés. |
| Compréhension financière Éwé/Mina | Aucun corpus validé par des locuteurs natifs ; langues distinctes et indisponibles. |
| Navigation dans l'historique conversationnel par le LLM | L'état et le pending sont déterministes ; aucun historique complet n'est envoyé au modèle. |
