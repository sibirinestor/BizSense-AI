# Architecture proposée — PWA mobile-first et assistant conversationnel

## Objectif

Préparer, sans l'implémenter maintenant, une PWA React mobile-first réutilisant
le backend existant, avec assistant textuel et vocal.

## Composants réutilisables (déjà disponibles)

- Client API : `src/lib/api.js`, `src/lib/apiClient.js`.
- Proxy Cloudflare : `functions/_lib/apiProxy.js` (same-origin `/api/*`).
- Authentification : routes `/api/auth/*` (migration cookies à prévoir).
- Services transactionnels : ventes, dépenses, crédits, transactions.
- Moteur financier déterministe : backend uniquement (aucune logique financière
  dans l'IA).
- Rapprochement et créances : modules backend existants.
- Assistant conversationnel : `message_processor`, `messaging`, `conversations`.
- AI Gateway : `backend/app/services/ai_gateway/` (RodiumAI, allowlist de modèles).
- Abstraction de transcription : `TRANSCRIPTION_PROVIDER` (rodium/openai/none).

## Parcours cible

1. Saisie textuelle dans l'interface PWA.
2. Capture vocale via l'API MediaRecorder du navigateur.
3. Transcription (STT) via l'AI Gateway.
4. Extraction des informations (vente/dépense/crédit) par le backend.
5. Présentation d'une opération structurée à l'utilisateur.
6. Demande de confirmation explicite.
7. Enregistrement via les services backend existants (aucune écriture sans
   confirmation).
8. Affichage du résultat dans le dashboard.

## Règles invariantes

- L'IA ne jamais enregistrer une opération financière sans validation explicite.
- La voix et le texte utilisent les mêmes règles métier (backend déterministe).
- Aucune réponse du modèle ne peut imposer un montant ou modifier une
  transaction.
- Français d'abord, puis validation réelle des langues locales avant
  commercialisation.

## Étapes futures (hors ce lot)

- Service worker + manifest PWA.
- Capture audio et upload sécurisé.
- Mode hors-ligne partiel (lecture seule).
- Tests E2E du parcours vocal.
- Internationalisation (Mina, Éwé) après validation réelle.
