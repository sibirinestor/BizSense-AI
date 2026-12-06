# BizSense WhatsApp Gateway

Baileys transports private **text** messages only. The FastAPI service is responsible for sender mapping, tenant selection, conversations, confirmations, financial operations, and all database access.

## Offline checks

```sh
npm ci
npm run typecheck
npm test
```

These checks do not create a WhatsApp session or open a socket.

## Local startup (QR deliberately off by default)

1. Copy `.env.example` to `.env`; set the backend URL, a unique internal token (at least 32 characters), the exact test-number allowlist, and a session path outside the repository. Put the same token and a server-side test-number → demo-user/business mapping in FastAPI configuration.
2. Confirm FastAPI is connected to a dedicated, isolated demo database with the fictitious commerce dataset loaded and verified. This repository currently has no seed procedure or loaded demo database.
3. Obtain explicit project approval before changing `WHATSAPP_GATEWAY_ENABLED` to `true`. QR pairing requires a local interactive terminal and an additional explicit `WHATSAPP_QR_DISPLAY_ENABLED=true`; the gateway refuses to display a QR in non-TTY logs.
4. Start with `npm start`. Stop with Ctrl-C; SIGINT/SIGTERM close the socket and leave the session directory untouched.

The gateway has no business API credentials, never connects to PostgreSQL, and makes exactly one HTTP turn request per accepted inbound message. It does not automatically retry a failed/ambiguous turn. The backend's persistent idempotence guard is the duplicate protection.
