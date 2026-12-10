import assert from 'node:assert/strict';
import test from 'node:test';
import { renderDiagnostic, safeErrorName } from '../src/render-diagnostic.js';

test('rendering diagnostics are disabled unless explicitly requested', () => {
  const originalEnv = process.env.WHATSAPP_GATEWAY_DEBUG;
  const originalInfo = console.info;
  const lines: string[] = [];
  process.env.WHATSAPP_GATEWAY_DEBUG = 'false';
  console.info = (value: string) => { lines.push(value); };
  try {
    renderDiagnostic('interactive_send_called', { renderType: 'list', rows: 10 });
    assert.deepEqual(lines, []);
  } finally {
    console.info = originalInfo;
    if (originalEnv === undefined) delete process.env.WHATSAPP_GATEWAY_DEBUG;
    else process.env.WHATSAPP_GATEWAY_DEBUG = originalEnv;
  }
});

test('rendering diagnostics emit only safe fields with a stable debug tag', () => {
  const originalEnv = process.env.WHATSAPP_GATEWAY_DEBUG;
  const originalInfo = console.info;
  const lines: string[] = [];
  process.env.WHATSAPP_GATEWAY_DEBUG = 'true';
  console.info = (value: string) => { lines.push(value); };
  try {
    renderDiagnostic('interactive_send_accepted', {
      renderType: 'list',
      sendMessageAccepted: true,
      sections: 1,
      rows: 10,
      idsPresent: true,
      messageSecretLength: 32,
      messageVersion: 1,
      bizPresent: true,
      bizChildTag: 'list',
      bizType: 'single_select',
      bizVersion: '2',
      body: 'BODY-SENSITIVE',
      title: 'TITLE-SENSITIVE',
      jid: '22890000001@s.whatsapp.net',
      phone: '22890000001',
      id: 'menu:1',
      name: 'QUICK_REPLY-SENSITIVE',
      secret: 'SECRET-SENSITIVE',
      token: 'TOKEN-SENSITIVE',
      session: 'SESSION-SENSITIVE',
      message: 'MESSAGE-SENSITIVE',
      content: 'CONTENT-SENSITIVE',
    } as never);
  } finally {
    console.info = originalInfo;
    if (originalEnv === undefined) delete process.env.WHATSAPP_GATEWAY_DEBUG;
    else process.env.WHATSAPP_GATEWAY_DEBUG = originalEnv;
  }

  assert.equal(lines.length, 1);
  const output = lines[0] ?? '';
  assert.ok(output.startsWith('[DEBUG-BUTTONS] interactive_send_accepted '));
  const json = output.slice('[DEBUG-BUTTONS] interactive_send_accepted '.length);
  const fields = JSON.parse(json) as Record<string, unknown>;
  assert.deepEqual(fields, {
    renderType: 'list',
    sendMessageAccepted: true,
    sections: 1,
    rows: 10,
    idsPresent: true,
    messageSecretLength: 32,
    messageVersion: 1,
    bizPresent: true,
    bizChildTag: 'list',
    bizType: 'single_select',
    bizVersion: '2',
  });
  for (const sensitive of [
    'BODY-SENSITIVE',
    'TITLE-SENSITIVE',
    '22890000001@s.whatsapp.net',
    '22890000001',
    'menu:1',
    'QUICK_REPLY-SENSITIVE',
    'SECRET-SENSITIVE',
    'TOKEN-SENSITIVE',
    'SESSION-SENSITIVE',
    'MESSAGE-SENSITIVE',
    'CONTENT-SENSITIVE',
  ]) assert.ok(!output.includes(sensitive), `sensitive value leaked: ${sensitive}`);
});

test('safeErrorName keeps only ordinary error class names', () => {
  const ordinary = new Error('raw message with SECRET or 22890000001');
  ordinary.name = 'SendMessageError';
  assert.equal(safeErrorName(ordinary), 'SendMessageError');

  const hostile = new Error('unused');
  hostile.name = 'SECRET-22890000001@s.whatsapp.net';
  assert.equal(safeErrorName(hostile), 'unknown');
  assert.equal(safeErrorName('SECRET-22890000001'), 'unknown');
});
