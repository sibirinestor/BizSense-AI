import { homedir } from 'node:os';
import { resolve } from 'node:path';

export type GatewayConfig = {
  backendUrl: string;
  internalToken: string;
  allowedNumbers: Set<string>;
  sessionPath: string;
  enabled: boolean;
  qrDisplayEnabled: boolean;
  pairingPhone?: string;
  allowAllNumbers: boolean;
};

function parseBoolean(value: string | undefined): boolean {
  return value === 'true';
}

export function loadConfig(env = process.env): GatewayConfig {
  const token = env.FASTAPI_INTERNAL_TOKEN?.trim() ?? '';
  const backendUrl = env.FASTAPI_INTERNAL_URL?.trim() ?? '';
  const allowed = (env.WHATSAPP_ALLOWED_NUMBERS ?? '').split(',').map((n) => n.trim()).filter(Boolean);
  if (!token || token.length < 32) throw new Error('FASTAPI_INTERNAL_TOKEN must contain at least 32 characters');
  if (!backendUrl) throw new Error('Missing required configuration: FASTAPI_INTERNAL_URL');
  const parsed = new URL(backendUrl);
  if (parsed.protocol !== 'https:' && !['localhost', '127.0.0.1'].includes(parsed.hostname)) {
    throw new Error('FASTAPI_INTERNAL_URL must use HTTPS outside localhost');
  }
  const allowAllNumbers = parseBoolean(env.WHATSAPP_ALLOW_ALL_NUMBERS);
  const pairingPhone = env.WHATSAPP_PAIRING_PHONE?.trim() || undefined;
  if (pairingPhone && !/^\+?[1-9][0-9]{7,14}$/.test(pairingPhone)) {
    throw new Error('WHATSAPP_PAIRING_PHONE must be a valid E.164 number');
  }
  if (!allowAllNumbers && (!allowed.length || allowed.some((number) => !/^\+?[1-9][0-9]{7,14}$/.test(number)))) {
    throw new Error('WHATSAPP_ALLOWED_NUMBERS must contain valid E.164 test numbers (or set WHATSAPP_ALLOW_ALL_NUMBERS=true)');
  }
  return {
    backendUrl: `${backendUrl.replace(/\/$/, '')}/api/internal/whatsapp/turn`,
    internalToken: token,
    allowedNumbers: new Set(allowed.map((number) => number.replace(/^\+/, ''))),
    sessionPath: resolve(env.WHATSAPP_SESSION_PATH || `${homedir()}/.local/share/bizsense-whatsapp/session`),
    enabled: parseBoolean(env.WHATSAPP_GATEWAY_ENABLED),
    qrDisplayEnabled: parseBoolean(env.WHATSAPP_QR_DISPLAY_ENABLED),
    pairingPhone,
    allowAllNumbers,
  };
}

// Kept separate for testability; no configuration is read at import time.
export function requireEnabled(config: GatewayConfig): void {
  if (!config.enabled) throw new Error('WhatsApp gateway is disabled');
}
