import assert from 'node:assert/strict';
import test from 'node:test';
import { allowedPrivateAudioMessage, allowedPrivateEventResponseMessage, allowedPrivatePollVoteMessage, allowedPrivateTextMessage, allowedPrivateDocumentMessage, oversizePrivateTextMessage } from '../src/security.js';

const allowlist = new Set(['22890000001']);
const event = (remoteJid: string, fromMe = false) => ({
  key: { remoteJid, fromMe, id: 'BAE5-message-0001' },
  message: { conversation: 'Bonjour' },
});

test('accepts allowlisted private text only', () => {
  assert.deepEqual(allowedPrivateTextMessage(event('22890000001@s.whatsapp.net'), allowlist), {
    sender: '22890000001', text: 'Bonjour', id: 'BAE5-message-0001',
    replyJid: '22890000001@s.whatsapp.net',
  });
  assert.equal(allowedPrivateTextMessage(event('22890000002@s.whatsapp.net'), allowlist), null);
  assert.equal(allowedPrivateTextMessage(event('123@g.us'), allowlist), null);
  assert.equal(allowedPrivateTextMessage(event('22890000001@s.whatsapp.net', true), allowlist), null);
});

test('accepts an allowlisted phone number carried in remoteJidAlt for LID chats', () => {
  assert.deepEqual(allowedPrivateTextMessage({
    key: {
      remoteJid: '123456789012345@lid',
      remoteJidAlt: '22890000001@s.whatsapp.net',
      fromMe: false,
      id: 'BAE5-message-0002',
    },
    message: { conversation: 'Bonjour' },
  }, allowlist), {
    sender: '22890000001', text: 'Bonjour', id: 'BAE5-message-0002',
    replyJid: '123456789012345@lid',
  });
});

test('rejects conflicting phone identities and group conversations', () => {
  assert.equal(allowedPrivateTextMessage({
    key: {
      remoteJid: '22890000002@s.whatsapp.net',
      remoteJidAlt: '22890000001@s.whatsapp.net',
      fromMe: false,
      id: 'BAE5-message-0003',
    },
    message: { conversation: 'Bonjour' },
  }, allowlist), null);
  assert.equal(allowedPrivateTextMessage({
    key: {
      remoteJid: '123456789012345@g.us',
      remoteJidAlt: '22890000001@s.whatsapp.net',
      fromMe: false,
      id: 'BAE5-message-0004',
    },
    message: { conversation: 'Bonjour' },
  }, allowlist), null);
});

test('rejects empty, non-text, and oversized messages', () => {
  assert.equal(allowedPrivateTextMessage({ ...event('22890000001@s.whatsapp.net'), message: {} }, allowlist), null);
  assert.equal(allowedPrivateTextMessage({ ...event('22890000001@s.whatsapp.net'), message: { conversation: ' '.repeat(2) } }, allowlist), null);
  assert.equal(allowedPrivateTextMessage({ ...event('22890000001@s.whatsapp.net'), message: { conversation: 'x'.repeat(4097) } }, allowlist), null);
});


test('accepts interactive button and list replies as text', () => {
  assert.deepEqual(allowedPrivateTextMessage({
    key: { remoteJid: '22890000001@s.whatsapp.net', fromMe: false, id: 'BAE5-button-0001' },
    message: { buttonsResponseMessage: { selectedButtonId: 'confirm:abc12345:confirm', selectedDisplayText: 'Confirmer' } },
  }, allowlist), {
    sender: '22890000001', text: 'confirm:abc12345:confirm', id: 'BAE5-button-0001',
    replyJid: '22890000001@s.whatsapp.net',
  });

  assert.deepEqual(allowedPrivateTextMessage({
    key: { remoteJid: '22890000001@s.whatsapp.net', fromMe: false, id: 'BAE5-list-0001' },
    message: { listResponseMessage: { singleSelectReply: { selectedRowId: 'menu:1' }, title: 'Enregistrer une vente' } },
  }, allowlist), {
    sender: '22890000001', text: 'menu:1', id: 'BAE5-list-0001',
    replyJid: '22890000001@s.whatsapp.net',
  });
});

