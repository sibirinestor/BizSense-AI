import { randomBytes } from 'node:crypto';
import type { WASocket } from '@whiskeysockets/baileys';
import type { GatewayReply } from './backend-client.js';
import { registerPoll, uniqueJidCandidates, type PollChoice } from './poll-votes.js';

function safeString(value: unknown, max: number): string {
  return typeof value === 'string' ? value.slice(0, max) : '';
}

function creatorJidCandidates(socket: WASocket): string[] {
  const user = socket.user as { id?: string; lid?: string } | undefined;
  return uniqueJidCandidates([user?.id, user?.lid]);
}

export async function sendBaileysReply(socket: WASocket, jid: string, reply: GatewayReply): Promise<void> {
  const fallback = safeString(reply.fallback_text || reply.body, 4000);

  async function sendTextFallback(): Promise<void> {
    try {
      await socket.sendMessage(jid, { text: fallback || 'BizSense AI' });
    } catch (error) {
      // Ne jamais logger contenu, numéro, JID, token ou session.
      console.error('WhatsApp text send failed', error instanceof Error ? error.name : 'unknown');
    }
  }

  if (reply.kind !== 'interactive') {
    try {
      await socket.sendMessage(jid, { text: safeString(reply.body, 4000) || fallback });
    } catch (error) {
      console.error('WhatsApp text send failed', error instanceof Error ? error.name : 'unknown');
    }
    return;
  }

  const interactive = reply.interactive ?? {};
  const buttons = (interactive.buttons ?? [])
    .map((b) => ({ id: safeString(b.id, 256), title: safeString(b.title, 20) }))
    .filter((b) => b.id && b.title)
    .slice(0, 3);
  const sections = (interactive.sections ?? [])
    .map((section) => ({
      title: safeString(section.title, 24),
      rows: (section.rows ?? [])
        .map((row) => ({
          id: safeString(row.id, 200),
          title: safeString(row.title, 24),
          description: safeString(row.description ?? '', 72),
        }))
        .filter((row) => row.id && row.title)
        .slice(0, 10),
    }))
    .filter((section) => section.rows.length > 0)
    .slice(0, 10);
  const header = safeString(interactive.header ?? '', 60);
  const body = safeString(reply.body, 1024) || fallback;

  // Texte complet d'abord : toujours visible, jamais de silence.
  await sendTextFallback();

  // Choix interactif via un sondage WhatsApp (fonction grand public, envoyée
  // par le chemin d'envoi normal) : les types interactifs « business »
  // (listes/boutons natifs, hérités ou modernes) sont acceptés par le
  // serveur mais jamais affichés quand ils viennent de ce compte personnel.
  const rawChoices: PollChoice[] =
    buttons.length > 0
      ? buttons
      : sections.flatMap((section) => section.rows.map((row) => ({ id: row.id, title: row.title })));
  const seenTitles = new Set<string>();
  const choices = rawChoices
    .filter((choice) => {
      if (seenTitles.has(choice.title)) return false;
      seenTitles.add(choice.title);
      return true;
    })
    .slice(0, 12);
  if (choices.length < 2) return;

  const firstLine = body.split('\n')[0]?.trim() ?? '';
  const question = safeString(header && header !== 'BizSense AI' ? header : firstLine || body, 120);
  const encKey = randomBytes(32);
  try {
    const sent = await socket.sendMessage(jid, {
      poll: {
        name: question,
        values: choices.map((choice) => choice.title),
        selectableCount: 1,
        messageSecret: encKey,
      },
    });
    const pollId = sent?.key?.id;
    if (pollId) {
      const sentSecret = sent?.message?.messageContextInfo?.messageSecret;
      registerPoll(pollId, {
        encKey: sentSecret ?? encKey,
        creatorJids: creatorJidCandidates(socket),
        choices,
      });
    }
  } catch (error) {
    // Le sondage a échoué mais le texte complet est déjà parti : simple trace.
    console.error('WhatsApp poll send failed after text fallback', error instanceof Error ? error.name : 'unknown');
  }
}
