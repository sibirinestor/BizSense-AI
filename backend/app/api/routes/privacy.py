"""Politique de confidentialité publique, exigée par Meta pour publier l'app."""

from html import escape

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.core.config import get_settings
from app.services.platform_settings_service import get_runtime_settings

router = APIRouter(tags=["privacy"])


def _phone_digits(raw: str) -> str:
    return "".join(char for char in (raw or "") if char.isdigit())


def _display_phone(raw: str) -> str:
    """Affiche un numéro international sans publier de valeur inventée."""
    digits = _phone_digits(raw)
    if not digits:
        return ""
    if digits.startswith("228") and len(digits) == 11:
        local = digits[3:]
        return f"+228 {local[0:2]} {local[2:4]} {local[4:6]} {local[6:8]}"
    return f"+{digits}"


_PAGE = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Politique de confidentialité · {platform}</title>
<style>
body{{font:16px/1.6 system-ui,sans-serif;max-width:720px;margin:0 auto;padding:32px 16px;color:#16241f;background:#fff}}
h1{{font-size:28px;line-height:1.2}}h2{{font-size:19px;margin-top:32px}}
</style>
</head>
<body>
<h1>Politique de confidentialité de {platform}</h1>
<p>Dernière mise à jour : 25 novembre 2026</p>

<p>{platform} aide les commerçants à suivre leurs ventes, dépenses et crédits clients, depuis
un site web et WhatsApp.</p>

<h2>Données traitées</h2>
<ul>
<li>Compte : nom, adresse e-mail, numéro de téléphone, nom du commerce.</li>
<li>WhatsApp : numéro, nom de profil, messages écrits envoyés au service, et transcription des
messages vocaux. L'enregistrement audio est utilisé pour la transcription puis n'est pas conservé.</li>
<li>Activité du commerce : opérations, produits, soldes déclarés, clients et crédits que vous saisissez.</li>
<li>Données techniques : adresse IP et journal des actions sensibles.</li>
</ul>

<h2>Utilisation</h2>
<p>Ces données servent à fournir le service : comprendre vos messages, préparer les opérations que
vous confirmez, calculer vos soldes, produire vos analyses et sécuriser votre compte. Elles ne sont
ni vendues, ni utilisées à des fins publicitaires.</p>

<h2>Prestataires</h2>
<ul>
<li>Meta (WhatsApp) : transport des messages.</li>
<li>RodiumAI et ses fournisseurs de modèles (Google, Anthropic) : compréhension de certains
messages, transcription des vocaux et analyse. Les analyses de clôture leur transmettent des
montants agrégés, sans nom de client.</li>
<li>Render : hébergement.</li>
</ul>
<p>Ces prestataires peuvent traiter les données hors de votre pays.</p>

<h2>Conservation et suppression</h2>
<p>Les données sont conservées tant que votre compte existe. Vous pouvez délier votre numéro
WhatsApp à tout moment depuis la page « Assistant WhatsApp ». Vous pouvez demander l'accès à vos
données, leur correction ou la suppression de votre compte et de vos données en nous écrivant.</p>

<h2>Les clients des commerçants</h2>
<p>Un commerçant peut enregistrer le nom d'un client et le montant qu'il doit. Le commerçant est
responsable de l'exactitude de ces informations.</p>

<h2>Contact</h2>
<p>{contact}</p>
</body>
</html>"""


@router.get("/privacy", response_class=HTMLResponse)
async def privacy_policy() -> HTMLResponse:
    settings = get_settings()
    # Les coordonnées publiées viennent du Super Admin, avec repli sur
    # l'environnement : la page reflète donc réellement le réglage actif.
    runtime = get_runtime_settings()
    platform_name = str(runtime.get("platform.name") or settings.app_name).strip()
    contact_email = str(
        runtime.get("privacy.contact_email")
        or runtime.get("support.email")
        or settings.privacy_contact_email
        or ""
    ).strip()
    email = escape(contact_email, quote=True)
    support_phone_raw = str(runtime.get("support.phone") or settings.support_phone or "")
    bot_raw = (
        settings.whatsapp_business_phone_number
        or settings.whatsapp_display_phone_number
        or ""
    )
    bot_phone = _display_phone(bot_raw)
    support_phone = ""
    if _phone_digits(support_phone_raw) != _phone_digits(bot_raw):
        support_phone = _display_phone(support_phone_raw)
    parts: list[str] = []
    if email:
        parts.append(f'E-mail : <a href="mailto:{email}">{email}</a>')
    if support_phone:
        parts.append(f"Assistance humaine : {support_phone}")
    if bot_phone:
        parts.append(
            f"Assistant WhatsApp automatisé {escape(platform_name)} : {bot_phone} "
            "(canal distinct de l’assistance humaine)."
        )
    if not parts:
        parts.append("Le contact d’assistance sera publié prochainement.")
    contact = "<br>".join(parts)
    return HTMLResponse(
        _PAGE.format(contact=contact, platform=escape(platform_name))
    )
