import assert from 'node:assert/strict';
import test from 'node:test';
import type { WASocket } from '@whiskeysockets/baileys';
import { sendBaileysReply } from '../src/interactive.js';

type RelayCall = [string, Record<string, unknown>, unknown];

function readNativeFlow(relayed: RelayCall[], index: number) {
  const message = relayed[index][1] as {
    interactiveMessage?: { nativeFlowMessage?: { buttons?: Array<{ name?: string; buttonParamsJson?: string }> } };
  };
  return message.interactiveMessage?.nativeFlowMessage?.buttons ?? [];
}

test('sends complete text first, then modern nativeFlow buttons and list', async () => {
  const relayed: RelayCall[] = [];
  const texts: unknown[][] = [];
  const socket = {
    user: { id: '1' },
    relayMessage: async (...args: unknown[]) => { relayed.push(args as RelayCall); },
    sendMessage: async (...args: unknown[]) => { texts.push(args); },
  } as unknown as WASocket;

  await sendBaileysReply(socket, '22890000001@s.whatsapp.net', {
    kind: 'interactive',
    body: 'Que veux-tu faire ?',
    fallback_text: 'Que veux-tu faire ? 1. Vente 2. Dépense',
    interactive: { buttons: [{ id: 'confirm:abc12345:confirm', title: 'Confirmer' }] },
  });
  // Texte complet d'abord (toujours visible), puis boutons nativeFlow.
  assert.equal(texts.length, 1);
  assert.equal(relayed.length, 1);
  const quickReply = readNativeFlow(relayed, 0);
  assert.equal(quickReply[0]?.name, 'quick_reply');
  assert.deepEqual(JSON.parse(quickReply[0]?.buttonParamsJson ?? '{}'), {
    display_text: 'Confirmer',
    id: 'confirm:abc12345:confirm',
  });

  await sendBaileysReply(socket, '22890000001@s.whatsapp.net', {
    kind: 'interactive',
    body: 'Menu',
    fallback_text: 'Menu texte 1. Vente',
    interactive: { sections: [{ title: 'Actions', rows: [{ id: 'menu:1', title: 'Vente' }] }], list_button: 'Voir' },
  });
  assert.equal(texts.length, 2);
  assert.equal(relayed.length, 2);
  const listButtons = readNativeFlow(relayed, 1);
  assert.equal(listButtons[0]?.name, 'list_message');
  const listParams = JSON.parse(listButtons[0]?.buttonParamsJson ?? '{}') as {
    title?: string;
    sections?: Array<{ title?: string; rows?: Array<{ id?: string }> }>;
  };
  assert.equal(listParams.title, 'Voir');
  assert.equal(listParams.sections?.[0]?.rows?.[0]?.id, 'menu:1');

  await sendBaileysReply(socket, '22890000001@s.whatsapp.net', { kind: 'text', body: 'Simple' });
  assert.equal(texts.length, 3);
});

test('when interactive relay fails, the complete text was already sent exactly once', async () => {
  const texts: unknown[][] = [];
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
  assert.deepEqual(texts[0][1], { text: 'Aperçu complet 1/2/3' });
});
