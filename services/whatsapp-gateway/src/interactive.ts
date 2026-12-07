import { randomBytes } from 'node:crypto';
import { generateMessageIDV2, generateWAMessageFromContent, proto, type WASocket } from '@whiskeysockets/baileys';
import type { GatewayReply } from './backend-client.js';

function safeString(value: unknown, max: number): string {
  return typeof value === 'string' ? value.slice(0, max) : '';
}

async function relayRaw(socket: WASocket, jid: string, message: proto.IMessage): Promise<void> {
  const messageId = generateMessageIDV2(socket.user?.id ?? '');
  const full = generateWAMessageFromContent(jid, message, { messageId, userJid: socket.user?.id ?? '' });
  const body = full.message ?? {};
  // Les messages générés par Baileys portent toujours un messageSecret ; sans
  // lui, les clients WhatsApp récents ignorent silencieusement nos messages
  // interactifs (le serveur les accepte, rien ne s'affiche côté commerçant).
  (body as proto.IMessage).messageContextInfo = proto.MessageContextInfo.create({
    messageSecret: randomBytes(32),
  });
  await socket.relayMessage(jid, body, { messageId });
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

  // Texte complet d'abord : les clients WhatsApp récents ignorent les types
  // hérités (listMessage/buttonsMessage) envoyés par un compte personnel —
  // le commerçant ne voyait alors aucun menu. Le texte (menu numéroté,
  // aperçu avec 1/2/3) garantit une réponse visible ; l'interactif moderne
  // (nativeFlow) s'ajoute ensuite pour ceux qui peuvent taper les boutons.
  await sendTextFallback();

  try {
    const nativeFlow = (specs: Array<{ name: string; params: Record<string, unknown> }>) =>
      proto.Message.InteractiveMessage.NativeFlowMessage.create({
        buttons: specs.map(({ name, params }) =>
          proto.Message.InteractiveMessage.NativeFlowMessage.NativeFlowButton.create({
            name,
            buttonParamsJson: JSON.stringify(params),
          }),
        ),
      });
    const withNativeFlow = (nfm: proto.Message.InteractiveMessage.INativeFlowMessage) =>
      proto.Message.InteractiveMessage.create({
        body: proto.Message.InteractiveMessage.Body.create({ text: body }),
        ...(footer
          ? { footer: proto.Message.InteractiveMessage.Footer.create({ text: footer }) }
          : {}),
        header: proto.Message.InteractiveMessage.Header.create({
          title: header || 'BizSense AI',
          hasMediaAttachment: false,
        }),
        nativeFlowMessage: nfm,
      });

    if (buttons.length > 0) {
      await relayRaw(socket, jid, {
        interactiveMessage: withNativeFlow(
          nativeFlow(
            buttons.map((b) => ({
              name: 'quick_reply',
              params: { display_text: b.title, id: b.id },
            })),
          ),
        ),
      });
      return;
    }

    if (sections.length > 0) {
      await relayRaw(socket, jid, {
        interactiveMessage: withNativeFlow(
          nativeFlow([
            {
              name: 'list_message',
              params: {
                title: safeString(interactive.list_button || 'Voir les options', 20),
                sections,
              },
            },
          ]),
        ),
      });
    }
    // Sans boutons ni sections : le texte complet ci-dessus suffit.
  } catch (error) {
    // L'interactif a échoué mais le texte complet est déjà parti : aucun
    // contenu supplémentaire à renvoyer, juste tracer l'échec (sans données).
    console.error('WhatsApp interactive send failed after text fallback', error instanceof Error ? error.name : 'unknown');
  }
}
