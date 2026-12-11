# Synthèse vocale (TTS)

BizSense utilise deux mécanismes TTS **indépendants** :

| Mécanisme | Où | Fournisseur | Configuré par |
|---|---|---|---|
| Voix du mode vocal web | navigateur du commerçant | `speechSynthesis` local | aucune clé |
| Note vocale WhatsApp | serveur (Meta Cloud) | OpenAI/Rodium ou ElevenLabs | variables `TTS_*` / `ELEVENLABS_*` |

Le mode vocal web n'appelle **jamais** le TTS serveur. Le TTS serveur ne lit
jamais le texte du mode web : il ne produit un audio qu'après un message vocal
entrant sur WhatsApp Cloud.

## 1. Voix du mode vocal web (navigateur)

### Fonctionnement

- `src/lib/speech.js` utilise `window.speechSynthesis` et
  `SpeechSynthesisUtterance`.
- Une voix française est choisie si elle existe (`fr-FR` ou proche) ; sinon la
  voix par défaut du navigateur est utilisée.
- `src/lib/useSpeechPlayback.js` gère l'activation, l'interruption et la
  reprise d'écoute après lecture.
- Le texte est nettoyé et borné par `prepareSpeechText()` ; le texte affiché
  reste intégral.
- La préférence « voix activée / coupée » est stockée localement
  (`bizsense.voice.speak`), activée par défaut.

### Confidentialité

Aucun texte n'est envoyé à un service externe : la synthèse est faite par le
système d'exploitation ou le navigateur. Selon le navigateur et la voix
installée, le fournisseur de la voix peut être local ou lié au système ; aucune
donnée BizSense n'est transmise par le backend.

### Limites connues

- Chrome charge les voix de façon asynchrone : `voiceschanged` est écouté, avec
  une nouvelle vérification après un court délai.
- Certains navigateurs mobiles exigent un geste utilisateur avant de parler :
  `prime()` déclenche une utterance silencieuse au premier clic.
- Si l'appareil n'a aucune voix, l'interface le signale (`ttsUnavailable`) ; le
  texte reste la vérité.
- La qualité et l'accent dépendent des voix installées sur l'appareil. Aucun
  accent ouest-africain n'est garanti côté navigateur.

### Dépannage

| Symptôme | Action |
|---|---|
| aucune voix | installer une voix française dans le système, redémarrer le navigateur |
| voix coupée | réactiver le bouton voix dans le mode vocal |
| lecture qui ne démarre pas | toucher l'écran (geste utilisateur), vérifier que l'onglet n'est pas muet |
| lecture interrompue | normal : chaque nouvelle capture coupe la lecture précédente |

## 2. TTS serveur (notes vocales WhatsApp)

### Portée

Après un **message vocal entrant** via Meta WhatsApp Cloud, le webhook envoie
d'abord la réponse texte, puis tente une note vocale complémentaire synthétisée
depuis la dernière réponse texte. C'est un complément *best-effort* :

- si le TTS n'est pas configuré, rien n'est envoyé ;
- si le provider échoue (réseau, quota, format), l'échec est silencieux ;
- la réponse texte déjà envoyée reste la seule vérité ;
- aucun doublon contradictoire n'est produit.

La gateway Baileys ne est pas concernée par ce TTS serveur.

### Fournisseurs

`TTS_PROVIDER` accepte :

| Valeur | Comportement |
|---|---|
| `none` (défaut) | aucun audio généré |
| `openai` | `POST {TTS_BASE_URL}/audio/speech`, format `opus` par défaut |
| `rodium` | même contrat compatible OpenAI, via la configuration Rodium |
| `elevenlabs` | `POST /v1/text-to-speech/{voice_id}` |

#### OpenAI / Rodium

- `TTS_API_KEY` (ou `TRANSCRIPTION_API_KEY` en repli pour OpenAI, clé Rodium
  pour Rodium).
- Modèle instructable recommandé : `gpt-4o-mini-tts`. Les instructions
  d'accent ne sont envoyées qu'aux modèles contenant `gpt-4o`.
