import { uniqueJidCandidates } from './poll-votes.js';

const PHONE_JID = /^([1-9][0-9]{7,14})@s\.whatsapp\.net$/;
// Private chat destinations we are willing to reply to. LID chats are the
// canonical addressing mode for recent WhatsApp accounts; replying to the
// original JID avoids losing the conversation identity.
const PRIVATE_CHAT_JID = /^(?:[1-9][0-9]{7,14}@s\.whatsapp\.net|[0-9]{8,20}@lid)$/;

function phoneFromJid(jid: string | null | undefined): string | null {
  if (!jid) return null;
  const match = PHONE_JID.exec(jid);
  return match ? match[1] : null;
}

type InboundMessage = {
  key?: {
    remoteJid?: string | null;
    remoteJidAlt?: string | null;
    participant?: string | null;
    participantAlt?: string | null;
    fromMe?: boolean | null;
    id?: string | null;
  };
  message?: {
    conversation?: string | null;
    extendedTextMessage?: { text?: string | null } | null;
    buttonsResponseMessage?: { selectedButtonId?: string | null; selectedDisplayText?: string | null } | null;
    templateButtonReplyMessage?: { selectedId?: string | null; selectedDisplayText?: string | null } | null;
    listResponseMessage?: { singleSelectReply?: { selectedRowId?: string | null } | null; title?: string | null; description?: string | null } | null;
    interactiveResponseMessage?: { nativeFlowResponseMessage?: { name?: string | null; paramsJson?: string | null } | null } | null;
    nativeFlowResponseMessage?: { name?: string | null; paramsJson?: string | null } | null;
    pollUpdateMessage?: {
      pollCreationMessageKey?: { id?: string | null; fromMe?: boolean | null } | null;
      vote?: { encPayload?: Uint8Array | null; encIv?: Uint8Array | null } | null;
    } | null;
    encEventResponseMessage?: {
      eventCreationMessageKey?: { id?: string | null; fromMe?: boolean | null } | null;
      encPayload?: Uint8Array | null;
      encIv?: Uint8Array | null;
    } | null;
    audioMessage?: {
      mimetype?: string | null;
      seconds?: number | null;
      fileLength?: number | string | { toString(): string } | null;
      ptt?: boolean | null;
    } | null;
    imageMessage?: {
      caption?: string | null;
      mimetype?: string | null;
      fileLength?: number | string | { toString(): string } | null;
    } | null;
    documentMessage?: {
      caption?: string | null;
      fileName?: string | null;
      mimetype?: string | null;
      fileLength?: number | string | { toString(): string } | null;
    } | null;
  } | null;
};

function nativeFlowText(payload: { name?: string | null; paramsJson?: string | null } | null | undefined): string | null {
  if (!payload) return null;
  let params: Record<string, unknown> = {};
  if (payload.paramsJson) {
    try { params = JSON.parse(payload.paramsJson) as Record<string, unknown>; } catch { params = {}; }
  }
  for (const key of ['id', 'buttonId', 'rowId', 'selectedId', 'selectedRowId', 'selectedButtonId', 'menu_id']) {
    const value = params[key];
    if (typeof value === 'string' && value.trim()) return value.trim();
  }
  if (typeof payload.name === 'string' && payload.name.trim()) return payload.name.trim();
  return null;
}

// Plafond harmonisé gateway ↔ backend (TurnRequest) : la limite d'un
// message texte WhatsApp. Au-delà, le message n'est jamais tronqué — le
// handler répond une demande de reformulation (voir oversizePrivateTextMessage).
export const MAX_PRIVATE_TEXT_LENGTH = 4096;

function textCandidates(message: InboundMessage): Array<string | null | undefined> {
  const content = message.message;
  if (!content) return [];
  return [
    content.conversation,
    content.extendedTextMessage?.text,
    content.buttonsResponseMessage?.selectedButtonId,
    content.buttonsResponseMessage?.selectedDisplayText,
    content.templateButtonReplyMessage?.selectedId,
    content.templateButtonReplyMessage?.selectedDisplayText,
    content.listResponseMessage?.singleSelectReply?.selectedRowId,
    content.listResponseMessage?.title,
    content.listResponseMessage?.description,
    nativeFlowText(content.interactiveResponseMessage?.nativeFlowResponseMessage),
    nativeFlowText(content.nativeFlowResponseMessage),
  ];
}