test('accepts rendered template + native-flow replies with stable action ids', () => {
  const sender = { remoteJid: '22890000001@s.whatsapp.net', fromMe: false };
  assert.equal(allowedPrivateTextMessage({
    key: { ...sender, id: 'BAE5-template-0001' },
    message: { templateButtonReplyMessage: { selectedId: 'menu:1', selectedDisplayText: 'Enregistrer une vente' } },
  }, allowlist)?.text, 'menu:1');

  assert.equal(allowedPrivateTextMessage({
    key: { ...sender, id: 'BAE5-native-0001' },
    message: {
      interactiveResponseMessage: {
        nativeFlowResponseMessage: { name: 'quick_reply', paramsJson: JSON.stringify({ id: 'menu:1' }) },
      },
    },
  }, allowlist)?.text, 'menu:1');

  assert.equal(allowedPrivateTextMessage({
    key: { ...sender, id: 'BAE5-native-0002' },
    message: {
      interactiveResponseMessage: {
        nativeFlowResponseMessage: { name: 'list_message', paramsJson: JSON.stringify({ id: 'menu:1' }) },
      },
    },
  }, allowlist)?.text, 'menu:1');
});

test('accepts allowlisted private voice notes with descriptor only', () => {
  const voice = (remoteJid: string, fromMe = false) => ({
    key: { remoteJid, fromMe, id: 'BAE5-voice-0001' },
    message: { audioMessage: { mimetype: 'audio/ogg; codecs=opus', seconds: 4, fileLength: '12345', ptt: true } },
  });
  assert.deepEqual(allowedPrivateAudioMessage(voice('22890000001@s.whatsapp.net'), allowlist), {
    sender: '22890000001', id: 'BAE5-voice-0001', replyJid: '22890000001@s.whatsapp.net',
    mimeType: 'audio/ogg; codecs=opus', seconds: 4, fileLength: 12345,
  });
  // Non-allowlisted, group, and own messages stay rejected.
  assert.equal(allowedPrivateAudioMessage(voice('22890000002@s.whatsapp.net'), allowlist), null);
  assert.equal(allowedPrivateAudioMessage(voice('123@g.us'), allowlist), null);
  assert.equal(allowedPrivateAudioMessage(voice('22890000001@s.whatsapp.net', true), allowlist), null);
  // Text extraction ignores pure audio messages (no silent text path).
  assert.equal(allowedPrivateTextMessage(voice('22890000001@s.whatsapp.net'), allowlist), null);
});

test('accepts votes on our own polls only, with voter identity candidates', () => {
  const vote = (fromMeCreation: boolean) => ({
    key: {
      remoteJid: '123456789012345@lid',
      remoteJidAlt: '22890000001@s.whatsapp.net',
      fromMe: false,
      id: 'BAE5-vote-0001',
    },
    message: {
      pollUpdateMessage: {
        pollCreationMessageKey: { id: 'POLL-1', fromMe: fromMeCreation },
        vote: { encPayload: new Uint8Array([1, 2, 3]), encIv: new Uint8Array([4, 5]) },
      },
    },
  });
  const accepted = allowedPrivatePollVoteMessage(vote(true), allowlist);
  assert.equal(accepted?.sender, '22890000001');
  assert.equal(accepted?.pollId, 'POLL-1');
  assert.equal(accepted?.replyJid, '123456789012345@lid');
  assert.deepEqual(accepted?.voterJidCandidates, [
    '22890000001@s.whatsapp.net',
    '123456789012345@lid',
  ]);
  // Sondage d'un autre que le bot : ignoré.
  assert.equal(allowedPrivatePollVoteMessage(vote(false), allowlist), null);
  // Vote sans charge utile : ignoré.
  assert.equal(allowedPrivatePollVoteMessage({
    key: { remoteJid: '22890000001@s.whatsapp.net', fromMe: false, id: 'BAE5-vote-0002' },
    message: { pollUpdateMessage: { pollCreationMessageKey: { id: 'POLL-1', fromMe: true }, vote: {} } },
  }, allowlist), null);
});

