import type { GatewayConfig } from './config.js';
import type { GatewayReply, TurnResult } from './backend-client.js';
import { sendAudioTurn, sendDocumentTurn, sendTurn } from './backend-client.js';
import type { WASocket, WAMessage } from '@whiskeysockets/baileys';
import { downloadContentFromMessage } from '@whiskeysockets/baileys';
import {
  allowedPrivateAudioMessage,
  allowedPrivateDocumentMessage,
  allowedPrivateEventResponseMessage,
  allowedPrivatePollVoteMessage,
  allowedPrivateTextMessage,
  oversizePrivateTextMessage,
  resolvePrivateSender,
} from './security.js';
import { sendBaileysReply, sendButtonTestVariants } from './interactive.js';
import { renderDiagnostic, safeErrorName } from './render-diagnostic.js';
import { resolvePollVote } from './poll-votes.js';
import { resolveEventResponse } from './event-choices.js';

const MAX_AUDIO_BYTES = 10 * 1024 * 1024;
const UNSUPPORTED_MEDIA_KEYS = ['imageMessage', 'documentMessage', 'videoMessage', 'stickerMessage'] as const;

function jidDomain(jid: string | null | undefined): string {
  return jid?.split('@').pop() || 'none';
}

async function replyToTurn(
  socket: WASocket,
  replyJid: string,
  turn: TurnResult,
  emptyBody: string,
): Promise<void> {
  // Doublon déjà traité côté backend : ne pas renvoyer de message ni d'erreur.
  if (turn.duplicate) return;
  if (turn.messages.length === 0) {
    await sendBaileysReply(socket, replyJid, { body: emptyBody, kind: 'text' });
    return;
  }
  for (const reply of turn.messages) await sendBaileysReply(socket, replyJid, reply);
}

async function downloadAudioBuffer(message: WAMessage): Promise<Buffer> {
  const audioContent = message.message?.audioMessage;
  if (!audioContent) throw new Error('missing_audio');
  const stream = await downloadContentFromMessage(
    audioContent as Parameters<typeof downloadContentFromMessage>[0],
    'audio',
  );
  const chunks: Buffer[] = [];
  let total = 0;
  for await (const chunk of stream as AsyncIterable<Uint8Array>) {
    const buffer = Buffer.from(chunk);
    total += buffer.length;
    if (total > MAX_AUDIO_BYTES) throw new Error('audio_too_large');
    chunks.push(buffer);
  }
  if (total === 0) throw new Error('empty_audio');
  return Buffer.concat(chunks);
}

const MAX_DOCUMENT_BYTES = 10 * 1024 * 1024;

async function downloadDocumentBuffer(message: WAMessage, kind: 'image' | 'document'): Promise<Buffer> {
  const content = kind === 'image' ? message.message?.imageMessage : message.message?.documentMessage;
  if (!content) throw new Error('missing_document');
  const stream = await downloadContentFromMessage(
    content as Parameters<typeof downloadContentFromMessage>[0],
    kind,
  );
  const chunks: Buffer[] = [];
  let total = 0;
  for await (const chunk of stream as AsyncIterable<Uint8Array>) {
    const buffer = Buffer.from(chunk);
    total += buffer.length;
    if (total > MAX_DOCUMENT_BYTES) throw new Error('document_too_large');
    chunks.push(buffer);
  }
  if (total === 0) throw new Error('empty_document');
  return Buffer.concat(chunks);
}

function hasUnsupportedMedia(message: WAMessage): boolean {
  const content = message.message ?? {};
  return UNSUPPORTED_MEDIA_KEYS.some((key) => key in content && Boolean(content[key as keyof typeof content]));
}

/**
 * Comptes récents en adressage LID : le JID entrant peut être un `@lid` sans
 * numéro téléphonique visible (`remoteJidAlt` absent). Sans résolution, le
 * message serait ignoré en silence. On demande au mapping Baileys le numéro
 * associé et on le fournit comme JID alternatif aux contrôles d'accès.
 */
