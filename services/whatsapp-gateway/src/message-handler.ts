import type { GatewayConfig } from './config.js';
import type { GatewayReply } from './backend-client.js';
import type { WASocket, WAMessage } from '@whiskeysockets/baileys';
import { sendTurn } from './backend-client.js';
import { allowedPrivateTextMessage } from './security.js';
import { sendBaileysReply } from './interactive.js';

function jidDomain(jid: string | null | undefined): string {
  return jid?.split('@').pop() || 'none';
}

export async function handleIncoming(socket: WASocket, config: GatewayConfig, message: WAMessage): Promise<void> {
  const inbound = allowedPrivateTextMessage(message, config.allowedNumbers, config.allowAllNumbers);
  if (!inbound) {
    if (process.env.WHATSAPP_GATEWAY_DEBUG === 'true') {
      // Métadonnées seulement : jamais le JID complet, le numéro ni le contenu.
      console.error(
        'WhatsApp inbound ignored',
        `remoteDomain=${jidDomain(message.key?.remoteJid)}`,
        `altDomain=${jidDomain(message.key?.remoteJidAlt)}`,
        `fromMe=${Boolean(message.key?.fromMe)}`,
        `addressingMode=${message.key?.addressingMode ?? 'none'}`,
        `hasText=${Boolean(message.message?.conversation ?? message.message?.extendedTextMessage?.text ?? message.message?.buttonsResponseMessage ?? message.message?.listResponseMessage)}`,
      );
    }
    return;
  }
  try {
    const turn = await sendTurn(config, {
      from_number: inbound.sender,
      external_message_id: inbound.id,
      text: inbound.text,
    });
    // Doublon déjà traité côté backend : ne pas renvoyer de message ni d'erreur.
    if (turn.duplicate) return;
    const replies = turn.messages;
    if (replies.length === 0) {
      await sendBaileysReply(socket, `${inbound.sender}@s.whatsapp.net`, {
        body: "Je n'ai pas pu traiter ce message. Réessaie dans un instant.",
        kind: 'text',
      });
      return;
    }
    for (const reply of replies) await sendBaileysReply(socket, `${inbound.sender}@s.whatsapp.net`, reply);
  } catch (error) {
    // Never log content, sender identifiers, tokens, or session material.
    console.error('WhatsApp inbound turn failed; inspect FastAPI and gateway health logs.', error instanceof Error ? error.name : 'unknown');
    try {
      await sendBaileysReply(socket, `${inbound.sender}@s.whatsapp.net`, {
        body: "Une erreur technique est survenue. Réessaie dans un instant.",
        kind: 'text',
      });
    } catch {
      // Best-effort: don't crash the handler.
    }
  }
}

export type { GatewayReply };