test('accepts event responses to our own events only', () => {
  const response = (fromMeCreation: boolean) => ({
    key: {
      remoteJid: '123456789012345@lid',
      remoteJidAlt: '22890000001@s.whatsapp.net',
      fromMe: false,
      id: 'BAE5-event-0001',
    },
    message: {
      encEventResponseMessage: {
        eventCreationMessageKey: { id: 'EVT-1', fromMe: fromMeCreation },
        encPayload: new Uint8Array([1, 2, 3]),
        encIv: new Uint8Array([4, 5]),
      },
    },
  });
  const accepted = allowedPrivateEventResponseMessage(response(true), allowlist);
  assert.equal(accepted?.sender, '22890000001');
  assert.equal(accepted?.eventId, 'EVT-1');
  assert.deepEqual(accepted?.responderJidCandidates, [
    '22890000001@s.whatsapp.net',
    '123456789012345@lid',
  ]);
  assert.equal(allowedPrivateEventResponseMessage(response(false), allowlist), null);
});

test('text length boundary is harmonized at 4096 with explicit oversize detection', () => {
  const atLimit = {
    key: { remoteJid: '22890000001@s.whatsapp.net', fromMe: false, id: 'BAE5-limit-4096' },
    message: { conversation: 'a'.repeat(4096) },
  };
  assert.equal(allowedPrivateTextMessage(atLimit as never, allowlist)?.text.length, 4096);
  assert.equal(oversizePrivateTextMessage(atLimit as never, allowlist), null);

  const overLimit = {
    key: { remoteJid: '22890000001@s.whatsapp.net', fromMe: false, id: 'BAE5-limit-4097' },
    message: { conversation: 'a'.repeat(4097) },
  };
  assert.equal(allowedPrivateTextMessage(overLimit as never, allowlist), null);
  assert.equal(oversizePrivateTextMessage(overLimit as never, allowlist)?.sender, '22890000001');

  const foreign = {
    key: { remoteJid: '22890000002@s.whatsapp.net', fromMe: false, id: 'BAE5-limit-foreign' },
    message: { conversation: 'a'.repeat(4097) },
  };
  assert.equal(oversizePrivateTextMessage(foreign as never, allowlist), null);
});

test('accepts private image and document messages for document turn', () => {
  const image = {
    key: { remoteJid: '22890000001@s.whatsapp.net', fromMe: false, id: 'BAE5-doc-img-01' },
    message: { imageMessage: { caption: 'facture riz', mimetype: 'image/jpeg' } },
  };
  assert.deepEqual(allowedPrivateDocumentMessage(image as never, allowlist), {
    sender: '22890000001', id: 'BAE5-doc-img-01', replyJid: '22890000001@s.whatsapp.net',
    kind: 'image', mimeType: 'image/jpeg', caption: 'facture riz',
  });

  const pdf = {
    key: { remoteJid: '22890000001@s.whatsapp.net', fromMe: false, id: 'BAE5-doc-pdf-01' },
    message: { documentMessage: { fileName: 'facture.pdf', mimetype: 'application/pdf' } },
  };
  const parsed = allowedPrivateDocumentMessage(pdf as never, allowlist);
  assert.equal(parsed?.kind, 'document');
  assert.equal(parsed?.mimeType, 'application/pdf');
  assert.equal(parsed?.fileName, 'facture.pdf');

  const foreign = {
    key: { remoteJid: '22890000002@s.whatsapp.net', fromMe: false, id: 'BAE5-doc-foreign' },
    message: { documentMessage: { fileName: 'facture.pdf', mimetype: 'application/pdf' } },
  };
  assert.equal(allowedPrivateDocumentMessage(foreign as never, allowlist), null);
  const group = {
    key: { remoteJid: '123@g.us', fromMe: false, id: 'BAE5-doc-group' },
    message: { documentMessage: { fileName: 'facture.pdf', mimetype: 'application/pdf' } },
  };
  assert.equal(allowedPrivateDocumentMessage(group as never, allowlist), null);
});
