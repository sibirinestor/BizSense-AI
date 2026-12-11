# Modes de l'interface web

L'application marchande propose deux modes : **Classique** et **Vocal**. Le
mode ne change que l'écran affiché. Il ne modifie ni le commerce, ni la
session, ni les permissions, et n'est jamais transmis au backend.

Le mode texte séparé (`/assistant-texte`) a été retiré. La page **Assistant
WhatsApp** (`/whatsapp`) reste disponible dans le mode Classique : elle appelle
le même moteur conversationnel que WhatsApp via
`POST /api/assistant/text/turn` (canal `web_text`).

## 1. Classique

- Routes : `/`, `/transactions`, `/catalogue`, `/credits`,
  `/rapprochement`, `/analyses`, `/rapports`, `/whatsapp`, `/parametres`.
- Tableau de bord, formulaires, listes et back-office.
- Saisie et consultation détaillées ; aucune synthèse vocale.

## 2. Vocal

- Route : `/assistant`.
- Conversation audio avec l'assistant, aperçu de l'opération détectée,
  confirmation ou annulation, historique.
- La page reste un conteneur d'état. L'affichage est découpé dans
  `src/components/voice/`, les helpers purs dans `src/lib/voiceFormat.js` et
  `src/lib/voiceSession.js`, la lecture dans `src/lib/useSpeechPlayback.js`.

### 2.1 Bascule entre les modes

`src/components/ModeSwitch.jsx` et `src/lib/interfaceMode.js` :

- « Classique » ramène à la dernière page classique consultée
  (`bizsense.classic-path.v1`) ou à `/` ;
- « Vocal » ouvre `/assistant` ;
- le mode préféré est mémorisé par appareil
  (`bizsense.interface-mode.v1`) ; au premier lancement, le mode vocal est
  proposé ;
- un rechargement de page retrouve le bon écran sans préférence serveur.

Aucune déconnexion ni requête métier n'est déclenchée par la bascule.

### 2.2 Parcours d'un tour vocal

```text
clic sur le microphone
  → autorisation micro (HTTPS obligatoire)
  → enregistrement (arrêt au silence, manuel, ou après 25 s)
  → POST /api/assistant/voice/turn (multipart audio + Idempotency-Key)
  → transcription serveur (TRANSCRIPTION_PROVIDER)
  → process_inbound_message()  (pipeline commun)
  → réponse texte + éventuel aperçu à confirmer
  → lecture par la synthèse du navigateur (si activée)
```

Points importants :

- **Aucune écriture métier dans la page** : les confirmations passent par
  `assistantApi.confirmPending` / `cancelPending`, donc par le service de
  confirmation du backend.
- **Idempotence** : chaque tour porte une clé `voice-<uuid>` ; un rejeu ne crée
  pas de doublon. Un tour déjà en cours renvoie `409 turn_in_progress`.
- **Audio en mémoire** : le fichier n'est ni écrit sur disque ni journalisé.
- **Limites backend** : 10 Mo, 300 s, formats `ogg`, `mp3`, `m4a`, `wav`,
  `webm` (variables `TRANSCRIPTION_MAX_BYTES`,
  `TRANSCRIPTION_MAX_DURATION_SECONDS`, `TRANSCRIPTION_ALLOWED_MIME_TYPES`).
  Le frontend s'arrête à 25 s et refuse au-delà de 9,5 Mo avant l'envoi.
- **Transcription** : avec `TRANSCRIPTION_PROVIDER=none`, la route répond
  `503` explicitement. En développement, `simulated` permet de tester le flux
  sans service externe.
- **Confirmation** : l'aperçu affiche le payload ; « Confirmer » ou « Annuler »
  appelle les routes `pending-confirmations`. Un aperçu expiré est refusé et
  expliqué.
- **Historique** : les conversations `web_voice` sont listées et relues via
  `/api/conversations`.

### 2.3 Lecture vocale des réponses (TTS navigateur)

La lecture utilise `window.speechSynthesis` avec une voix française si elle est
disponible. Aucun texte n'est envoyé à un service externe. La préférence
« voix activée / coupée » est stockée sur l'appareil
(`bizsense.voice.speak`), activée par défaut.

Si l'appareil n'a aucune voix, l'interface le signale et le texte reste la
vérité. La lecture est interrompue avant chaque nouvelle capture ; couper la
voix annule aussi une reprise d'écoute programmée. Détails :
[TTS.md](TTS.md).

### 2.4 Reprise automatique de l'écoute

Après une réponse de l'assistant, l'application peut rouvrir le microphone pour
enchaîner la conversation. Si aucune parole n'est détectée dans la fenêtre
prévue, le micro est refermé et rien n'est envoyé. La reprise est désactivée
quand la voix est coupée ou pendant une opération en cours.

## 3. Compatibilité navigateur

La capture audio exige :

- un contexte sécurisé (HTTPS ou `localhost`) ;
- `navigator.mediaDevices.getUserMedia` ;
- `MediaRecorder`.

En cas d'incompatibilité, un message explicite est affiché et l'application
reste utilisable en mode Classique. La détection est faite par
`src/lib/voiceSupport.js` sans demander la permission.

## 4. Dépannage

| Symptôme | Cause probable | Action |
|---|---|---|
| « microphone bloqué » | page en HTTP ou permission refusée | servir en HTTPS/`localhost`, autoriser le micro |
| « enregistrement non disponible » | `MediaRecorder` absent | utiliser un navigateur récent |
| réponse `503` | `TRANSCRIPTION_PROVIDER=none` ou non configuré | configurer le provider STT |
| `415` | format audio non accepté | vérifier `TRANSCRIPTION_ALLOWED_MIME_TYPES` |
| `413` | audio trop volumineux | raccourcir le message |
| `409 turn_in_progress` | tour déjà en cours | patienter, ne pas renvoyer |
| voix muette | aucune voix système / interaction requise | activer une voix française, toucher l'écran puis relancer |
| aperçu absent | opération incomplète ou clarification | répondre à la question de l'assistant |

## 5. Ce qu'il ne faut pas faire

- Ajouter une page « mode texte » : ce mode a été volontairement supprimé.
- Écrire une opération financière depuis `VoiceAssistant.jsx` : passer par les
  routes de confirmation.
- Envoyer le texte de l'assistant à un service TTS depuis le mode vocal web :
  la lecture web est locale au navigateur.
- Stocker un audio ou une transcription dans le navigateur au-delà du tour en
  cours.
