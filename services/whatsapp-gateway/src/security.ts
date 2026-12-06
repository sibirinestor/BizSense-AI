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
    audioMessage?: {
      mimetype?: string | null;
      seconds?: number | null;
      fileLength?: number | string | { toString(): string } | null;
      ptt?: boolean | null;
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

function inboundText(message: InboundMessage): string | null {
  const content = message.message;
  if (!content) return null;
  const candidates = [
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
  for (const candidate of candidates) {
    if (typeof candidate === 'string' && candidate.trim() && candidate.trim().length <= 4000) return candidate.trim();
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