- `TTS_INSTRUCTIONS` : laisser vide pour utiliser le texte par défaut
  (français clair, accent ouest-africain naturel, ton chaleureux).
- `TTS_OUTPUT_FORMAT=opus` pour une note vocale WhatsApp.
- `TTS_MAX_CHARS` borne le texte lu (1200 par défaut) ; la coupe se fait de
  préférence à une fin de phrase.

#### ElevenLabs

- Le TTS est activé si `ELEVENLABS_API_KEY` **et** une voix sont présents.
- Voix : `ELEVENLABS_VOICE_ID` ; repli `TTS_VOICE` sauf valeur OpenAI `alloy`.
- `ELEVENLABS_MODEL_ID` : `eleven_multilingual_v2` par défaut.
- `ELEVENLABS_OUTPUT_FORMAT` : `opus_48000_128` par défaut.
- Réglages optionnels : `ELEVENLABS_STABILITY`,
  `ELEVENLABS_SIMILARITY_BOOST`, `ELEVENLABS_STYLE`, `ELEVENLABS_SPEED`.
- Aucune voix de la Voice Library n'est présumée disponible sur le palier
  gratuit. L'opérateur doit choisir une voix accessible par l'API de son compte
  et l'auditionner pour l'accent français visé.
- Le palier gratuit inclut un quota de caractères (10 000 sur Multilingual v2,
  20 000 sur les modèles Turbo au moment de la vérification) : surveiller le
  quota avant d'activer en production.

### Variables

Voir la section TTS de `backend/.env.example` et
[ENVIRONMENT_VARIABLES.md](ENVIRONMENT_VARIABLES.md). Variables principales :

```dotenv
TTS_PROVIDER=none                 # none | openai | rodium | elevenlabs
TTS_API_KEY=
TTS_BASE_URL=https://api.openai.com/v1
TTS_OUTPUT_FORMAT=opus
TTS_MODEL=gpt-4o-mini-tts
TTS_VOICE=alloy
TTS_INSTRUCTIONS=
TTS_MAX_CHARS=1200
TTS_TIMEOUT_SECONDS=60

ELEVENLABS_API_KEY=
ELEVENLABS_BASE_URL=https://api.elevenlabs.io
ELEVENLABS_VOICE_ID=
ELEVENLABS_MODEL_ID=eleven_multilingual_v2
ELEVENLABS_OUTPUT_FORMAT=opus_48000_128
ELEVENLABS_STABILITY=
ELEVENLABS_SIMILARITY_BOOST=
ELEVENLABS_STYLE=
ELEVENLABS_SPEED=
```

### Activation et vérification

1. Renseigner les variables dans l'environnement du service **backend**
   (jamais dans le frontend, jamais dans un fichier versionné).
2. Redémarrer le service.
3. Envoyer un message vocal réel sur le WhatsApp Cloud configuré.
4. Vérifier que la réponse texte arrive, puis la note vocale.
5. En cas d'absence d'audio : vérifier les logs backend (échec silencieux côté
   utilisateur), le quota du fournisseur, l'ID de voix et le format de sortie.

### Tests

```bash
cd backend
.venv/bin/pytest -q app/tests/test_tts.py
```

Les tests utilisent un transport HTTP simulé : aucune clé réelle, aucun appel
réseau, aucun audio réel. Ils couvrent le contrat OpenAI, l'absence
d'instructions sur les modèles non `gpt-4o`, les erreurs HTTP, le repli
silencieux, le bornage du texte et le contrat ElevenLabs.

## 3. Règles de sécurité

- Ne jamais exposer une clé TTS dans le bundle frontend, un log, une capture ou
  la documentation.
- Ne jamais journaliser le texte envoyé au fournisseur ni l'audio.
- Révoquer et régénérer une clé après toute exposition accidentelle.
- Le TTS serveur reste **optionnel** : son absence ne doit jamais bloquer une
  réponse texte ni une opération financière.
