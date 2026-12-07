import { createHash } from 'node:crypto';
import { decryptPollVote } from '@whiskeysockets/baileys';

/**
 * Registre des sondages envoyés par la gateway comme interface de choix.
 *
 * Les messages interactifs « business » (listes/boutons natifs) sont
 * silencieusement ignorés par les clients WhatsApp récents quand ils
 * viennent d'un compte personnel via Baileys. Les sondages, eux, sont une
 * fonction grand public : ils s'affichent, et le vote du commerçant est
 * déchiffré ici puis traduit en identifiant d'action connu du backend
 * (menu:5, lang:fr, remind:on, confirm:<pending>:confirm…).
 *
 * Le vote est chiffré avec le secret du message de création du sondage
 * (messageSecret) : on le fournit nous-mêmes à l'envoi et on le garde ici
 * avec les voix possibles (hash SHA-256 des intitulés, comme WhatsApp).
 */

export type PollChoice = { id: string; title: string };

type RegisteredPoll = {
  encKey: Uint8Array;
  creatorJids: string[];
  choicesByHash: Map<string, PollChoice>;
};

const MAX_POLLS = 100;
const polls = new Map<string, RegisteredPoll>();

function hashTitle(title: string): string {
  return createHash('sha256').update(Buffer.from(title)).digest('hex');
}

export function registerPoll(
  pollId: string,
  poll: { encKey: Uint8Array; creatorJids: string[]; choices: PollChoice[] },
): void {
  const choicesByHash = new Map<string, PollChoice>();
  for (const choice of poll.choices) {
    const key = hashTitle(choice.title);
    if (!choicesByHash.has(key)) choicesByHash.set(key, choice);
  }
  polls.set(pollId, {
    encKey: poll.encKey,
    creatorJids: poll.creatorJids,
    choicesByHash,
  });
  while (polls.size > MAX_POLLS) {
    const oldest = polls.keys().next().value;
    if (oldest === undefined) break;
    polls.delete(oldest);
  }
}

export function hasPoll(pollId: string): boolean {
  return polls.has(pollId);
}

type PollVote = { encPayload?: Uint8Array | null; encIv?: Uint8Array | null };

/**
 * Transforme un vote chiffré en identifiant d'action backend.
 * Essaie les combinaisons créateur/votant plausibles (PN/LID) jusqu'à ce
 * que le déchiffrement GCM réussisse — l'échec se lève, jamais de devinette.
 */
export function resolvePollVote(
  pollId: string,
  vote: PollVote,
  voterJidCandidates: string[],
): PollChoice | null {
  const poll = polls.get(pollId);
  if (!poll || !vote.encPayload || !vote.encIv) return null;
  for (const creatorJid of poll.creatorJids) {
    for (const voterJid of voterJidCandidates) {
      if (!creatorJid || !voterJid) continue;
      try {
        const decoded = decryptPollVote(
          { encPayload: vote.encPayload, encIv: vote.encIv },
          { pollCreatorJid: creatorJid, pollMsgId: pollId, pollEncKey: poll.encKey, voterJid },
        );
        for (const selected of decoded.selectedOptions ?? []) {
          const asBuffer = Buffer.from(selected as Uint8Array);
          const choice =
            poll.choicesByHash.get(asBuffer.toString('hex')) ??
            poll.choicesByHash.get(asBuffer.toString());
          if (choice) return choice;
        }
        return null;
      } catch {
        // mauvaise combinaison d'identités : on essaie la suivante
      }
    }
  }
  return null;
}

/** Normalise un JID pour le calcul de signature (« 228…:3@s.whatsapp.net » → « 228…@s.whatsapp.net »). */
export function normalizedJid(jid: string | null | undefined): string {
  if (!jid) return '';
  return jid.replace(/:\d+@/, '@');
}

export function uniqueJidCandidates(jids: Array<string | null | undefined>): string[] {
  const seen = new Set<string>();
  for (const jid of jids) {
    const normalized = normalizedJid(jid);
    if (normalized) seen.add(normalized);
  }
  return [...seen];
}
