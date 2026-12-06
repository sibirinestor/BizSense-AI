import http from 'node:http';
import qrcode from 'qrcode';
import { loadConfig } from './config.js';
import { startBaileys, type GatewayState } from './baileys-client.js';

const config = loadConfig();
let stop: (() => Promise<void>) | undefined;
let linked = false;
// Reflects the real gateway lifecycle in /health (never optimistic).
let state: GatewayState = 'starting';
let pairingQr: string | null = null;
// Optional, short-lived secret that gates the pairing QR page. Without it the
// page stays disabled; the QR is never exposed by /health.
const pairingQrToken = (process.env.WHATSAPP_PAIRING_QR_TOKEN ?? '').trim();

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
      sessionBackup: Boolean(config.sessionDatabaseUrl),
    }));
    return;
  }
  if (req.url?.startsWith('/pairing-qr')) {
    const url = new URL(req.url, 'http://localhost');
    if (
      !pairingQrToken
      || url.searchParams.get('token') !== pairingQrToken
      || linked
      || !pairingQr
    ) {
      res.statusCode = 404;
      res.end('not found');
      return;
    }
    void qrcode.toString(pairingQr, { type: 'svg', margin: 1, width: 320 })
      .then((svg) => {
        res.statusCode = 200;
        res.setHeader('Content-Type', 'text/html; charset=utf-8');
        res.setHeader('Cache-Control', 'no-store');
        res.setHeader('Referrer-Policy', 'no-referrer');
        res.end(`<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="10">
<title>BizSense — connecter WhatsApp</title>
<style>
body{font-family:system-ui,sans-serif;display:flex;flex-direction:column;align-items:center;gap:1rem;padding:2rem;background:#fff;color:#111}
h1{font-size:1.25rem;margin:0;text-align:center}
p{max-width:34rem;text-align:center;line-height:1.5;margin:0}
svg{max-width:min(80vw,340px);height:auto}
code{background:#f3f4f6;padding:.15rem .4rem;border-radius:4px}
</style>
</head>
<body>
<h1>Connecter le bot WhatsApp BizSense</h1>
<p>Sur le téléphone <strong>+228 73 39 40 50</strong> : WhatsApp → Appareils connectés → Connecter un appareil → scanner ce QR code.</p>
${svg}
<p>Le QR se renouvelle automatiquement. S'il n'est plus valide, attendez 10 secondes et réessayez.</p>
</body>
</html>`);
      })
      .catch(() => {
        res.statusCode = 500;
        res.end('qr generation failed');
      });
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
    onQrChange: (value) => {
      pairingQr = value;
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