import { randomBytes } from 'node:crypto';
import { generateMessageIDV2, generateWAMessageFromContent, proto, type WASocket } from '@whiskeysockets/baileys';
import type { GatewayReply } from './backend-client.js';
import { registerPoll, uniqueJidCandidates, type PollChoice } from './poll-votes.js';
import { registerEventChoice, type EventChoice } from './event-choices.js';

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
  ];

  for (const attempt of attempts) {
    try {
      await attempt();
    } catch (error) {
      console.error('WhatsApp button test variant failed', error instanceof Error ? error.name : 'unknown');
    }
  }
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

  const firstLine = body.split('\n')[0]?.trim() ?? '';

  // Boutons de confirmation (2-3 choix) : vrais boutons via un événement
  // WhatsApp (fonction grand public affichée par les clients, envoyée par
  // le chemin d'envoi normal). Les trois réponses Participe/Peut-être/Non
  // sont mappées dans l'ordre sur les choix, expliqué dans la description.
  if (buttons.length >= 2) {
    const choices: EventChoice[] = buttons;
    const hint =
      choices.length >= 3
        ? `Boutons ci-dessous, dans l'ordre : premier = ${choices[0].title}, deuxième = ${choices[1].title}, troisième = ${choices[2].title}.`
        : `Boutons ci-dessous : premier = ${choices[0].title}, dernier = ${choices[1].title}.`;
    const name = safeString(header && header !== 'BizSense AI' ? header : firstLine || body, 100) || 'BizSense AI';
    const description = safeString(`${body.slice(0, 300)}\n\n${hint}`, 500);
    const encKey = randomBytes(32);
    try {
      const sent = await socket.sendMessage(jid, {
        event: {
          name,
          description,
          startDate: new Date(Date.now() + 3_600_000),
          endDate: new Date(Date.now() + 7_200_000),
          messageSecret: encKey,
        },
      });
      const eventId = sent?.key?.id;
      if (eventId) {
        const sentSecret = sent?.message?.messageContextInfo?.messageSecret;
        registerEventChoice(eventId, {
          encKey: sentSecret ?? encKey,
          creatorJids: creatorJidCandidates(socket),
          choices,
        });
      }
    } catch (error) {
      console.error('WhatsApp event buttons send failed after text fallback', error instanceof Error ? error.name : 'unknown');
    }
    return;
  }

  // Listes longues : sondage WhatsApp (fonction grand public, même chemin
  // d'envoi normal) : les types interactifs « business » sont acceptés par
  // le serveur mais jamais affichés depuis ce compte personnel.
  const rawChoices: PollChoice[] = sections.flatMap((section) =>
    section.rows.map((row) => ({ id: row.id, title: row.title })),
  );
  const seenTitles = new Set<string>();
  const choices = rawChoices
    .filter((choice) => {
      if (seenTitles.has(choice.title)) return false;
      seenTitles.add(choice.title);
      return true;
    })
    .slice(0, 12);
  if (choices.length < 2) return;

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
