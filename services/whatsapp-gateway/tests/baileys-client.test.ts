import assert from 'node:assert/strict';
import test from 'node:test';
import { clearStalePairingIdentity } from '../src/baileys-client.js';

test('clears a provisional identity left by an interrupted pairing', () => {
  const creds = { registered: false, me: { id: '22873394050@s.whatsapp.net' }, pairingCode: 'ABCD1234' };
  assert.equal(clearStalePairingIdentity(creds), true);
  assert.deepEqual(creds, { registered: false });
});

test('keeps registered credentials and leaves clean unregistered credentials untouched', () => {
  const registered = { registered: true, me: { id: '22873394050@s.whatsapp.net' } };
  assert.equal(clearStalePairingIdentity(registered), false);
  assert.deepEqual(registered, { registered: true, me: { id: '22873394050@s.whatsapp.net' } });

  const fresh = { registered: false };
  assert.equal(clearStalePairingIdentity(fresh), false);
  assert.deepEqual(fresh, { registered: false });
});
