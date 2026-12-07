import assert from 'node:assert/strict';
import test from 'node:test';
import type { WASocket } from '@whiskeysockets/baileys';
import { sendBaileysReply } from '../src/interactive.js';
import { hasPoll } from '../src/poll-votes.js';

type SendCall = [string, Record<string, unknown>];

function makeSocket({ failPoll = false } = {}) {
  const calls: SendCall[] = [];
  const socket = {
    user: { id: '22873394050:6@s.whatsapp.net', lid: '111222333@lid' },
    sendMessage: async (...args: unknown[]) => {
      const [jid, content] = args as SendCall;
      calls.push([jid, content]);
      const poll = (content as { poll?: { messageSecret?: Uint8Array } }).poll;
      if (poll) {
        if (failPoll) throw new Error('no');
        return {
          key: { id: 'POLL-1', remoteJid: jid, fromMe: true },
          message: { messageContextInfo: { messageSecret: poll.messageSecret } },
        };
      }
      return { key: { id: 'TXT-1', remoteJid: jid, fromMe: true } };
    },
    relayMessage: async () => { throw new Error('relay must not be used for polls'); },
  } as unknown as WASocket;
  return { socket, calls };
}

test('sends complete text first, then a poll voters can tap', async () => {
  const { socket, calls } = makeSocket();

  await sendBaileysReply(socket, '22890000001@s.whatsapp.net', {
    kind: 'interactive',
    body: 'Aperçu de la vente',
    fallback_text: 'Aperçu complet 1. Confirmer 2. Modifier 3. Annuler',
    interactive: {
      buttons: [
        { id: 'confirm:abc12345:confirm', title: 'Confirmer' },
        { id: 'confirm:abc12345:cancel', title: 'Annuler' },
      ],
    },
  });
  assert.equal(calls.length, 2);
  assert.deepEqual(calls[0][1], { text: 'Aperçu complet 1. Confirmer 2. Modifier 3. Annuler' });
  const poll = (calls[1][1] as { poll: { name: string; values: string[]; selectableCount: number } }).poll;
  assert.equal(poll.name, 'Aperçu de la vente');
  assert.deepEqual(poll.values, ['Confirmer', 'Annuler']);
  assert.equal(poll.selectableCount, 1);
  assert.equal(hasPoll('POLL-1'), true);

  await sendBaileysReply(socket, '22890000001@s.whatsapp.net', {
    kind: 'interactive',
    body: 'Que veux-tu faire ?',
    fallback_text: 'Menu texte 1. Vente 2. Dépense',
    interactive: {
      sections: [{
        title: 'Actions',
        rows: [
          { id: 'menu:1', title: 'Vente' },
          { id: 'menu:2', title: 'Dépense' },
        ],
      }],
      list_button: 'Voir',
    },
  });
  assert.equal(calls.length, 4);
  const listPoll = (calls[3][1] as { poll: { name: string; values: string[] } }).poll;
  assert.equal(listPoll.name, 'Que veux-tu faire ?');
  assert.deepEqual(listPoll.values, ['Vente', 'Dépense']);

  await sendBaileysReply(socket, '22890000001@s.whatsapp.net', { kind: 'text', body: 'Simple' });
  assert.equal(calls.length, 5);
  assert.deepEqual(calls[4][1], { text: 'Simple' });
});

test('when the poll send fails, the complete text was already sent', async () => {
  const { socket, calls } = makeSocket({ failPoll: true });
  await sendBaileysReply(socket, '22890000001@s.whatsapp.net', {
    kind: 'interactive',
    body: 'Aperçu',
    fallback_text: 'Aperçu complet 1/2/3',
    interactive: {
      buttons: [
        { id: 'confirm:abc12345:confirm', title: 'Confirmer' },
        { id: 'confirm:abc12345:cancel', title: 'Annuler' },
      ],
    },
  });
  assert.equal(calls.length, 2);
  assert.deepEqual(calls[0][1], { text: 'Aperçu complet 1/2/3' });
});
