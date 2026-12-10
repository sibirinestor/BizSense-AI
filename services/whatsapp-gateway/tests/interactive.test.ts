import assert from 'node:assert/strict';
import test from 'node:test';
import type { WASocket } from '@whiskeysockets/baileys';
import { sendBaileysReply, sendButtonTestVariants } from '../src/interactive.js';

type SendCall = [string, Record<string, unknown>];
type RelayCall = [string, Record<string, unknown>, unknown];

function makeSocket({ failRelay = false } = {}) {
  const calls: SendCall[] = [];
  const attemptedInteractive: SendCall[] = [];
  const relayed: RelayCall[] = [];
  const socket = {
    user: { id: '22873394050:6@s.whatsapp.net', lid: '111222333@lid' },
    sendMessage: async (...args: unknown[]) => {
      const content = args[1] as Record<string, unknown>;
      if (!('text' in content)) attemptedInteractive.push(args as SendCall);
      if (failRelay && !('text' in content)) throw new Error('no');
      calls.push(args as SendCall);
      return { key: { id: 'TXT-1', remoteJid: (args as SendCall)[0], fromMe: true } };
    },
    relayMessage: async (...args: unknown[]) => {
      relayed.push(args as RelayCall);
      if (failRelay) throw new Error('no');
    },
  } as unknown as WASocket;
  return { socket, calls, attemptedInteractive, relayed };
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
  const rendered = calls[1][1].interactive as {
    nativeFlow?: { buttons?: Array<{ type?: string; id?: string; text?: string }> };
  };
  const quickReply = rendered.nativeFlow?.buttons ?? [];
  assert.equal(quickReply[0]?.type, 'quick_reply');
  assert.deepEqual(quickReply[0], { type: 'quick_reply', id: 'confirm:abc12345:confirm', text: 'Confirmer' });
  assert.deepEqual(quickReply[1], { type: 'quick_reply', id: 'confirm:abc12345:cancel', text: 'Annuler' });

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
  const listParams = calls[3][1].list as {
    buttonText?: string;
    sections?: Array<{ title?: string; rows?: Array<{ id?: string }> }>;
  };
  assert.equal(listParams.buttonText, 'Voir');
  assert.equal(listParams.sections?.[0]?.rows?.[0]?.id, 'menu:1');

  await sendBaileysReply(socket, '22890000001@s.whatsapp.net', { kind: 'text', body: 'Simple' });
  assert.equal(calls.length, 5);
  assert.deepEqual(calls[4][1], { text: 'Simple' });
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

test('native quick replies use Baileys interactive rendering without losing action ids', async () => {
  const { socket, calls, relayed } = makeSocket();
  const buttons = [
    { id: 'confirm:abc12345:confirm', title: 'Confirmer' },
    { id: 'confirm:abc12345:modify', title: 'Modifier' },
    { id: 'confirm:abc12345:cancel', title: 'Annuler' },
  ];

  await sendBaileysReply(socket, '22890000001@s.whatsapp.net', {
    kind: 'interactive',
    body: '🧾 Nouvelle vente\n\nMontant : 25 000 FCFA',
    fallback_text: 'Confirmer / Modifier / Annuler',
    interactive: { header: 'Nouvelle vente', footer: 'BizSense AI', buttons },
  });

  const interactiveCall = calls.find((call) => 'interactive' in call[1]);
  assert.ok(interactiveCall, 'Baileys sendMessage must receive interactive content');
  const interactive = interactiveCall[1].interactive as {
    body?: string;
    header?: { title?: string };
    footer?: string;
    nativeFlow?: { buttons?: Array<{ type?: string; id?: string; text?: string }> };
  };
  assert.equal(interactive.body, '🧾 Nouvelle vente\n\nMontant : 25 000 FCFA');
  assert.deepEqual(interactive.header, { title: 'Nouvelle vente' });
  assert.equal(interactive.footer, 'BizSense AI');
  assert.deepEqual(
    interactive.nativeFlow?.buttons,
    buttons.map((button) => ({ type: 'quick_reply', id: button.id, text: button.title })),
  );
  assert.equal(relayed.some((call) => call[1].interactiveMessage), false);
});

test('native lists use Baileys list rendering with stable row ids', async () => {
  const { socket, calls, relayed } = makeSocket();
  const sections = [{
    title: 'Actions',
    rows: [
      { id: 'menu:1', title: 'Enregistrer une vente', description: 'Exemple' },
      { id: 'menu:2', title: 'Enregistrer une dépense' },
    ],
  }];

  await sendBaileysReply(socket, '22890000001@s.whatsapp.net', {
    kind: 'interactive',
    body: 'Que veux-tu faire ?',
    fallback_text: 'Menu texte',
    interactive: { list_button: 'Voir les options', header: 'Menu', footer: 'BizSense AI', sections },
  });

  const listCall = calls.find((call) => 'list' in call[1]);
  assert.ok(listCall, 'Baileys sendMessage must receive list content');
  const list = listCall[1].list as {
    body?: string;
    buttonText?: string;
    title?: string;
    footer?: string;
    sections?: Array<{ title?: string; rows?: Array<{ id?: string; title?: string; description?: string }> }>;
  };
  assert.equal(list.body, 'Que veux-tu faire ?');
  assert.equal(list.buttonText, 'Voir les options');
  assert.equal(list.title, 'Menu');
  assert.equal(list.footer, 'BizSense AI');
  assert.deepEqual(list.sections, sections);
  assert.equal(relayed.some((call) => call[1].listMessage || call[1].interactiveMessage), false);
});

test('when the interactive relay fails, the complete text was already sent exactly once', async () => {
  const { socket, calls, attemptedInteractive, relayed } = makeSocket({ failRelay: true });
  const originalConsoleError = console.error;
  console.error = () => {};
  try {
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
  } finally {
    console.error = originalConsoleError;
  }
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0][1], { text: 'Aperçu complet 1/2/3' });
  assert.equal(attemptedInteractive.length, 1);
  assert.equal(relayed.length, 0);
});

