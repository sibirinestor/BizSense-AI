import { randomBytes } from 'node:crypto';
import {
  generateMessageIDV2,
  generateWAMessageFromContent,
  getBizNodeForMessage,
  proto,
  type WASocket,
} from '@whiskeysockets/baileys';
import type { GatewayReply } from './backend-client.js';
import { renderDiagnostic, safeErrorName } from './render-diagnostic.js';

function safeString(value: unknown, max: number): string {
  return typeof value === 'string' ? value.slice(0, max) : '';
}

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === 'object' && value !== null ? value as Record<string, unknown> : {};
}

function count(value: unknown): number {
  return Array.isArray(value) ? value.length : 0;
}

function renderedResultDiagnostic(result: unknown, renderType: string) {
  const root = asRecord(result);
  const message = asRecord(root.message);
  const interactiveMessage = asRecord(message.interactiveMessage);
  const nativeFlowMessage = asRecord(interactiveMessage.nativeFlowMessage);
  const nativeFlowButtons = Array.isArray(nativeFlowMessage.buttons) ? nativeFlowMessage.buttons : [];
  const listMessage = asRecord(message.listMessage);
  const listSections = Array.isArray(listMessage.sections) ? listMessage.sections : [];
  const listRows = listSections.reduce(
    (total, section) => total + count(asRecord(section).rows),
    0,
  );
  const messageContextInfo = asRecord(message.messageContextInfo);
  const messageSecret = messageContextInfo.messageSecret as { length?: unknown } | undefined;
  const messageSecretLength = typeof messageSecret?.length === 'number' ? messageSecret.length : 0;

  let nativeFlowButtonParamsJsonValid = nativeFlowButtons.length === 0;
  let nativeFlowButtonIdsPresent = nativeFlowButtons.length === 0;
  let nativeFlowButtonDisplayTextPresent = nativeFlowButtons.length === 0;
  if (nativeFlowButtons.length > 0) {
    const parsed = nativeFlowButtons.map((button) => {
      try {
        return JSON.parse(safeString(asRecord(button).buttonParamsJson, 4_000)) as unknown;
      } catch {
        return null;
      }
    });
    nativeFlowButtonParamsJsonValid = parsed.every((params) => params !== null);
    nativeFlowButtonIdsPresent = parsed.every((params) => Boolean(safeString(asRecord(params).id, 256)));
    nativeFlowButtonDisplayTextPresent = parsed.every((params) => Boolean(safeString(asRecord(params).display_text, 20)));
  }

  let bizNode: ReturnType<typeof getBizNodeForMessage>;
  try {
    bizNode = Object.keys(message).length > 0
      ? getBizNodeForMessage(message as proto.IMessage)
      : undefined;
  } catch {
    bizNode = undefined;
  }
  const bizContent = Array.isArray(bizNode?.content) ? bizNode.content : [];
  const bizChild = asRecord(bizContent[0]);
  const bizChildAttrs = asRecord(bizChild.attrs);
  const bizChildContent = Array.isArray(bizChild.content) ? bizChild.content : [];
  const bizChildContentNodes = bizChildContent.map((node) => asRecord(node));
  const nativeFlowNode = bizChildContentNodes.find((node) => node.tag === 'native_flow');
  const bizChildTag = safeString(bizChild.tag, 32);
  const bizType = safeString(bizChildAttrs.type, 32);
  const bizVersion = safeString(bizChildAttrs.v, 32);
  const bizFlowName = safeString(asRecord(nativeFlowNode).attrs && asRecord(asRecord(nativeFlowNode).attrs).name, 32)
    || safeString(bizChildAttrs.name, 32);

  return {
    sendMessageAccepted: true,
    resultPresent: result !== undefined && result !== null,
    resultHasMessage: Object.keys(message).length > 0,
    resultHasInteractiveMessage: Object.keys(interactiveMessage).length > 0,
    resultHasListMessage: Object.keys(listMessage).length > 0,
    nativeFlowButtonCount: nativeFlowButtons.length,
    nativeFlowButtonParamsJsonValid,
    nativeFlowButtonIdsPresent,
    nativeFlowButtonDisplayTextPresent,
    listSectionsCount: listSections.length,
    listRowsCount: listRows,
    messageSecretPresent: messageSecretLength > 0,
    messageSecretLength,
    messageVersion: typeof nativeFlowMessage.messageVersion === 'number' ? nativeFlowMessage.messageVersion : 0,
    bizPresent: Boolean(bizNode),
    bizChildTag,
    bizType,
    bizVersion,
    bizFlowName,
    renderType,
  };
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
      console.error('WhatsApp button test variant failed', safeErrorName(error));
    }
  }
}