function inboundText(message: InboundMessage): string | null {
  for (const candidate of textCandidates(message)) {
    if (typeof candidate === 'string' && candidate.trim() && candidate.trim().length <= MAX_PRIVATE_TEXT_LENGTH) return candidate.trim();
  }
  return null;
}

export type InboundPrivateText = {
  sender: string;
  text: string;
  id: string;
  replyJid: string;
};

export type PrivateSenderContext = {
  sender: string;
  id: string;
  replyJid: string;
};

export function resolvePrivateSender(
  message: InboundMessage,
  allowedNumbers: Set<string>,
  allowAll: boolean = false,
): PrivateSenderContext | null {
  const key = message.key;
  const jid = key?.remoteJid;
  const alt = key?.remoteJidAlt;
  const id = key?.id;
  if (!jid || !id || key?.fromMe) return null;
  const candidates = [jid, alt];
  if (candidates.some((candidate) => candidate?.endsWith('@g.us') || candidate?.endsWith('@broadcast'))) {
    return null;
  }
  const [jidPhone, altPhone] = candidates.map(phoneFromJid);
  // Ne jamais autoriser deux identités téléphoniques contradictoires.
  if (jidPhone && altPhone && jidPhone !== altPhone) return null;
  const sender = [jidPhone, altPhone].find(
    (phone): phone is string => Boolean(phone && (allowAll || allowedNumbers.has(phone))),
  );
  if (!sender) return null;
  // Prefer the chat the message came from (including LID), fall back to the
  // canonical phone JID only when the source chat is not a private chat.
  const replyJid = candidates.find(
    (candidate): candidate is string => Boolean(candidate && PRIVATE_CHAT_JID.test(candidate)),
  ) ?? `${sender}@s.whatsapp.net`;
  return { sender, id, replyJid };
}

export function allowedPrivateTextMessage(message: InboundMessage, allowedNumbers: Set<string>, allowAll: boolean = false): InboundPrivateText | null {
  const senderCtx = resolvePrivateSender(message, allowedNumbers, allowAll);
  if (!senderCtx) return null;
  const text = inboundText(message);
  if (!text) return null;
  return { ...senderCtx, text };
}

/**
 * Message privé autorisé mais trop long pour le backend : le handler répond
 * une demande de reformulation au lieu d'ignorer en silence. Le premier
 * candidat texte non vide fait foi (même ordre que inboundText).
 */
export function oversizePrivateTextMessage(message: InboundMessage, allowedNumbers: Set<string>, allowAll: boolean = false): PrivateSenderContext | null {
  const senderCtx = resolvePrivateSender(message, allowedNumbers, allowAll);
  if (!senderCtx) return null;
  for (const candidate of textCandidates(message)) {
    if (typeof candidate === 'string' && candidate.trim()) {
      return candidate.trim().length > MAX_PRIVATE_TEXT_LENGTH ? senderCtx : null;
    }
  }
  return null;
}

export type InboundPrivatePollVote = PrivateSenderContext & {
  pollId: string;
  vote: { encPayload: Uint8Array; encIv: Uint8Array };
  voterJidCandidates: string[];
};

/**
 * Vote sur un sondage que NOUS avons créé (choix interactif de la gateway).
 * Seuls les sondages du bot (`pollCreationMessageKey.fromMe`) sont lus ;
 * tout le reste est ignoré silencieusement.
 */
export function allowedPrivatePollVoteMessage(
  message: InboundMessage,
  allowedNumbers: Set<string>,
  allowAll: boolean = false,
): InboundPrivatePollVote | null {
  const update = message.message?.pollUpdateMessage;
  const creationKey = update?.pollCreationMessageKey;
  const vote = update?.vote;
  if (!creationKey?.id || creationKey.fromMe === false) return null;
  if (!vote?.encPayload || !vote?.encIv) return null;
  const senderCtx = resolvePrivateSender(message, allowedNumbers, allowAll);
  if (!senderCtx) return null;
  const key = message.key ?? {};
  return {
    ...senderCtx,
    pollId: creationKey.id,
    vote: { encPayload: vote.encPayload, encIv: vote.encIv },
    voterJidCandidates: uniqueJidCandidates([
      key.remoteJidAlt,
      key.remoteJid,
      key.participantAlt,
      key.participant,
    ]),
  };
}

