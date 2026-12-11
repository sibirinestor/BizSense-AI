import type { GatewayConfig } from './config.js';
import { renderDiagnostic } from './render-diagnostic.js';

export type GatewayButton = { id: string; title: string };
export type GatewaySectionRow = { id: string; title: string; description?: string };
export type GatewaySection = { title?: string; rows: GatewaySectionRow[] };
export type GatewayInteractive = {
  buttons?: GatewayButton[] | null;
  sections?: GatewaySection[] | null;
  list_button?: string | null;
  header?: string | null;
  footer?: string | null;
};

export type GatewayReply =
  | { kind?: 'text'; body: string; to?: string; fallback_text?: string }
  | { kind: 'interactive'; body: string; to?: string; interactive?: GatewayInteractive | null; fallback_text?: string };

type BackendTurn = { messages?: GatewayReply[]; duplicate?: boolean };

export type TurnResult = { messages: GatewayReply[]; duplicate: boolean };

async function parseTurnResponse(response: Response): Promise<TurnResult> {
  renderDiagnostic('turn_http_response', { httpOk: response.ok, httpStatus: response.status, ok: response.ok, status: response.status });
  if (!response.ok) throw new Error(`FastAPI turn rejected (${response.status})`);
  const result = await response.json() as BackendTurn;
  const rawMessages = Array.isArray(result.messages) ? result.messages : [];
  const messages = rawMessages.map((message) => {
    const body = typeof message.body === 'string' ? message.body : '';
    if (message.kind === 'interactive') return { ...message, kind: 'interactive' as const, body };
    return { ...message, kind: 'text' as const, body };
  }).filter((message) => message.body.length > 0 && message.body.length <= 4096);
  const rawKinds = rawMessages.map((message) => (message.kind as unknown as string | undefined) ?? 'text');
  renderDiagnostic('turn_payload', {
    messageCount: rawMessages.length,
    interactiveCount: rawKinds.filter((kind) => kind === 'interactive').length,
    textCount: rawKinds.filter((kind) => kind === 'text').length,
    cloudSentCount: rawKinds.filter((kind) => kind === 'cloud_sent').length,
    otherCount: rawKinds.filter((kind) => kind !== 'interactive' && kind !== 'text' && kind !== 'cloud_sent').length,
    duplicate: Boolean(result.duplicate),
  });
  return { messages, duplicate: Boolean(result.duplicate) };
}

export async function sendTurn(
  config: GatewayConfig,
  input: { from_number: string; external_message_id: string; text: string },
): Promise<TurnResult> {
  const response = await fetch(config.backendUrl, {
    method: 'POST',
    headers: {
      'content-type': 'application/json',
      'x-bizsense-internal-token': config.internalToken,
    },
    body: JSON.stringify(input),
    // 60 s : un cold start Render Free (30-60 s) plus une extraction Rodium
    // dépassait l'ancien plafond de 15 s et faisait répondre « erreur
    // technique » au premier message après veille.
    signal: AbortSignal.timeout(60_000),
  });
  return parseTurnResponse(response);
}

const AUDIO_TURN_TIMEOUT_MS = 120_000;
const DOCUMENT_TURN_TIMEOUT_MS = 120_000;

export async function sendAudioTurn(
  config: GatewayConfig,
  input: {
    from_number: string;
    external_message_id: string;
    audio: Uint8Array;
    mimeType: string;
    filename?: string;
    durationSeconds?: number;
  },
): Promise<TurnResult> {
  const audioUrl = config.backendUrl.endsWith('/turn')
    ? `${config.backendUrl.slice(0, -'/turn'.length)}/audio-turn`
    : config.backendUrl;
  const form = new FormData();
  form.append('from_number', input.from_number);
  form.append('external_message_id', input.external_message_id);
  if (input.durationSeconds !== undefined) {
    form.append('media_duration_seconds', String(input.durationSeconds));
  }
  const mimeType = input.mimeType.split(';', 1)[0].trim().toLowerCase() || 'audio/ogg';
  const ext = mimeType.includes('webm') ? 'webm' : mimeType.includes('mpeg') ? 'mp3' : 'ogg';
  form.append('audio', new Blob([input.audio], { type: mimeType }), input.filename ?? `note.${ext}`);
  const response = await fetch(audioUrl, {
    method: 'POST',
    headers: { 'x-bizsense-internal-token': config.internalToken },
    body: form,
    signal: AbortSignal.timeout(AUDIO_TURN_TIMEOUT_MS),
  });
  return parseTurnResponse(response);
}

export async function sendDocumentTurn(
  config: GatewayConfig,
  input: {
    from_number: string;
    external_message_id: string;
    data: Uint8Array;
    mimeType: string;
    filename?: string;
    caption?: string;
  },
): Promise<TurnResult> {
  const documentUrl = config.backendUrl.endsWith('/turn')
    ? `${config.backendUrl.slice(0, -'/turn'.length)}/document-turn`
    : config.backendUrl;
  const form = new FormData();
  form.append('from_number', input.from_number);
  form.append('external_message_id', input.external_message_id);
  if (input.caption?.trim()) form.append('caption', input.caption.trim().slice(0, 2000));
  const mimeType = input.mimeType.split(';', 1)[0].trim().toLowerCase() || 'application/octet-stream';
  const ext = mimeType === 'application/pdf' ? 'pdf'
    : mimeType === 'image/png' ? 'png'
    : mimeType === 'image/webp' ? 'webp'
    : mimeType.startsWith('image/') ? 'jpg'
    : 'bin';
  form.append('document', new Blob([input.data], { type: mimeType }), input.filename ?? `document.${ext}`);
  const response = await fetch(documentUrl, {
    method: 'POST',
    headers: { 'x-bizsense-internal-token': config.internalToken },
    body: form,
    signal: AbortSignal.timeout(DOCUMENT_TURN_TIMEOUT_MS),
  });
  return parseTurnResponse(response);
}
