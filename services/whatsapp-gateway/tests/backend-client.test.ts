import assert from 'node:assert/strict';
import test from 'node:test';
import { sendTurn } from '../src/backend-client.js';
import { loadConfig } from '../src/config.js';

const config = loadConfig({
  FASTAPI_INTERNAL_URL: 'http://127.0.0.1:8000',
  FASTAPI_INTERNAL_TOKEN: 'x'.repeat(40),
  WHATSAPP_ALLOWED_NUMBERS: '22890000001',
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