export type InboundPrivateEventResponse = PrivateSenderContext & {
  eventId: string;
  enc: { encPayload: Uint8Array; encIv: Uint8Array };
  responderJidCandidates: string[];
};

/**
 * Réponse à un événement créé par le bot (boutons de confirmation).
 * Seuls nos propres événements (`eventCreationMessageKey.fromMe`) sont lus.
 */
export function allowedPrivateEventResponseMessage(
  message: InboundMessage,
  allowedNumbers: Set<string>,
  allowAll: boolean = false,
): InboundPrivateEventResponse | null {
  const enc = message.message?.encEventResponseMessage;
  const creationKey = enc?.eventCreationMessageKey;
  if (!creationKey?.id || creationKey.fromMe === false) return null;
  if (!enc?.encPayload || !enc?.encIv) return null;
  const senderCtx = resolvePrivateSender(message, allowedNumbers, allowAll);
  if (!senderCtx) return null;
  const key = message.key ?? {};
  return {
    ...senderCtx,
    eventId: creationKey.id,
    enc: { encPayload: enc.encPayload, encIv: enc.encIv },
    responderJidCandidates: uniqueJidCandidates([
      key.remoteJidAlt,
      key.remoteJid,
      key.participantAlt,
      key.participant,
    ]),
  };
}

export type InboundPrivateAudio = PrivateSenderContext & {
  mimeType: string;
  seconds?: number;
  fileLength?: number;
};

export function allowedPrivateAudioMessage(
  message: InboundMessage,
  allowedNumbers: Set<string>,
  allowAll: boolean = false,
): InboundPrivateAudio | null {
  const audio = message.message?.audioMessage;
  if (!audio) return null;
  const senderCtx = resolvePrivateSender(message, allowedNumbers, allowAll);
  if (!senderCtx) return null;
  const seconds = typeof audio.seconds === 'number' && audio.seconds >= 0 ? audio.seconds : undefined;
  const rawLength = audio.fileLength;
  const fileLength = typeof rawLength === 'number' && rawLength >= 0
    ? rawLength
    : (rawLength != null && /^\d+$/.test(String(rawLength)) ? Number(String(rawLength)) : undefined);
  return {
    ...senderCtx,
    mimeType: audio.mimetype || 'audio/ogg; codecs=opus',
    seconds,
    fileLength,
  };
}

export type InboundPrivateDocument = PrivateSenderContext & {
  kind: 'image' | 'document';
  mimeType: string;
  fileName?: string;
  caption?: string;
};

/**
 * Photo ou PDF privé autorisé : le contenu est téléchargé par le handler et
 * envoyé au backend pour extraction de texte (jamais lu localement).
 */
export function allowedPrivateDocumentMessage(
  message: InboundMessage,
  allowedNumbers: Set<string>,
  allowAll: boolean = false,
): InboundPrivateDocument | null {
  const image = message.message?.imageMessage;
  const document = message.message?.documentMessage;
  if (!image && !document) return null;
  const senderCtx = resolvePrivateSender(message, allowedNumbers, allowAll);
  if (!senderCtx) return null;
  if (image) {
    return {
      ...senderCtx,
      kind: 'image',
      mimeType: image.mimetype || 'image/jpeg',
      ...(image.caption?.trim() ? { caption: image.caption.trim() } : {}),
    };
  }
  return {
    ...senderCtx,
    kind: 'document',
    mimeType: document?.mimetype || 'application/octet-stream',
    ...(document?.fileName?.trim() ? { fileName: document.fileName.trim() } : {}),
    ...(document?.caption?.trim() ? { caption: document.caption.trim() } : {}),
  };
}
