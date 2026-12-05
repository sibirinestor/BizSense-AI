import assert from 'node:assert/strict';
import test from 'node:test';
import { loadConfig, requireEnabled } from '../src/config.js';
import { startBaileys } from '../src/baileys-client.js';

const valid = {
  FASTAPI_INTERNAL_URL: 'http://127.0.0.1:8000',
  FASTAPI_INTERNAL_TOKEN: 'x'.repeat(40),
  WHATSAPP_ALLOWED_NUMBERS: '22890000001',
  WHATSAPP_GATEWAY_ENABLED: 'false',
  WHATSAPP_QR_DISPLAY_ENABLED: 'false',
};

test('gateway defaults to disabled and rejects disabled start', async () => {
  const config = loadConfig(valid);
  assert.equal(config.enabled, false);
  assert.equal(config.qrDisplayEnabled, false);
  assert.throws(() => requireEnabled(config), /disabled/);
  await assert.rejects(startBaileys(config), /disabled/);
});

test('refuses invalid token, allowlist, and remote plaintext API URL', () => {
  assert.throws(() => loadConfig({ ...valid, FASTAPI_INTERNAL_TOKEN: 'short' }));
  assert.throws(() => loadConfig({ ...valid, WHATSAPP_ALLOWED_NUMBERS: '' }));
  assert.throws(() => loadConfig({ ...valid, FASTAPI_INTERNAL_URL: 'http://api.example.test' }));
});
