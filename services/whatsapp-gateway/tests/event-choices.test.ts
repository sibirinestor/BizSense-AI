import assert from 'node:assert/strict';
import { createCipheriv, createHmac, randomBytes } from 'node:crypto';
import test from 'node:test';
import { proto } from '@whiskeysockets/baileys';
import { registerEventChoice, resolveEventResponse } from '../src/event-choices.js';

function hmacSign(data: Uint8Array, key: Uint8Array): Buffer {
  return createHmac('sha256', Buffer.from(key)).update(Buffer.from(data)).digest();
}

/** Chiffre une réponse événement comme le fait un client WhatsApp (inverse de decryptEventResponse). */
function encryptEventResponse(params: {
  eventId: string;
  encKey: Uint8Array;
  creatorJid: string;
  responderJid: string;
  response: number;
}) {
  const sign = Buffer.concat([
    Buffer.from(params.eventId),
    Buffer.from(params.creatorJid),
    Buffer.from(params.responderJid),
    Buffer.from('Event Response'),
    new Uint8Array([1]),
  ]);
  const key0 = hmacSign(params.encKey, new Uint8Array(32));
  const decKey = hmacSign(sign, key0);
  const plain = proto.Message.EventResponseMessage.encode(
    proto.Message.EventResponseMessage.create({ response: params.response }),
  ).finish();
  const iv = randomBytes(12);
  const cipher = createCipheriv('aes-256-gcm', Buffer.from(decKey), Buffer.from(iv));
  cipher.setAAD(Buffer.from(`${params.eventId}\u0000${params.responderJid}`));
  const encPayload = Buffer.concat([cipher.update(Buffer.from(plain)), cipher.final(), cipher.getAuthTag()]);
  return { encPayload: new Uint8Array(encPayload), encIv: new Uint8Array(iv) };
}

const CHOICES = [
  { id: 'confirm:abc12345:confirm', title: 'Confirmer' },
  { id: 'confirm:abc12345:modify', title: 'Modifier' },
  { id: 'confirm:abc12345:cancel', title: 'Annuler' },
];

test('decrypts event responses and maps them in order to the choices', () => {
  const encKey = randomBytes(32);
  const eventId = 'EVENTROUNDTRIP1';
  const creator = '22873394050@s.whatsapp.net';
  const responder = '22898664848@s.whatsapp.net';
  registerEventChoice(eventId, { encKey, creatorJids: [creator], choices: CHOICES });

  // 1 = GOING (premier bouton), 3 = MAYBE (deuxième), 2 = NOT_GOING (troisième).
  for (const [response, expectedId] of [
    [1, 'confirm:abc12345:confirm'],
    [3, 'confirm:abc12345:modify'],
    [2, 'confirm:abc12345:cancel'],
  ] as const) {
    const enc = encryptEventResponse({ eventId, encKey, creatorJid: creator, responderJid: responder, response });
    assert.equal(resolveEventResponse(eventId, enc, [responder])?.id, expectedId);
  }

  // Mauvais répondant : jamais de devinette.
  const enc = encryptEventResponse({ eventId, encKey, creatorJid: creator, responderJid: responder, response: 1 });
  assert.equal(resolveEventResponse(eventId, enc, ['22890000001@s.whatsapp.net']), null);
});

test('with two choices, the last button maps to the last choice and the middle is ignored', () => {
  const encKey = randomBytes(32);
  const eventId = 'EVENTROUNDTRIP2';
  const creator = '22873394050@s.whatsapp.net';
  const responder = '22898664848@s.whatsapp.net';
  registerEventChoice(eventId, {
    encKey,
    creatorJids: [creator],
    choices: [
      { id: 'confirm:xyz98765:confirm', title: 'Confirmer' },
      { id: 'confirm:xyz98765:cancel', title: 'Annuler' },
    ],
  });
  const notGoing = encryptEventResponse({ eventId, encKey, creatorJid: creator, responderJid: responder, response: 2 });
  assert.equal(resolveEventResponse(eventId, notGoing, [responder])?.id, 'confirm:xyz98765:cancel');
  const maybe = encryptEventResponse({ eventId, encKey, creatorJid: creator, responderJid: responder, response: 3 });
  assert.equal(resolveEventResponse(eventId, maybe, [responder]), null);
});
