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
  (body as proto.IMessage).messageContextInfo = proto.MessageContextInfo.create({
    messageSecret: randomBytes(32),
  });
  await socket.relayMessage(jid, body, { messageId });
}

/**
 * Diagnostic boutons (commande « testboutons ») : envoie quatre variantes
 * étiquetées A/B/C/D pour découvrir lesquelles le client du commerçant
 * affiche réellement depuis ce compte personnel. Les identifiants tapés
 * (lang:…, menu:back, remind:status, menu:9) sont de vrais identifiants
 * que le backend sait traiter.
 */
export async function sendButtonTestVariants(socket: WASocket, jid: string): Promise<void> {
  const attempts: Array<() => Promise<void>> = [
    // A — boutons classiques (buttonsMessage hérité).
    () =>
      relayRaw(socket, jid, {
        buttonsMessage: proto.Message.ButtonsMessage.create({
          contentText: 'Test A — boutons classiques. Tape « Français » ou « English ».',
          footerText: 'Test A',
          headerType: proto.Message.ButtonsMessage.HeaderType.TEXT,
          buttons: [
            { id: 'lang:fr', title: 'Français' },
            { id: 'lang:en', title: 'English' },
          ].map((b) =>
            proto.Message.ButtonsMessage.Button.create({
              buttonId: b.id,
              buttonText: { displayText: b.title },
              type: proto.Message.ButtonsMessage.Button.Type.RESPONSE,
            }),
          ),
        }),
      }),
    // B — modèle à boutons (templateMessage hydrated).
    () =>
      relayRaw(socket, jid, {
        templateMessage: proto.Message.TemplateMessage.create({
          hydratedFourRowTemplate: proto.Message.TemplateMessage.HydratedFourRowTemplate.create({
            hydratedTitleText: 'Test B',
            hydratedContentText: 'Test B — boutons modèle. Tape « English » ou « Menu ».',
            hydratedFooterText: 'Test B',
            hydratedButtons: [
              proto.TemplateButton.create({
                index: 0,
                quickReplyButton: proto.TemplateButton.QuickReplyButton.create({
                  displayText: 'English',
                  id: 'lang:en',
                } as never),
              }),
              proto.TemplateButton.create({
                index: 1,
                quickReplyButton: proto.TemplateButton.QuickReplyButton.create({
                  displayText: 'Menu',
                  id: 'menu:back',
                } as never),
              }),
            ],
          } as unknown as proto.Message.TemplateMessage.IHydratedFourRowTemplate),
        }),
      }),
    // C — liste classique (listMessage hérité).
    () =>
      relayRaw(socket, jid, {
        listMessage: proto.Message.ListMessage.create({
          title: 'BizSense AI',
          description: 'Test C — liste classique. Choisis une option ci-dessous.',
          buttonText: 'Voir les options',
          footerText: 'Test C',
          listType: proto.Message.ListMessage.ListType.SINGLE_SELECT,
          sections: [
            {
              title: 'Test C',
              rows: [
                { rowId: 'remind:status', title: 'Rappels', description: 'État des rappels' },
                { rowId: 'menu:9', title: 'Langue', description: 'Choisir la langue' },
              ],
            },
          ],
        }),
      }),
    // D — événement avec boutons de réponse (fonction grand public).
    async () => {
      await socket.sendMessage(jid, {
        event: {
          name: 'Test D — événement',
          description: 'Tape une des réponses ci-dessous pour tester les boutons événement.',
          startDate: new Date(Date.now() + 3_600_000),
          endDate: new Date(Date.now() + 7_200_000),
        },
      });
    },
    // E — bouton lien natif (cta_url), forme la plus répandue des bots Baileys.
    () =>
      relayRaw(socket, jid, {
        interactiveMessage: proto.Message.InteractiveMessage.create({
          header: proto.Message.InteractiveMessage.Header.create({
            title: 'BizSense AI',
            hasMediaAttachment: false,
          }),
          body: proto.Message.InteractiveMessage.Body.create({
            text: 'Test E — bouton lien. Tape pour ouvrir le site.',
          }),
          footer: proto.Message.InteractiveMessage.Footer.create({ text: 'Test E' }),
          nativeFlowMessage: proto.Message.InteractiveMessage.NativeFlowMessage.create({
            buttons: [
              proto.Message.InteractiveMessage.NativeFlowMessage.NativeFlowButton.create({
                name: 'cta_url',
                buttonParamsJson: JSON.stringify({
                  display_text: 'Ouvrir le site BizSense',
                  url: 'https://bizsense-ai.pages.dev',
                }),
              }),
            ],
          }),
        }),
      }),
    // F — interactif enveloppé dans un modèle (façon WhatsApp Business Web).
    () =>
      relayRaw(socket, jid, {
        templateMessage: proto.Message.TemplateMessage.create({
          interactiveMessageTemplate: proto.Message.InteractiveMessage.create({
            header: proto.Message.InteractiveMessage.Header.create({
              title: 'BizSense AI',
              hasMediaAttachment: false,
            }),
            body: proto.Message.InteractiveMessage.Body.create({
              text: 'Test F — modèle interactif. Tape « Français ».',
            }),
            footer: proto.Message.InteractiveMessage.Footer.create({ text: 'Test F' }),
            nativeFlowMessage: proto.Message.InteractiveMessage.NativeFlowMessage.create({
              buttons: [
                proto.Message.InteractiveMessage.NativeFlowMessage.NativeFlowButton.create({
                  name: 'quick_reply',
                  buttonParamsJson: JSON.stringify({ display_text: 'Français', id: 'lang:fr' }),
                }),
              ],
            }),
          }),
        }),
      }),
    // G — boutons natifs SANS en-tête (forme minimale).
    () =>
      relayRaw(socket, jid, {
        interactiveMessage: proto.Message.InteractiveMessage.create({
          body: proto.Message.InteractiveMessage.Body.create({
            text: 'Test G — boutons sans en-tête. Tape « English ».',
          }),
          footer: proto.Message.InteractiveMessage.Footer.create({ text: 'Test G' }),
          nativeFlowMessage: proto.Message.InteractiveMessage.NativeFlowMessage.create({
            buttons: [
              proto.Message.InteractiveMessage.NativeFlowMessage.NativeFlowButton.create({
                name: 'quick_reply',
                buttonParamsJson: JSON.stringify({ display_text: 'English', id: 'lang:en' }),
              }),
            ],
          }),
        }),
      }),
    // H — boutons natifs via l'envoi NORMAL de Baileys (forward d'un message
    // pré-construit : même tuyau que le texte/le sondage, qui s'affichent).
    async () => {
      const fake = {
        key: {
          remoteJid: jid,
          id: generateMessageIDV2(socket.user?.id ?? ''),
          fromMe: true,
        },
        message: {
          interactiveMessage: proto.Message.InteractiveMessage.create({
            header: proto.Message.InteractiveMessage.Header.create({
              title: 'BizSense AI',
              hasMediaAttachment: false,
            }),
            body: proto.Message.InteractiveMessage.Body.create({
              text: 'Test H — boutons natifs, envoi normal. Tape « Français » ou « English ».',
            }),
            footer: proto.Message.InteractiveMessage.Footer.create({ text: 'Test H' }),
            nativeFlowMessage: proto.Message.InteractiveMessage.NativeFlowMessage.create({
              buttons: [
                proto.Message.InteractiveMessage.NativeFlowMessage.NativeFlowButton.create({
                  name: 'quick_reply',
                  buttonParamsJson: JSON.stringify({ display_text: 'Français', id: 'lang:fr' }),
                }),
                proto.Message.InteractiveMessage.NativeFlowMessage.NativeFlowButton.create({
                  name: 'quick_reply',
                  buttonParamsJson: JSON.stringify({ display_text: 'English', id: 'lang:en' }),
                }),
              ],
            }),
          }),
        },
        messageTimestamp: Math.floor(Date.now() / 1000),
      } as never;
      await socket.sendMessage(jid, { forward: fake } as never);
    },
    // I — boutons classiques via l'envoi NORMAL (forward, même tuyau).
    async () => {
      const fake = {
        key: {
          remoteJid: jid,
          id: generateMessageIDV2(socket.user?.id ?? ''),
          fromMe: true,
        },
        message: {
          buttonsMessage: proto.Message.ButtonsMessage.create({
            contentText: 'Test I — boutons classiques, envoi normal. Tape « Français ».',
            footerText: 'Test I',
            headerType: proto.Message.ButtonsMessage.HeaderType.TEXT,
            buttons: [
              proto.Message.ButtonsMessage.Button.create({
                buttonId: 'lang:fr',
                buttonText: { displayText: 'Français' },
                type: proto.Message.ButtonsMessage.Button.Type.RESPONSE,
              }),
              proto.Message.ButtonsMessage.Button.create({
                buttonId: 'lang:en',
                buttonText: { displayText: 'English' },
                type: proto.Message.ButtonsMessage.Button.Type.RESPONSE,
              }),
            ],
          }),
        },
        messageTimestamp: Math.floor(Date.now() / 1000),
      } as never;
      await socket.sendMessage(jid, { forward: fake } as never);
    },
  ];

  for (const attempt of attempts) {
    try {
      await attempt();
    } catch (error) {
      console.error('WhatsApp button test variant failed', error instanceof Error ? error.name : 'unknown');
    }
  }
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

  // Boutons/listes natifs WhatsApp (compte professionnel) : quick_reply pour
  // les confirmations, liste déroulante pour les choix longs. Le sondage et
  // la carte événement envoyés pendant la transition sur compte personnel
  // sont retirés — les votes/réponses sur les ANCIENNES bulles restent lus
  // par le handler (poll-votes/event-choices), sans nouvel envoi.
  const footer = safeString(interactive.footer ?? '', 60);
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
