import assert from 'node:assert/strict';
import { createCipheriv, createHash, createHmac, randomBytes } from 'node:crypto';
import test from 'node:test';
import { proto } from '@whiskeysockets/baileys';
import { registerPoll, resolvePollVote } from '../src/poll-votes.js';

function hmacSign(data: Uint8Array, key: Uint8Array): Buffer {
  return createHmac('sha256', Buffer.from(key)).update(Buffer.from(data)).digest();
}

/** Chiffre un vote exactement comme le fait un client WhatsApp (inverse de decryptPollVote). */
function encryptVote(params: {
  pollId: string;
  pollEncKey: Uint8Array;
  creatorJid: string;
  voterJid: string;
  selectedTitle: string;
}) {
  const sign = Buffer.concat([
    Buffer.from(params.pollId),
    Buffer.from(params.creatorJid),
    Buffer.from(params.voterJid),
    Buffer.from('Poll Vote'),
    new Uint8Array([1]),
  ]);
  const key0 = hmacSign(params.pollEncKey, new Uint8Array(32));
  const decKey = hmacSign(sign, key0);
  const optionHash = createHash('sha256').update(Buffer.from(params.selectedTitle)).digest();
  const plain = proto.Message.PollVoteMessage.encode(
    proto.Message.PollVoteMessage.create({ selectedOptions: [optionHash] }),
  ).finish();
  const iv = randomBytes(12);
  const cipher = createCipheriv('aes-256-gcm', Buffer.from(decKey), Buffer.from(iv));
  cipher.setAAD(Buffer.from(`${params.pollId}\u0000${params.voterJid}`));
  const encPayload = Buffer.concat([cipher.update(Buffer.from(plain)), cipher.final(), cipher.getAuthTag()]);
  return { encPayload: new Uint8Array(encPayload), encIv: new Uint8Array(iv) };
}

test('decrypts a poll vote and maps it to the backend action id', () => {
  const encKey = randomBytes(32);
  const pollId = 'POLLROUNDTRIP1';
  const creator = '22873394050@s.whatsapp.net';
  const voter = '22898664848@s.whatsapp.net';
  registerPoll(pollId, {
    encKey,
    creatorJids: [creator],
    choices: [
      { id: 'lang:fr', title: 'Français' },
      { id: 'lang:en', title: 'English' },
    ],
  });
  const vote = encryptVote({ pollId, pollEncKey: encKey, creatorJid: creator, voterJid: voter, selectedTitle: 'English' });
  assert.equal(resolvePollVote(pollId, vote, [voter])?.id, 'lang:en');

  // Mauvais votant : jamais de devinette.
  assert.equal(resolvePollVote(pollId, vote, ['22890000001@s.whatsapp.net']), null);
  // Sondage inconnu (redémarrage gateway) : null, pas d'invention.
  assert.equal(resolvePollVote('INCONNU', vote, [voter]), null);
});

test('resolves votes signed with a LID voter identity among candidates', () => {
  const encKey = randomBytes(32);
  const pollId = 'POLLROUNDTRIP2';
  const creator = '22873394050@s.whatsapp.net';
  const voterLid = '555444333@lid';
  registerPoll(pollId, {
    encKey,
    creatorJids: [creator],
    choices: [
      { id: 'remind:on', title: 'Activer les rappels' },
      { id: 'remind:off', title: 'Désactiver les rappels' },
    ],
  });
  const vote = encryptVote({ pollId, pollEncKey: encKey, creatorJid: creator, voterJid: voterLid, selectedTitle: 'Activer les rappels' });
  assert.equal(
    resolvePollVote(pollId, vote, ['22898664848@s.whatsapp.net', voterLid])?.id,
    'remind:on',
  );
});
