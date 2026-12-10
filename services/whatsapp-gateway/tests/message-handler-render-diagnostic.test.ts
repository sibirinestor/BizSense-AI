import assert from 'node:assert/strict';
import test from 'node:test';
import type { WASocket, WAMessage } from '@whiskeysockets/baileys';
import type { GatewayConfig } from '../src/config.js';
import { handleIncoming } from '../src/message-handler.js';

test('menu diagnostics trace inbound, FastAPI interactive reply, and Baileys send without sensitive data', async () => {
  const originalDebug = process.env.WHATSAPP_GATEWAY_DEBUG;
  const originalFetch = globalThis.fetch;
  const originalInfo = console.info;
  const originalError = console.error;
  const lines: string[] = [];
  const sent: unknown[] = [];

  process.env.WHATSAPP_GATEWAY_DEBUG = 'true';
  console.info = (value: string) => { lines.push(value); };
  console.error = () => {};
  globalThis.fetch = async () => ({
    ok: true,
    status: 200,
    json: async () => ({
      messages: [{
        kind: 'interactive',
        body: 'BODY-SENSITIVE',
        fallback_text: 'FALLBACK-SENSITIVE',
        interactive: {
          sections: [{ title: 'TITLE-SENSITIVE', rows: [{ id: 'menu:1', title: 'ROW-SENSITIVE' }] }],
          list_button: 'BUTTON-SENSITIVE',
        },
      }],
      duplicate: false,
    }),
  } as Response);

  const socket = {
    sendMessage: async (_jid: string, content: Record<string, unknown>) => {
      sent.push(content);
      return {};
    },
  } as unknown as WASocket;
  const config = {
    backendUrl: 'https://example.invalid/api/internal/whatsapp/turn',
    internalToken: 'TOKEN-SENSITIVE',
    allowedNumbers: new Set(['22890000001']),
    sessionPath: '/tmp/unused',
    sessionId: 'test',
    enabled: true,
    qrDisplayEnabled: false,
    allowAllNumbers: false,
  } satisfies GatewayConfig;
  const message = {
    key: { remoteJid: '22890000001@s.whatsapp.net', id: 'TEST-ID-1', fromMe: false },
    message: { conversation: 'menu' },
  } as WAMessage;

  try {
    await handleIncoming(socket, config, message);
  } finally {
    console.info = originalInfo;
    console.error = originalError;
    globalThis.fetch = originalFetch;
    if (originalDebug === undefined) delete process.env.WHATSAPP_GATEWAY_DEBUG;
    else process.env.WHATSAPP_GATEWAY_DEBUG = originalDebug;
  }

  const diagnostic = lines.filter((line) => line.startsWith('[DEBUG-BUTTONS]')).join('\n');
  assert.ok(diagnostic.includes('[DEBUG-BUTTONS] inbound_received'), diagnostic);
  assert.ok(diagnostic.includes('"command":"menu"'), diagnostic);
  assert.ok(diagnostic.includes('[DEBUG-BUTTONS] turn_requested'), diagnostic);
  assert.ok(diagnostic.includes('[DEBUG-BUTTONS] turn_http_response'), diagnostic);
  assert.ok(diagnostic.includes('"httpOk":true'), diagnostic);
  assert.ok(diagnostic.includes('"httpStatus":200'), diagnostic);
  assert.ok(diagnostic.includes('[DEBUG-BUTTONS] turn_response'), diagnostic);
  assert.ok(diagnostic.includes('"kind":"interactive"'), diagnostic);
  assert.ok(diagnostic.includes('"interactiveCount":1'), diagnostic);
  assert.ok(diagnostic.includes('"sections":1'), diagnostic);
  assert.ok(diagnostic.includes('"rows":1'), diagnostic);
  assert.ok(diagnostic.includes('[DEBUG-BUTTONS] interactive_send_called'), diagnostic);
  assert.ok(diagnostic.includes('[DEBUG-BUTTONS] interactive_send_accepted'), diagnostic);
  assert.ok(sent.some((content) => 'list' in (content as Record<string, unknown>)));

  for (const value of [
    'BODY-SENSITIVE', 'FALLBACK-SENSITIVE', 'TITLE-SENSITIVE', 'ROW-SENSITIVE', 'BUTTON-SENSITIVE',
    'menu:1', '22890000001', '22890000001@s.whatsapp.net', 'TOKEN-SENSITIVE', 'TEST-ID-1',
  ]) assert.ok(!diagnostic.includes(value), `sensitive value leaked: ${value}`);
});

test('oversize private text receives an explicit reformulation reply and never reaches FastAPI', async () => {
  const originalFetch = globalThis.fetch;
  const originalError = console.error;
  const sent: Array<Record<string, unknown>> = [];
  let fetchCalls = 0;
  console.error = () => {};
  globalThis.fetch = async () => { fetchCalls += 1; throw new Error('must not be called'); };
  const socket = {
    sendMessage: async (_jid: string, content: Record<string, unknown>) => { sent.push(content); return {}; },
  } as unknown as WASocket;
  const config = {
    backendUrl: 'https://example.invalid/api/internal/whatsapp/turn',
    internalToken: 'TOKEN-SENSITIVE',
    allowedNumbers: new Set(['22890000001']),
    sessionPath: '/tmp/unused',
    sessionId: 'test',
    enabled: true,
    qrDisplayEnabled: false,
    allowAllNumbers: false,
  } satisfies GatewayConfig;
  const message = {
    key: { remoteJid: '22890000001@s.whatsapp.net', id: 'TEST-OVERSIZE-1', fromMe: false },
    message: { conversation: 'a'.repeat(4097) },
  } as WAMessage;
  try {
    await handleIncoming(socket, config, message);
  } finally {
    console.error = originalError;
    globalThis.fetch = originalFetch;
  }
  assert.equal(fetchCalls, 0);
  assert.equal(sent.length, 1);
  assert.ok(String(sent[0]?.text ?? '').includes('trop long'));
});