export async function sendBaileysReply(socket: WASocket, jid: string, reply: GatewayReply): Promise<void> {
  const fallback = safeString(reply.fallback_text || reply.body, 4000);

  async function sendTextFallback(): Promise<void> {
    renderDiagnostic('text_send_called', {
      scope: 'interactive_fallback',
      sendMessageCalled: true,
      bodyLength: (fallback || 'BizSense AI').length,
    });
    try {
      const result = await socket.sendMessage(jid, { text: fallback || 'BizSense AI' });
      renderDiagnostic('text_send_accepted', {
        scope: 'interactive_fallback',
        sendMessageAccepted: true,
        resultPresent: result !== undefined && result !== null,
      });
    } catch (error) {
      renderDiagnostic('text_send_failed', {
        scope: 'interactive_fallback',
        sendMessageFailed: true,
        errorName: safeErrorName(error),
      });
      // Ne jamais logger contenu, numéro, JID, token ou session.
      console.error('WhatsApp text send failed', safeErrorName(error));
    }
  }

  if (reply.kind !== 'interactive') {
    renderDiagnostic('reply_received', {
      kind: 'text',
      sendMessageCalled: true,
      bodyLength: (safeString(reply.body, 4000) || fallback).length,
    });
    try {
      const result = await socket.sendMessage(jid, { text: safeString(reply.body, 4000) || fallback });
      renderDiagnostic('text_send_accepted', { scope: 'text', sendMessageAccepted: true, resultPresent: result !== undefined && result !== null });
    } catch (error) {
      renderDiagnostic('text_send_failed', { scope: 'text', sendMessageFailed: true, errorName: safeErrorName(error) });
      console.error('WhatsApp text send failed', safeErrorName(error));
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
        .map((row) => {
          const description = safeString(row.description ?? '', 72);
          return {
            id: safeString(row.id, 200),
            title: safeString(row.title, 24),
            ...(description ? { description } : {}),
          };
        })
        .filter((row) => row.id && row.title)
        .slice(0, 10),
    }))
    .filter((section) => section.rows.length > 0)
    .slice(0, 10);
  const header = safeString(interactive.header ?? '', 60);
  const body = safeString(reply.body, 1024) || fallback;
  const renderedRows = sections.reduce((total, section) => total + section.rows.length, 0);
  const rawSections = Array.isArray(interactive.sections) ? interactive.sections : [];
  const rawRows = rawSections.reduce(
    (total, section) => total + (Array.isArray(section?.rows) ? section.rows.length : 0),
    0,
  );
  const renderType = buttons.length > 0 ? 'native_quick_reply' : sections.length > 0 ? 'list' : 'text_fallback_only';
  renderDiagnostic('reply_received', {
    kind: 'interactive',
    renderType,
    buttons: buttons.length,
    buttonsRaw: Array.isArray(interactive.buttons) ? interactive.buttons.length : 0,
    buttonsRendered: buttons.length,
    sections: sections.length,
    sectionsRaw: rawSections.length,
    sectionsRendered: sections.length,
    rows: renderedRows,
    rowsRaw: rawRows,
    rowsRendered: renderedRows,
    idsPresent: buttons.length > 0 || renderedRows > 0,
    titlesPresent: buttons.length > 0 || renderedRows > 0,
    bodyLength: body.length,
    headerLength: header.length,
  });

  // Texte complet d'abord : toujours visible, jamais de silence.
  await sendTextFallback();

  // Boutons/listes natifs WhatsApp (compte professionnel) : quick_reply pour
  // les confirmations, liste déroulante pour les choix longs. Le sondage et
  // la carte événement envoyés pendant la transition sur compte personnel
  // sont retirés — les votes/réponses sur les ANCIENNES bulles restent lus
  // par le handler (poll-votes/event-choices), sans nouvel envoi.
  const footer = safeString(interactive.footer ?? '', 60);
  try {
    if (buttons.length > 0) {
      renderDiagnostic('interactive_send_called', {
        renderType,
        sendMessageCalled: true,
        buttons: buttons.length,
        bodyLength: body.length,
        headerLength: (header || 'BizSense AI').length,
        footerLength: footer.length,
        idsPresent: buttons.length > 0,
        titlesPresent: buttons.length > 0,
      });
      const result = await socket.sendMessage(jid, {
        interactive: {
          body,
          header: { title: header || 'BizSense AI' },
          ...(footer ? { footer } : {}),
          nativeFlow: {
            buttons: buttons.map((button) => ({
              type: 'quick_reply',
              id: button.id,
              text: button.title,
            })),
          },
        },
      });
      renderDiagnostic('interactive_send_accepted', renderedResultDiagnostic(result, renderType));
      return;
    }

    if (sections.length > 0) {
      renderDiagnostic('interactive_send_called', {
        renderType,
        sendMessageCalled: true,
        sections: sections.length,
        rows: renderedRows,
        bodyLength: body.length,
        titleLength: header.length,
        buttonTextLength: safeString(interactive.list_button || 'Voir les options', 20).length,
        footerLength: footer.length,
        idsPresent: renderedRows > 0,
        titlesPresent: renderedRows > 0,
      });
      const result = await socket.sendMessage(jid, {
        list: {
          body,
          buttonText: safeString(interactive.list_button || 'Voir les options', 20),
          ...(header ? { title: header } : {}),
          ...(footer ? { footer } : {}),
          sections,
        },
      });
      renderDiagnostic('interactive_send_accepted', renderedResultDiagnostic(result, renderType));
    }
    // Sans boutons ni sections : le texte complet ci-dessus suffit.
  } catch (error) {
    renderDiagnostic('interactive_send_failed', {
      renderType,
      sendMessageFailed: true,
      errorName: safeErrorName(error),
    });
    // L'interactif a échoué mais le texte complet est déjà parti : aucun
    // contenu supplémentaire à renvoyer, juste tracer l'échec (sans données).
    console.error('WhatsApp interactive send failed after text fallback', safeErrorName(error));
  }
}
