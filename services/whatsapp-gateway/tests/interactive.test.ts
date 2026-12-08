import assert from 'node:assert/strict';
import test from 'node:test';
import type { WASocket } from '@whiskeysockets/baileys';
import { sendBaileysReply, sendButtonTestVariants } from '../src/interactive.js';

type SendCall = [string, Record<string, unknown>];
type RelayCall = [string, Record<string, unknown>, unknown];

function makeSocket({ failRelay = false } = {}) {
  const calls: SendCall[] = [];
  const relayed: RelayCall[] = [];
  const socket = {
    user: { id: '22873394050:6@s.whatsapp.net', lid: '111222333@lid' },
    sendMessage: async (...args: unknown[]) => {
      calls.push(args as SendCall);
      return { key: { id: 'TXT-1', remoteJid: (args as SendCall)[0], fromMe: true } };
    },
    relayMessage: async (...args: unknown[]) => {
      relayed.push(args as RelayCall);
      if (failRelay) throw new Error('no');
    },
  } as unknown as WASocket;
  return { socket, calls, relayed };
}

function nativeFlowButtons(relayed: RelayCall[], index: number) {
  const message = relayed[index][1] as {
    interactiveMessage?: {
      nativeFlowMessage?: { buttons?: Array<{ name?: string; buttonParamsJson?: string }> };
    };
  };
  return message.interactiveMessage?.nativeFlowMessage?.buttons ?? [];
}

test('sends complete text first, then native buttons for choices or a native list', async () => {
  const { socket, calls, relayed } = makeSocket();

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
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0][1], { text: 'Aperçu complet 1. Confirmer 2. Modifier 3. Annuler' });
  assert.equal(relayed.length, 1);
  const quickReply = nativeFlowButtons(relayed, 0);
  assert.equal(quickReply[0]?.name, 'quick_reply');
  assert.deepEqual(JSON.parse(quickReply[0]?.buttonParamsJson ?? '{}'), {
    display_text: 'Confirmer',
    id: 'confirm:abc12345:confirm',
  });
  assert.deepEqual(JSON.parse(quickReply[1]?.buttonParamsJson ?? '{}'), {
    display_text: 'Annuler',
    id: 'confirm:abc12345:cancel',
  });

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
  assert.equal(calls.length, 2);
  assert.equal(relayed.length, 2);
  const listButtons = nativeFlowButtons(relayed, 1);
  assert.equal(listButtons[0]?.name, 'list_message');
  const listParams = JSON.parse(listButtons[0]?.buttonParamsJson ?? '{}') as {
    title?: string;
    sections?: Array<{ title?: string; rows?: Array<{ id?: string }> }>;
  };
  assert.equal(listParams.title, 'Voir');
  assert.equal(listParams.sections?.[0]?.rows?.[0]?.id, 'menu:1');

  await sendBaileysReply(socket, '22890000001@s.whatsapp.net', { kind: 'text', body: 'Simple' });
  assert.equal(calls.length, 3);
  assert.deepEqual(calls[2][1], { text: 'Simple' });
  assert.equal(relayed.length, 2);
});

test('button test variants send the four labelled shapes in order', async () => {
  const relayed: Array<[string, Record<string, unknown>]> = [];
  const sent: Array<[string, Record<string, unknown>]> = [];
  const socket = {
    user: { id: '22873394050:6@s.whatsapp.net' },
    relayMessage: async (...args: unknown[]) => { relayed.push(args as [string, Record<string, unknown>]); },
    sendMessage: async (...args: unknown[]) => {
      sent.push(args as [string, Record<string, unknown>]);
      return { key: { id: 'EVT-1' } };
    },
  } as unknown as WASocket;

  await sendButtonTestVariants(socket, '22890000001@s.whatsapp.net');

  assert.equal(relayed.length, 6);
  assert.ok(relayed[0][1].buttonsMessage, 'A: boutons classiques');
  assert.ok(relayed[1][1].templateMessage, 'B: modèle à boutons');
  assert.ok(relayed[2][1].listMessage, 'C: liste classique');
  assert.equal(sent.length, 3);
  assert.ok(sent[0][1].event, 'D: événement');
  assert.ok(relayed[3][1].interactiveMessage, 'E: bouton lien natif');
  assert.ok(relayed[4][1].templateMessage, 'F: modèle interactif');
  assert.ok(relayed[5][1].interactiveMessage, 'G: boutons sans en-tête');
  assert.ok(sent[1][1].forward, 'H: interactif via envoi normal (forward)');
  assert.ok(sent[2][1].forward, 'I: boutons classiques via envoi normal (forward)');
});

test('when the interactive relay fails, the complete text was already sent exactly once', async () => {
  const { socket, calls, relayed } = makeSocket({ failRelay: true });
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
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0][1], { text: 'Aperçu complet 1/2/3' });
  assert.equal(relayed.length, 1);
});
