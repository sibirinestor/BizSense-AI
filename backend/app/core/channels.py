"""Canaux conversationnels.

Les canaux partagent le même commerce, les mêmes services et les mêmes règles.
Ils ne diffèrent que par le transport et par la conversation qui les porte :
un contexte vocal ne doit jamais se mélanger à une conversation WhatsApp.
"""

WHATSAPP_CHANNEL = "whatsapp"
WHATSAPP_SIMULATED_CHANNEL = "whatsapp_simulated"
# Application web (assistant vocal). Distinct de WhatsApp par conception.
VOICE_CHANNEL = "web_voice"
# Application web (assistant textuel).
WEB_TEXT_CHANNEL = "web_text"
