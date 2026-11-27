# BizSense AI — Statut de soumission MVP

**Date :** 2026-11-24  
**Périmètre :** parcours financier, authentification e-mail complète, correction, analyses IA Web,
résumé hebdomadaire, WhatsApp Cloud (code), transcription (code), PostgreSQL et validation navigateur.

Le détail des preuves est dans `docs/FINAL_VALIDATION_REPORT.md`.

---

## 1. Ce qui est démontrable aujourd'hui

| Parcours | Statut | Preuve |
| --- | --- | --- |
| Inscription + e-mail de vérification | **Fonctionne** | SMTP local réel, jeton reçu et utilisé, 364 tests backend au dernier passage. |
| Vérification de compte par lien | **Fonctionne** | Chrome : `?verify_token=`, activation, connexion. |
| Connexion | **Fonctionne** | Chrome + API, JWT avec empreinte du mot de passe. |
| Mot de passe oublié | **Fonctionne** | E-mail réellement livré au SMTP local, réponse générique. |
| Réinitialisation du mot de passe | **Fonctionne** | Lien/ token à usage unique, ancien mot de passe refusé, replay refusé, ancien JWT révoqué. |
| Vente cash / crédit / dépense / remboursement | **Fonctionne** | Scénario PostgreSQL : 4 opérations, 14 000 FCFA, aucun doublon. |
| Déclaration de solde et clôture | **Fonctionne** | Déclaré 14 000, écart 0. |
| Correction d'opération | **Fonctionne** | Backend + modale navigateur, toast et audit. |
| Annulation d'opération confirmée | **Fonctionne** | Backend + modale navigateur + commande WhatsApp avec confirmation ; statut conservé, soldes inversés, audit. |
| Résumé hebdomadaire | **Fonctionne** | Ventes 20 000, encaissements 17 000, dépenses 3 000, net 14 000 ; formule d'argent attendu, frais Mobile Money et statut de complétude. |
| Liaison WhatsApp ↔ compte Web | **Fonctionne en simulation** | Code temporaire à usage unique, empreinte SHA-256, expiration, audit ; testé sans appel Meta réel. |
| Analyse IA d'une clôture | **Branchée, bloquée par la clé** | `503 provider_disabled`, message clair, aucune invention. |
| Analyse IA depuis WhatsApp | **Branchée, bloquée par la clé** | Réutilise le snapshot et la validation Rodium ; dernière clôture ; réponse factuelle + hypothèses séparées ; aucun test réel. |
| Questions à l'assistant | **Fonctionne** | Ventes, dépenses, solde, pourquoi, résumé ; forme impérative « Fais-moi le bilan » prise en charge. |
| Premier message contenant une opération | **Fonctionne** | Accueil puis traitement immédiat ; test de régression dédié. |
| Déclaration de solde par chat | **Protégée, non enregistrée** | Jamais transformée en dépense ; orientation vers Rapprochement. |
| WhatsApp Cloud (texte/audio) | **Code prêt, non testé réel** | Signature, déduplication, média, envoi, filtre du numéro, MIME avec codec ; tests simulés. |
| Transcription audio | **Code prêt, non testé réel** | Client OpenAI testé avec transport simulé, plafonds, extensions, erreurs ; aucun audio réel. |
| PostgreSQL | **Validé localement** | 9 migrations, dont `0009_wa_link_codes` ; downgrade/upgrade et scénario API complets. |
| Mode démonstration | **Fonctionne** | Données fictives séparées, bandeau permanent. |

## 2. Ce qui n'est pas encore livrable en production

1. **Identifiants Meta / Rodium / transcription** absents : les intégrations ne sont pas validées
   en réel et ne doivent pas être présentées comme opérationnelles.
2. **Fournisseur SMTP externe** non testé : seul un SMTP local de capture a été validé.
3. **SMS** absent ; l'e-mail couvre le parcours actuel.
4. **Sauvegardes / TLS / supervision / rate limiting partagé** absents.
5. **Liaison WhatsApp ↔ compte Web** implémentée par code temporaire et testée en simulation ; elle n'est pas encore validée avec un vrai numéro Meta.
6. **Envoi planifié du résumé hebdomadaire sur WhatsApp** absent (aucun scheduler).
7. **Paiement / facturation** hors périmètre.
8. **Test de charge / concurrence multi-process / mobile** non exécutés.

