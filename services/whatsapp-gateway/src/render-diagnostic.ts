export type RenderDiagnosticFields = Partial<{
  command: string;
  kind: string;
  renderType: string;
  buttons: number;
  buttonsRaw: number;
  buttonsRendered: number;
  sections: number;
  sectionsRaw: number;
  sectionsRendered: number;
  rows: number;
  rowsRaw: number;
  rowsRendered: number;
  idsPresent: boolean;
  titlesPresent: boolean;
  bodyLength: number;
  headerLength: number;
  titleLength: number;
  footerLength: number;
  buttonTextLength: number;
  messageCount: number;
  interactiveCount: number;
  textCount: number;
  cloudSentCount: number;
  otherCount: number;
  duplicate: boolean;
  sendMessageCalled: boolean;
  sendMessageAccepted: boolean;
  sendMessageFailed: boolean;
  resultPresent: boolean;
  resultHasMessage: boolean;
  resultHasInteractiveMessage: boolean;
  resultHasListMessage: boolean;
  nativeFlowButtonCount: number;
  nativeFlowButtonParamsJsonValid: boolean;
  nativeFlowButtonIdsPresent: boolean;
  nativeFlowButtonDisplayTextPresent: boolean;
  listSectionsCount: number;
  listRowsCount: number;
  messageSecretPresent: boolean;
  messageSecretLength: number;
  messageVersion: number;
  nativeFlowMessageVersion: number;
  bizPresent: boolean;
  bizChildTag: string;
  bizType: string;
  bizVersion: string;
  bizFlowName: string;
  errorName: string;
  httpOk: boolean;
  httpStatus: number;
  ok: boolean;
  status: number;
  scope: string;
}>;

const SAFE_FIELDS = new Set<keyof RenderDiagnosticFields>([
  'command', 'kind', 'renderType',
  'buttons', 'buttonsRaw', 'buttonsRendered',
  'sections', 'sectionsRaw', 'sectionsRendered',
  'rows', 'rowsRaw', 'rowsRendered',
  'idsPresent', 'titlesPresent',
  'bodyLength', 'headerLength', 'titleLength', 'footerLength', 'buttonTextLength',
  'messageCount', 'interactiveCount', 'textCount', 'cloudSentCount', 'otherCount', 'duplicate',
  'sendMessageCalled', 'sendMessageAccepted', 'sendMessageFailed',
  'resultPresent', 'resultHasMessage', 'resultHasInteractiveMessage', 'resultHasListMessage',
  'nativeFlowButtonCount', 'nativeFlowButtonParamsJsonValid',
  'nativeFlowButtonIdsPresent', 'nativeFlowButtonDisplayTextPresent',
  'listSectionsCount', 'listRowsCount',
  'messageSecretPresent', 'messageSecretLength', 'messageVersion', 'nativeFlowMessageVersion',
  'bizPresent', 'bizChildTag', 'bizType', 'bizVersion', 'bizFlowName',
  'errorName', 'httpOk', 'httpStatus', 'ok', 'status', 'scope',
]);

const SAFE_TOKEN = /^[A-Za-z0-9_.-]{1,64}$/;

function safeToken(value: string): string {
  return SAFE_TOKEN.test(value) ? value : '[redacted]';
}

export function renderDiagnostic(event: string, fields: RenderDiagnosticFields = {}): void {
  if (process.env.WHATSAPP_GATEWAY_DEBUG !== 'true') return;
  const safeFields: Record<string, string | number | boolean> = {};
  for (const key of SAFE_FIELDS) {
    const value = fields[key];
    if (value === undefined) continue;
    if (typeof value === 'boolean') safeFields[key] = value;
    else if (typeof value === 'number' && Number.isFinite(value)) safeFields[key] = value;
    else if (typeof value === 'string') safeFields[key] = safeToken(value);
  }
  const safeEvent = SAFE_TOKEN.test(event) ? event : 'render_diagnostic';
  console.info(`[DEBUG-BUTTONS] ${safeEvent} ${JSON.stringify(safeFields)}`);
}

export function safeErrorName(error: unknown): string {
  if (!(error instanceof Error)) return 'unknown';
  const name = typeof error.name === 'string' ? error.name : '';
  return SAFE_TOKEN.test(name) ? name : 'unknown';
}
