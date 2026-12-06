import assert from 'node:assert/strict';
import test from 'node:test';
import { isUnvalidatedCreds } from '../src/session-backup.js';

const json = (value: unknown) => JSON.stringify(value);

test('flags provisional pairing credentials that must never overwrite a backup', () => {
  // Pairing code requested, phone has not validated yet.
  assert.equal(
    isUnvalidatedCreds(json({
      registered: false,
      pairingCode: 'ABCD1234',
      me: { id: '22873394050@s.whatsapp.net', name: '~' },
    })),
    true,
  );
  // Fresh keys before any pairing attempt.
  assert.equal(isUnvalidatedCreds(json({ registered: false })), false);
  assert.equal(
    isUnvalidatedCreds(json({ registered: false, pairingCode: 'ABCD1234' })),
    true,
  );
  // Stale account kept from a previous session but provisional "~" identity.
  assert.equal(
    isUnvalidatedCreds(json({
      registered: false,
      account: { signature: 'stale' },
      pairingCode: 'WXYZ9876',
      me: { id: '22873394050@s.whatsapp.net', name: '~' },
    })),
    true,
  );
});

test('accepts validated credentials (QR account identity or registered code pairing)', () => {
  // QR-validated: signed account identity with the real me.
  assert.equal(
    isUnvalidatedCreds(json({
      registered: false,
      account: { signature: 'signed-device-identity' },
      me: { id: '22873394050@s.whatsapp.net', name: 'BizSense', lid: '12345@lid' },
    })),
    false,
  );
  // Code-validated: Baileys sets registered=true on companion finish.
  assert.equal(
    isUnvalidatedCreds(json({
      registered: true,
      me: { id: '22873394050@s.whatsapp.net', name: '~' },
    })),
    false,
  );
  // Malformed content is not classified; the JSON.parse guard handles it.
  assert.equal(isUnvalidatedCreds('not json'), false);
});