## 3. Vérifications exécutées

```bash
cd backend
BIZ_TEST_DB_PATH=/tmp/final_validation_full_$$.db \
  .venv/bin/python -m pytest -q -p no:warnings
# 364 tests collectés, tous passés, exit 0 (24/11/2026)

cd ..
npm test
# 36 tests, 36 pass, 0 fail

npm run build
# ✓ 61 modules, built
```

Validation PostgreSQL :

```bash
DATABASE_URL=postgresql+psycopg://bizsense:bizsense@127.0.0.1:5436/bizsense \
  .venv/bin/alembic upgrade head      # 0009_wa_link_codes
DATABASE_URL=postgresql+psycopg://bizsense:bizsense@127.0.0.1:5436/bizsense \
  .venv/bin/alembic downgrade base    # succès
DATABASE_URL=postgresql+psycopg://bizsense:bizsense@127.0.0.1:5436/bizsense \
  .venv/bin/alembic upgrade head      # succès
```

Validation navigateur : Chrome headless, connexion, vérification, reset, transactions, correction,
analyses, rapports, WhatsApp. Aucune erreur console hors `503` IA attendu.

## 4. Configuration minimale

Backend (`backend/.env`) :

```dotenv
APP_ENV=development
DEBUG=true
DATABASE_URL=sqlite:///./data/bizsense.db

EMAIL_PROVIDER=console
FRONTEND_APP_URL=http://localhost:5173

WHATSAPP_PROVIDER=simulated
TRANSCRIPTION_PROVIDER=none
FINANCIAL_ANALYSIS_PROVIDER=none
```

Pour la production, utiliser PostgreSQL, un SMTP réel et des secrets forts. Voir
`docs/INTEGRATIONS_STATUS.md`.

## 5. Journal des lots

| Lot | Contenu | Tests |
| --- | --- | --- |
| 1 | Audit + suppression de 2 composants non utilisés | build + 36 frontend |
| 2 | Correction classification IA + réponses aux questions | 5 tests dédiés + idempotence |
| 3 | Correction financière traçable + UI | 5 tests |
| 4 | Analyse IA dans le Web | build + tests backend |
| 5 | Résumé hebdomadaire serveur + UI | 2 tests |
| 6 | WhatsApp Cloud + audio + statut | 11 tests |
| 7 | Documentation et statuts | — |
| 8 | E-mail SMTP, vérification, reset, PostgreSQL, navigateur | +12 tests, 329 au total |
| 9 | Finalisation MVP : P0 conversationnels, Rodium dans le chat, identité WhatsApp, audio premier contact | +11 tests, 340 au total ; 36 frontend ; build Vite |
| 10 | Préparation des intégrations : MIME audio Meta, filtre `phone_number_id`, client OpenAI testé, validations production | +16 tests, 356 au total ; 36 frontend ; build Vite |
| 11 | Phase Product Lead : formule d'argent attendu, frais Mobile Money, statut de complétude, bilan hebdomadaire enrichi, annulation traçable, liaison WhatsApp par code | +6 tests, 364 au total ; 36 frontend ; build Vite ; migration 0009 SQLite + PostgreSQL |

## 6. Prochaine priorité

1. Fournir et tester les identifiants Meta, Rodium et transcription (voir la procédure de recette
   dans `docs/INTEGRATIONS_STATUS.md`).
2. Choisir un SMTP externe, vérifier SPF/DKIM et la délivrabilité.
3. Ajouter sauvegardes, TLS, supervision et rate limiting partagé.
4. Tester la concurrence multi-process sur PostgreSQL.
5. Décider si l'inscription doit masquer l'existence d'un e-mail déjà utilisé.
6. Planifier l'envoi hebdomadaire WhatsApp si retenu pour le pilote.
7. Valider la liaison WhatsApp par code et l'annulation depuis le chat avec un vrai numéro Meta.

Le socle local est prêt pour une démonstration supervisée. Les intégrations externes restent
explicitement bloquées jusqu'à réception des identifiants.