export async function withResolvedPhoneJid(socket: WASocket, message: WAMessage): Promise<WAMessage> {
  const jid = message.key?.remoteJid;
  const alt = message.key?.remoteJidAlt;
  if (!jid?.endsWith('@lid') || alt?.endsWith('@s.whatsapp.net')) return message;
  try {
    const pn = await socket.signalRepository?.lidMapping?.getPNForLID(jid);
    if (!pn) return message;
    const pnJid = pn.includes('@') ? pn : `${pn.replace(/\D/g, '')}@s.whatsapp.net`;
    if (!/^([1-9][0-9]{7,14})@s\.whatsapp\.net$/.test(pnJid)) return message;
    return { ...message, key: { ...message.key, remoteJidAlt: pnJid } };
  } catch {
    return message;
  }
}

export async function handleIncoming(socket: WASocket, config: GatewayConfig, message: WAMessage): Promise<void> {
  message = await withResolvedPhoneJid(socket, message);
  const inbound = allowedPrivateTextMessage(message, config.allowedNumbers, config.allowAllNumbers);
  if (inbound) {
    const inboundCommand = inbound.text.trim().toLowerCase();
    const diagnosticCommand = inboundCommand === 'menu' ? 'menu' : inboundCommand === 'testboutons' ? 'testboutons' : 'other';
    renderDiagnostic('inbound_received', {
      kind: 'text',
      command: diagnosticCommand,
      bodyLength: inbound.text.length,
    });
    try {
      // Diagnostic boutons sur téléphone réel (commande explicite du commerçant).
      if (inboundCommand === 'testboutons') {
        renderDiagnostic('button_test_variants_called', { command: 'testboutons', sendMessageCalled: true });
        await sendButtonTestVariants(socket, inbound.replyJid);
        return;
      }
      renderDiagnostic('turn_requested', { command: diagnosticCommand });
      const turn = await sendTurn(config, {
        from_number: inbound.sender,
        external_message_id: inbound.id,
        text: inbound.text,
      });
      const renderedMessages = turn.messages ?? [];
      const rawMessages = renderedMessages as Array<{ kind?: unknown; interactive?: { buttons?: unknown[] | null; sections?: Array<{ rows?: unknown[] }> | null } }>;
      const interactiveMessages = rawMessages.filter((turnMessage) => turnMessage.kind === 'interactive');
      const kindCounts = rawMessages.reduce<Record<string, number>>((totals, turnMessage) => {
        const kind = turnMessage.kind === 'interactive' || turnMessage.kind === 'text' || turnMessage.kind === 'cloud_sent' ? turnMessage.kind : 'other';
        totals[kind] = (totals[kind] ?? 0) + 1;
        return totals;
      }, {});
      renderDiagnostic('turn_response', {
        kind: interactiveMessages.length > 0 ? 'interactive' : rawMessages.length > 0 ? 'text' : 'other',
        messageCount: renderedMessages.length,
        interactiveCount: kindCounts.interactive ?? 0,
        textCount: kindCounts.text ?? 0,
        cloudSentCount: kindCounts.cloud_sent ?? 0,
        otherCount: kindCounts.other ?? 0,
        buttons: interactiveMessages.reduce((total, turnMessage) => total + (turnMessage.interactive?.buttons?.length ?? 0), 0),
        sections: interactiveMessages.reduce((total, turnMessage) => total + (turnMessage.interactive?.sections?.length ?? 0), 0),
        rows: interactiveMessages.reduce(
          (total, turnMessage) => total + (turnMessage.interactive?.sections ?? []).reduce((rowTotal, section) => rowTotal + (section.rows?.length ?? 0), 0),
          0,
        ),
        duplicate: Boolean(turn.duplicate),
      });
      await replyToTurn(
        socket,
        inbound.replyJid,
        turn,
        "Je n'ai pas pu traiter ce message. Réessaie dans un instant.",
      );
    } catch (error) {
      renderDiagnostic('inbound_turn_failed', { errorName: safeErrorName(error) });
      // Never log content, sender identifiers, tokens, or session material.
      console.error('WhatsApp inbound turn failed; inspect FastAPI and gateway health logs.', safeErrorName(error));
      try {
        await sendBaileysReply(socket, inbound.replyJid, {
          body: "Une erreur technique est survenue. Réessaie dans un instant.",
          kind: 'text',
        });
      } catch {
        // Best-effort: don't crash the handler.
      }
    }
    return;
  }

  // Vote sur un sondage (choix interactif) : déchiffré localement, puis
  // traduit en identifiant d'action déjà connu du backend.
  const pollVote = allowedPrivatePollVoteMessage(message, config.allowedNumbers, config.allowAllNumbers);
  if (pollVote) {
    try {
      const choice = resolvePollVote(pollVote.pollId, pollVote.vote, pollVote.voterJidCandidates);
      if (!choice) {
        await sendBaileysReply(socket, pollVote.replyJid, {
          body: "Je n'ai pas pu lire ton choix dans ce sondage. Réponds avec le numéro ou le nom du choix, comme avant.",
          kind: 'text',
        });
        return;
      }
      const turn = await sendTurn(config, {
        from_number: pollVote.sender,
        external_message_id: pollVote.id,
        text: choice.id,
      });
      await replyToTurn(
        socket,
        pollVote.replyJid,
        turn,
        "Je n'ai pas pu traiter ton choix. Réessaie dans un instant.",
      );
    } catch (error) {
      console.error('WhatsApp poll vote turn failed; inspect FastAPI and gateway health logs.', safeErrorName(error));
      try {
        await sendBaileysReply(socket, pollVote.replyJid, {
          body: "Une erreur technique est survenue. Réessaie dans un instant.",
          kind: 'text',
        });
      } catch {
        // Best-effort: don't crash the handler.
      }
    }
    return;
  }

  // Réponse aux boutons d'un événement de confirmation : déchiffrée
  // localement, puis traduite en identifiant d'action du backend.
  const eventResponse = allowedPrivateEventResponseMessage(message, config.allowedNumbers, config.allowAllNumbers);
  if (eventResponse) {
    try {
      const choice = resolveEventResponse(
        eventResponse.eventId,
        eventResponse.enc,
        eventResponse.responderJidCandidates,
      );
      if (!choice) {
        await sendBaileysReply(socket, eventResponse.replyJid, {
          body: "Je n'ai pas pu lire ton choix. Réponds avec 1 (confirmer), 2 (modifier) ou 3 (annuler), comme indiqué dans l'aperçu.",
          kind: 'text',
        });
        return;
      }
      const turn = await sendTurn(config, {
        from_number: eventResponse.sender,
        external_message_id: eventResponse.id,
        text: choice.id,
      });
      await replyToTurn(
        socket,
        eventResponse.replyJid,
        turn,
        "Je n'ai pas pu traiter ton choix. Réessaie dans un instant.",
      );
    } catch (error) {
      console.error('WhatsApp event response turn failed; inspect FastAPI and gateway health logs.', safeErrorName(error));
      try {
        await sendBaileysReply(socket, eventResponse.replyJid, {
          body: "Une erreur technique est survenue. Réessaie dans un instant.",
          kind: 'text',
        });
      } catch {
        // Best-effort: don't crash the handler.
      }
    }
    return;
  }

  const audioInbound = allowedPrivateAudioMessage(message, config.allowedNumbers, config.allowAllNumbers);
  if (audioInbound) {
    try {
      const audio = await downloadAudioBuffer(message);
      const turn = await sendAudioTurn(config, {
        from_number: audioInbound.sender,
        external_message_id: audioInbound.id,
        audio,
        mimeType: audioInbound.mimeType,
        durationSeconds: audioInbound.seconds,
      });
      await replyToTurn(
        socket,
        audioInbound.replyJid,
        turn,
        "Je n'ai pas pu comprendre ton message vocal. Réessaie ou écris en texte.",
      );
    } catch (error) {
      // Never log content, sender identifiers, tokens, or session material.
      console.error('WhatsApp audio turn failed; inspect FastAPI and gateway health logs.', safeErrorName(error));
      try {
        await sendBaileysReply(socket, audioInbound.replyJid, {
          body: "Je n'ai pas pu lire ton message vocal. Réessaie avec un autre vocal ou écris en texte.",
          kind: 'text',
        });
      } catch {
        // Best-effort: don't crash the handler.
      }
    }
    return;
  }

  // Photo ou PDF : téléchargement borné puis extraction côté backend ; le
  // texte extrait suit le pipeline normal (proposition → confirmation).
  const documentInbound = allowedPrivateDocumentMessage(message, config.allowedNumbers, config.allowAllNumbers);
  if (documentInbound) {
    try {
      const data = await downloadDocumentBuffer(message, documentInbound.kind);
      const turn = await sendDocumentTurn(config, {
        from_number: documentInbound.sender,
        external_message_id: documentInbound.id,
        data,
        mimeType: documentInbound.mimeType,
        filename: documentInbound.fileName,
        caption: documentInbound.caption,
      });
      await replyToTurn(
        socket,
        documentInbound.replyJid,
        turn,
        "Je n'ai pas pu lire ce document. Réessaie avec une photo nette ou un PDF.",
      );
    } catch (error) {
      // Never log content, sender identifiers, tokens, or session material.
      console.error('WhatsApp document turn failed; inspect FastAPI and gateway health logs.', safeErrorName(error));
      try {
        await sendBaileysReply(socket, documentInbound.replyJid, {
          body: "Je n'ai pas pu lire ce document. Réessaie avec une photo nette ou un PDF, ou recopie les informations en texte.",
          kind: 'text',
        });
      } catch {
        // Best-effort: don't crash the handler.
      }
    }
    return;
  }

  const senderCtx = resolvePrivateSender(message, config.allowedNumbers, config.allowAllNumbers);
  if (senderCtx && hasUnsupportedMedia(message)) {
    try {
      await sendBaileysReply(socket, senderCtx.replyJid, {
        body: "Je ne sais pas encore lire ce type de message. Envoie un texte ou un message vocal.",
        kind: 'text',
      });
    } catch {
      // Best-effort: don't crash the handler.
    }
    return;
  }

  // Texte privé trop long : ne jamais tronquer ni ignorer en silence — le
  // commerçant doit savoir qu'il faut reformuler (aucune écriture effectuée).
  const oversize = oversizePrivateTextMessage(message, config.allowedNumbers, config.allowAllNumbers);
  if (oversize) {
    try {
      await sendBaileysReply(socket, oversize.replyJid, {
        body: "Message trop long (4096 caractères maximum). Renvoie-le en plusieurs messages courts, sans couper un montant ou une opération en deux.",
        kind: 'text',
      });
    } catch {
      // Best-effort: don't crash the handler.
    }
    return;
  }

  if (process.env.WHATSAPP_GATEWAY_DEBUG === 'true') {
    // Métadonnées seulement : jamais le JID complet, le numéro ni le contenu.
    console.error(
      'WhatsApp inbound ignored',
      `remoteDomain=${jidDomain(message.key?.remoteJid)}`,
      `altDomain=${jidDomain(message.key?.remoteJidAlt)}`,
      `fromMe=${Boolean(message.key?.fromMe)}`,
      `addressingMode=${message.key?.addressingMode ?? 'none'}`,
      `hasText=${Boolean(message.message?.conversation ?? message.message?.extendedTextMessage?.text ?? message.message?.buttonsResponseMessage ?? message.message?.listResponseMessage)}`,
    );
  }
}

export type { GatewayReply };
