import type { GatewayConfig } from './config.js';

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
    signal: AbortSignal.timeout(15_000),
  });
  if (!response.ok) throw new Error(`FastAPI turn rejected (${response.status})`);
  const result = await response.json() as BackendTurn;
  const messages = (result.messages ?? []).map((message) => {
    const body = typeof message.body === 'string' ? message.body : '';
    if (message.kind === 'interactive') return { ...message, kind: 'interactive' as const, body };
    return { ...message, kind: 'text' as const, body };
  }).filter((message) => message.body.length > 0 && message.body.length <= 4000);
  return { messages, duplicate: Boolean(result.duplicate) };
}
