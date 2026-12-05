import { generateMessageIDV2, generateWAMessageFromContent, proto, type WASocket } from '@whiskeysockets/baileys';
import type { GatewayReply } from './backend-client.js';

function safeString(value: unknown, max: number): string {
  return typeof value === 'string' ? value.slice(0, max) : '';
}

async function relayRaw(socket: WASocket, jid: string, message: proto.IMessage): Promise<void> {
  const messageId = generateMessageIDV2(socket.user?.id ?? '');
  const full = generateWAMessageFromContent(jid, message, { messageId, userJid: socket.user?.id ?? '' });
  await socket.relayMessage(jid, full.message ?? {}, { messageId });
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
  const footer = safeString(interactive.footer ?? '', 60);
  const header = safeString(interactive.header ?? '', 60);
  const body = safeString(reply.body, 1024) || fallback;

  try {
    if (buttons.length > 0) {
      await relayRaw(socket, jid, {
        buttonsMessage: proto.Message.ButtonsMessage.create({
          contentText: body,
          text: body,
          footerText: footer || undefined,
          buttons: buttons.map((b: { id: string; title: string }) => proto.Message.ButtonsMessage.Button.create({
            buttonId: b.id,
            buttonText: { displayText: b.title },
            type: proto.Message.ButtonsMessage.Button.Type.RESPONSE,
          })),
          headerType: proto.Message.ButtonsMessage.HeaderType.TEXT,
        }),
      });
      return;
    }

    if (sections.length > 0) {
      await relayRaw(socket, jid, {
        listMessage: proto.Message.ListMessage.create({
          title: header || 'BizSense AI',
          description: body,
          buttonText: safeString(interactive.list_button || 'Voir les options', 20),
          footerText: footer || undefined,
          listType: proto.Message.ListMessage.ListType.SINGLE_SELECT,
          sections,
        }),
      });
      return;
    }

    await sendTextFallback();
  } catch (error) {
    // Interactif indisponible: on renvoie quand même tout en texte.
    console.error('WhatsApp interactive send failed; falling back to text', error instanceof Error ? error.name : 'unknown');
    await sendTextFallback();
  }
}
