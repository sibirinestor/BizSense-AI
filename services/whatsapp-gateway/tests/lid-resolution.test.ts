import assert from 'node:assert/strict';
import { test } from 'node:test';
import { withResolvedPhoneJid } from '../src/message-handler.js';
import type { WASocket, WAMessage } from '@whiskeysockets/baileys';

function lidMessage(alt?: string): WAMessage {
  return {
    key: {
      remoteJid: '123456789012345@lid',
      remoteJidAlt: alt ?? null,
      fromMe: false,
      id: 'lid-msg-1',
    },
    message: { conversation: 'Bonjour' },
  } as WAMessage;
}

function fakeSocket(pn: string | null): WASocket {
  return {
    signalRepository: {
      lidMapping: {
        getPNForLID: async () => pn,
      },
    },
  } as unknown as WASocket;
}

test('LID-only sender resolves to its phone JID alt', async () => {
  const resolved = await withResolvedPhoneJid(fakeSocket('22890000099@s.whatsapp.net'), lidMessage());
  assert.equal(resolved.key?.remoteJidAlt, '22890000099@s.whatsapp.net');
  assert.equal(resolved.key?.remoteJid, '123456789012345@lid');
});

test('LID sender without mapping stays unchanged', async () => {
  const original = lidMessage();
  const resolved = await withResolvedPhoneJid(fakeSocket(null), original);
  assert.equal(resolved.key?.remoteJidAlt, null);
});

test('message already carrying a phone alt is untouched', async () => {
  const original = lidMessage('22890000099@s.whatsapp.net');
  const resolved = await withResolvedPhoneJid(fakeSocket(null), original);
  assert.equal(resolved, original);
});
