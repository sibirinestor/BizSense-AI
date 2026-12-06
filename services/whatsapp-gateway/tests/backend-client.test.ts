import assert from 'node:assert/strict';
import test from 'node:test';
import { sendAudioTurn, sendTurn } from '../src/backend-client.js';
import { loadConfig } from '../src/config.js';

const config = loadConfig({
  FASTAPI_INTERNAL_URL: 'http://127.0.0.1:8000',
  FASTAPI_INTERNAL_TOKEN: 'x'.repeat(40),
  WHATSAPP_ALLOWED_NUMBERS: '22890000001',
});

test('propagates backend duplicate flag and parses messages', async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response(
    JSON.stringify({ messages: [], duplicate: true }),
    { status: 200, headers: { 'content-type': 'application/json' } },
  );
  try {
    const result = await sendTurn(config, { from_number: '22890000001', external_message_id: 'BAE5-duplicate-001', text: 'Bonjour' });
    assert.equal(result.duplicate, true);
    assert.deepEqual(result.messages, []);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('sends internal token header and text payload to FastAPI', async () => {
  const originalFetch = globalThis.fetch;
  let captured: { url: string; init: RequestInit } | undefined;
  globalThis.fetch = async (url: string | URL | Request, init?: RequestInit) => {
    captured = { url: String(url), init: init ?? {} };
    return new Response(JSON.stringify({ messages: [{ kind: 'text', body: 'OK' }] }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    });
  };
  try {
    const result = await sendTurn(config, { from_number: '22890000001', external_message_id: 'BAE5-turn-001', text: 'Vendu 25000' });
    assert.equal(result.messages[0]?.body, 'OK');
    assert.equal(captured?.url, 'http://127.0.0.1:8000/api/internal/whatsapp/turn');
    assert.equal((captured?.init.headers as Record<string, string>)['x-bizsense-internal-token'], 'x'.repeat(40));
    assert.deepEqual(JSON.parse(String(captured?.init.body)), {
      from_number: '22890000001', external_message_id: 'BAE5-turn-001', text: 'Vendu 25000',
    });
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('sendAudioTurn posts multipart audio to the audio-turn endpoint with token', async () => {
  const originalFetch = globalThis.fetch;
  let captured: { url: string; init: RequestInit } | undefined;
  globalThis.fetch = async (url: string | URL | Request, init?: RequestInit) => {
    captured = { url: String(url), init: init ?? {} };
    return new Response(
      JSON.stringify({ messages: [{ kind: 'text', body: 'Aperçu vocal OK' }] }),
      { status: 200, headers: { 'content-type': 'application/json' } },
    );
  };
  try {
    const result = await sendAudioTurn(config, {
      from_number: '22890000001',
      external_message_id: 'BAE5-audio-0001',
      audio: new Uint8Array([1, 2, 3, 4]),
      mimeType: 'audio/ogg; codecs=opus',
      durationSeconds: 4,
    });
    assert.equal(result.messages[0]?.body, 'Aperçu vocal OK');
    assert.equal(captured?.url, 'http://127.0.0.1:8000/api/internal/whatsapp/audio-turn');
    assert.equal((captured?.init.headers as Record<string, string>)['x-bizsense-internal-token'], 'x'.repeat(40));
    const body = captured?.init.body as FormData;
    assert.equal(body.get('from_number'), '22890000001');
    assert.equal(body.get('external_message_id'), 'BAE5-audio-0001');
    assert.equal(body.get('media_duration_seconds'), '4');
    const file = body.get('audio') as Blob;
    assert.equal(file.type, 'audio/ogg');
    assert.equal(file.size, 4);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('backend network failure is surfaced without retry', async () => {
  const originalFetch = globalThis.fetch;
  let attempts = 0;
  globalThis.fetch = async () => {
    attempts += 1;
    throw new TypeError('simulated network failure');
  };
  try {
    await assert.rejects(
      sendTurn(config, { from_number: '22890000001', external_message_id: 'BAE5-network-001', text: 'Bonjour' }),
    );
    assert.equal(attempts, 1);
  } finally {
    globalThis.fetch = originalFetch;
  }
});
