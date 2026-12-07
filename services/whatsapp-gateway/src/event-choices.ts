import { decryptEventResponse } from '@whiskeysockets/baileys';

/**
 * Registre des événements envoyés comme boutons de confirmation.
 *
 * Les types interactifs « business » sont invisibles depuis ce compte
 * personnel, mais les événements WhatsApp (fonction grand public, envoyée
 * par le chemin d'envoi normal) affichent trois boutons de réponse :
 * Participe / Peut-être / Non. Pour une confirmation à 2-3 choix, on les
 * mappe dans l'ordre : 1er bouton → choix 1, bouton du milieu → choix 2
 * (si 3 choix), dernier bouton → dernier choix. La réponse est chiffrée
 * avec le secret du message événement ; on le garde ici pour la déchiffrer.
 */

export type EventChoice = { id: string; title: string };

type RegisteredEvent = {
  encKey: Uint8Array;
  creatorJids: string[];
  choices: EventChoice[];
};

const MAX_EVENTS = 100;
const events = new Map<string, RegisteredEvent>();

export function registerEventChoice(
  eventId: string,
  registration: { encKey: Uint8Array; creatorJids: string[]; choices: EventChoice[] },
): void {
  events.set(eventId, registration);
  while (events.size > MAX_EVENTS) {
    const oldest = events.keys().next().value;
    if (oldest === undefined) break;
    events.delete(oldest);
  }
}

export function hasEventChoice(eventId: string): boolean {
  return events.has(eventId);
}

type EncEventResponse = { encPayload?: Uint8Array | null; encIv?: Uint8Array | null };

const RESPONSE_GOING = 1;
const RESPONSE_NOT_GOING = 2;
const RESPONSE_MAYBE = 3;

/**
 * Transforme une réponse événement chiffrée en identifiant d'action.
 * Essaie les combinaisons créateur/répondant plausibles (PN/LID) jusqu'à
 * ce que le déchiffrement GCM réussisse — jamais de devinette.
 */
export function resolveEventResponse(
  eventId: string,
  enc: EncEventResponse,
  responderJidCandidates: string[],
): EventChoice | null {
  const event = events.get(eventId);
  if (!event || !enc.encPayload || !enc.encIv) return null;
  for (const creatorJid of event.creatorJids) {
    for (const responderJid of responderJidCandidates) {
      if (!creatorJid || !responderJid) continue;
      try {
        const decoded = decryptEventResponse(
          { encPayload: enc.encPayload, encIv: enc.encIv },
          {
            eventCreatorJid: creatorJid,
            eventMsgId: eventId,
            eventEncKey: event.encKey,
            responderJid,
          },
        );
        const response = decoded.response ?? 0;
        if (response === RESPONSE_GOING) return event.choices[0] ?? null;
        if (response === RESPONSE_MAYBE) {
          return event.choices.length >= 3 ? event.choices[1] : null;
        }
        if (response === RESPONSE_NOT_GOING) {
          return event.choices[event.choices.length - 1] ?? null;
        }
        return null;
      } catch {
        // mauvaise combinaison d'identités : on essaie la suivante
      }
    }
  }
  return null;
}