test('rendering diagnostics count structure without leaking message data', async () => {
  const originalDebug = process.env.WHATSAPP_GATEWAY_DEBUG;
  const originalInfo = console.info;
  const lines: string[] = [];
  const sensitive = [
    'BODY-SENSITIVE', 'TITLE-SENSITIVE', 'ROW-SENSITIVE', 'menu:1',
    '22890000001@s.whatsapp.net', '22890000001', 'SECRET-SENSITIVE',
  ];
  process.env.WHATSAPP_GATEWAY_DEBUG = 'true';
  console.info = (value: string) => { lines.push(value); };
  const socket = {
    sendMessage: async () => ({
      message: {
        listMessage: { listType: 1 },
        messageContextInfo: { messageSecret: new Uint8Array(32) },
      },
    }),
  } as unknown as WASocket;
  try {
    await sendBaileysReply(socket, '22890000001@s.whatsapp.net', {
      kind: 'interactive',
      body: 'BODY-SENSITIVE',
      fallback_text: 'TITLE-SENSITIVE',
      interactive: {
        list_button: 'TITLE-SENSITIVE',
        sections: [{ title: 'TITLE-SENSITIVE', rows: [{ id: 'menu:1', title: 'ROW-SENSITIVE' }] }],
      },
    });
  } finally {
    console.info = originalInfo;
    if (originalDebug === undefined) delete process.env.WHATSAPP_GATEWAY_DEBUG;
    else process.env.WHATSAPP_GATEWAY_DEBUG = originalDebug;
  }

  const diagnostic = lines.filter((line) => line.startsWith('[DEBUG-BUTTONS]')).join('\n');
  assert.ok(diagnostic.includes('[DEBUG-BUTTONS] reply_received'));
  assert.ok(diagnostic.includes('[DEBUG-BUTTONS] interactive_send_called'));
  assert.ok(diagnostic.includes('[DEBUG-BUTTONS] interactive_send_accepted'));
  assert.ok(diagnostic.includes('"renderType":"list"'));
  assert.ok(diagnostic.includes('"sections":1'));
  assert.ok(diagnostic.includes('"rows":1'));
  assert.ok(diagnostic.includes('"idsPresent":true'));
  assert.ok(diagnostic.includes('"sendMessageAccepted":true'));
  assert.ok(diagnostic.includes('"bizPresent":true'));
  assert.ok(diagnostic.includes('"bizChildTag":"list"'));
  assert.ok(diagnostic.includes('"bizType":"single_select"'));
  assert.ok(diagnostic.includes('"messageSecretLength":32'));
  for (const value of sensitive) assert.ok(!diagnostic.includes(value), `sensitive value leaked: ${value}`);
});
