import assert from 'node:assert/strict';
import test from 'node:test';
import type { WASocket } from '@whiskeysockets/baileys';
import { sendBaileysReply } from '../src/interactive.js';

test('sends Baileys interactive buttons and list, with text fallback', async () => {
  const relayed: unknown[] = [];
  const texts: unknown[] = [];
  const socket = {
    user: { id: '1' },
    relayMessage: async (...args: unknown[]) => { relayed.push(args); },
    sendMessage: async (...args: unknown[]) => { texts.push(args); },
  } as unknown as WASocket;

  await sendBaileysReply(socket, '22890000001@s.whatsapp.net', {
    kind: 'interactive',
    body: 'Que veux-tu faire ?',
    fallback_text: 'Que veux-tu faire ? 1. Vente 2. Dépense',
    interactive: { buttons: [{ id: 'confirm:abc12345:confirm', title: 'Confirmer' }] },
  });
  assert.equal(relayed.length, 1);
  assert.equal(texts.length, 0);

  await sendBaileysReply(socket, '22890000001@s.whatsapp.net', {
    kind: 'interactive',
    body: 'Menu',
    fallback_text: 'Menu texte 1. Vente',
    interactive: { sections: [{ title: 'Actions', rows: [{ id: 'menu:1', title: 'Vente' }] }], list_button: 'Voir' },
  });
  assert.equal(relayed.length, 2);

  await sendBaileysReply(socket, '22890000001@s.whatsapp.net', { kind: 'text', body: 'Simple' });
  assert.equal(texts.length, 1);
});

test('falls back to complete text when interactive relay fails', async () => {
  const texts: unknown[] = [];
  const socket = {
    user: { id: '1' },
    relayMessage: async () => { throw new Error('no'); },
    sendMessage: async (...args: unknown[]) => { texts.push(args); },
  } as unknown as WASocket;

  await sendBaileysReply(socket, '22890000001@s.whatsapp.net', {
    kind: 'interactive',
    body: 'Aperçu',
    fallback_text: 'Aperçu complet 1/2/3',
    interactive: { buttons: [{ id: 'confirm:abc12345:confirm', title: 'Confirmer' }] },
  });
  assert.equal(texts.length, 1);
});
