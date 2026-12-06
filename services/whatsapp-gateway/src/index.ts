import http from 'node:http';
import { loadConfig } from './config.js';
import { startBaileys, type GatewayState } from './baileys-client.js';

const config = loadConfig();
let stop: (() => Promise<void>) | undefined;
let linked = false;
// Reflects the real gateway lifecycle in /health (never optimistic).
let state: GatewayState = 'starting';

const port = Number(process.env.PORT || 3000);
const server = http.createServer((req, res) => {
  if (req.url === '/health' || req.url === '/healthz' || req.url === '/') {
    res.statusCode = 200;
    res.setHeader('Content-Type', 'application/json');
    res.end(JSON.stringify({
      ok: true,
      linked,
      state,
      enabled: config.enabled,
      pairingPhone: Boolean(config.pairingPhone),
    }));
    return;
  }
  res.statusCode = 404;
  res.end('not found');
});
server.listen(port, () => console.info(`Health server listening on ${port}`));

try {
  stop = await startBaileys(config, {
    onLinkedChange: (value) => {
      linked = value;
    },
    onStateChange: (value) => {
      state = value;
    },
  });
  console.info('WhatsApp gateway started.');
} catch (error) {
  state = 'error';
  console.error(error instanceof Error ? error.message : 'WhatsApp gateway failed to start.');
  process.exitCode = 1;
}

for (const signal of ['SIGINT', 'SIGTERM'] as const) {
  process.on(signal, () => {
    void stop?.().finally(() => {
      server.close(() => process.exit(0));
    });
  });
}