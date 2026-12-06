import assert from 'node:assert/strict';
import test from 'node:test';
import { clearStalePairingIdentity, isRecentAppendMessage } from '../src/baileys-client.js';

test('clears a provisional identity left by an interrupted pairing', () => {
  const creds = { registered: false, me: { id: '22873394050@s.whatsapp.net' }, pairingCode: 'ABCD1234' };
  assert.equal(clearStalePairingIdentity(creds), true);
  assert.deepEqual(creds, { registered: false });
});

test('keeps a QR-paired session (registered=false but account present), dropping only the stale code', () => {
  // Baileys' QR validation stores the signed account identity and the real
  // `me` without setting `registered`; clearing `me` here would destroy a
  // valid persisted session on every restart.
  const creds = {
    registered: false,
    account: { signature: 'signed-device-identity' },
    me: { id: '22873394050@s.whatsapp.net', name: 'BizSense', lid: '12345@lid' },
    pairingCode: 'ABCD1234',
  };
  assert.equal(clearStalePairingIdentity(creds), true);
  assert.deepEqual(creds, {
    registered: false,
    account: { signature: 'signed-device-identity' },
    me: { id: '22873394050@s.whatsapp.net', name: 'BizSense', lid: '12345@lid' },
  });

  const clean = {
    registered: false,
    account: { signature: 'signed-device-identity' },
    me: { id: '22873394050@s.whatsapp.net', name: 'BizSense' },
  };
  assert.equal(clearStalePairingIdentity(clean), false);
  assert.deepEqual(clean.me, { id: '22873394050@s.whatsapp.net', name: 'BizSense' });
});

test('clears a provisional "~" identity even when a stale account field remains', () => {
  const creds = {
    registered: false,
    account: { signature: 'stale' },
    me: { id: '22873394050@s.whatsapp.net', name: '~' },
    pairingCode: 'WXYZ9876',
  };
  assert.equal(clearStalePairingIdentity(creds), true);
  assert.deepEqual(creds, { registered: false, account: { signature: 'stale' } });
});

test('keeps registered credentials and leaves clean unregistered credentials untouched', () => {
  const registered = { registered: true, me: { id: '22873394050@s.whatsapp.net' } };
  assert.equal(clearStalePairingIdentity(registered), false);
  assert.deepEqual(registered, { registered: true, me: { id: '22873394050@s.whatsapp.net' } });

  const fresh = { registered: false };
  assert.equal(clearStalePairingIdentity(fresh), false);
  assert.deepEqual(fresh, { registered: false });
});

test('replays only recent append (history-sync) messages after reconnect', () => {
  const now = 1_700_000_100_000;
  const recent = { messageTimestamp: now / 1000 - 120 };
  const old = { messageTimestamp: now / 1000 - 3600 };
  const longLike = { messageTimestamp: { toString: () => String(now / 1000 - 30) } };
  assert.equal(isRecentAppendMessage(recent, now), true);
  assert.equal(isRecentAppendMessage(longLike, now), true);
  assert.equal(isRecentAppendMessage(old, now), false);
  assert.equal(isRecentAppendMessage({ messageTimestamp: undefined }, now), false);
  assert.equal(isRecentAppendMessage({}, now), false);
});
