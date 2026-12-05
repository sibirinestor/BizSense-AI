const PHONE_JID = /^([1-9][0-9]{7,14})@s\.whatsapp\.net$/;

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

export function allowedPrivateTextMessage(message: InboundMessage, allowedNumbers: Set<string>, allowAll: boolean = false): { sender: string; text: string; id: string } | null {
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
  const text = inboundText(message);
  if (!text) return null;
  return { sender, text, id };
}
