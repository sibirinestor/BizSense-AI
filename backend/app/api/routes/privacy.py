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
body{{font:16px/1.65 system-ui,sans-serif;max-width:760px;margin:0 auto;padding:36px 18px 64px;color:#16241f;background:#fff}}
h1{{font-size:30px;line-height:1.15;margin:0 0 8px}}
h2{{font-size:20px;line-height:1.3;margin:36px 0 0;color:#0b3a30}}
p,li{{color:#334843}}
ul{{padding-left:22px}}
li+li{{margin-top:5px}}
a{{color:#0e4b3e}}
.sommaire{{border:1px solid #d8e2de;border-radius:12px;padding:16px 20px;background:#f6f1e6}}
.sommaire p{{margin:0;font-weight:700;color:#0b3a30}}
.updated{{color:#6e7c76;font-size:13px;margin:0 0 24px}}
</style>
</head>
<body>
<h1>Politique de confidentialité de {platform}</h1>
<p class="updated">Dernière mise à jour : 8 décembre 2026</p>

<p>{platform} aide les commerçants à suivre leurs ventes, leurs dépenses et leurs crédits
clients, depuis un site web, WhatsApp, l'assistant vocal et l'assistant texte. Cette politique
explique quelles données nous traitons, pourquoi, avec qui nous les partageons et quels sont
vos droits. Elle s'applique à l'espace marchand en ligne et à l'assistant WhatsApp.</p>

<div class="sommaire">
<p>Sommaire</p>
<ul>
<li><a href="#responsable">Responsable et contact</a></li>
<li><a href="#donnees">Données traitées</a></li>
<li><a href="#finalites">Finalités</a></li>
<li><a href="#prestataires">Destinataires et prestataires</a></li>
<li><a href="#conservation">Conservation et suppression</a></li>
<li><a href="#securite">Sécurité</a></li>
<li><a href="#droits">Vos droits</a></li>
<li><a href="#clients">Les clients des commerçants</a></li>
<li><a href="#cookies">Cookies et stockage local</a></li>
</ul>
</div>

<h2 id="responsable">1. Responsable du traitement et contact</h2>
<p>{platform} est responsable du traitement des données décrites dans cette politique.
Pour toute question, demande d'accès, de correction ou de suppression, utilisez le contact
indiqué à la fin de cette page. L'assistance humaine est distincte de l'assistant WhatsApp
automatisé : les deux coordonnées sont distinguées lorsque les deux existent.</p>

<h2 id="donnees">2. Données que nous traitons</h2>
<ul>
<li><strong>Compte et commerce :</strong> nom affiché, adresse e-mail lorsqu'elle est fournie,
numéro de téléphone, nom du commerce, secteur d'activité, ville et quartier si vous les
renseignez.</li>
<li><strong>Activité du commerce :</strong> opérations que vous saisissez ou confirmez (ventes,
dépenses, remboursements, transferts), produits et catégories du catalogue, prix et stocks,
soldes déclarés, clients et crédits enregistrés.</li>
<li><strong>WhatsApp :</strong> numéro, nom de profil, messages écrits que vous envoyez au
service et transcription des messages vocaux. L'enregistrement audio est utilisé pour la
transcription puis n'est pas conservé.</li>
<li><strong>Assistant vocal et texte sur le web :</strong> contenu de vos demandes et des
réponses préparées, conservés comme historique de votre espace marchand.</li>
<li><strong>Données techniques :</strong> adresse IP, journaux des actions sensibles et
informations nécessaires à la session et à la sécurité du compte.</li>
</ul>

<h2 id="finalites">3. Pourquoi nous les traitons</h2>
<p>Ces données servent à fournir le service : créer et sécuriser votre compte, comprendre vos
messages, préparer les opérations que vous confirmez, calculer vos soldes, suivre vos produits
et vos crédits, produire vos analyses et vos rapports, et vous assister en cas de difficulté.
Elles ne sont ni vendues, ni utilisées à des fins publicitaires.</p>

<h2 id="prestataires">4. Destinataires et prestataires</h2>
<p>Nous ne partageons vos données qu'avec les prestataires nécessaires au fonctionnement du
service :</p>
<ul>
<li>Meta (WhatsApp) : transport des messages.</li>
<li>RodiumAI et ses fournisseurs de modèles (Google, Anthropic) : compréhension de certains
messages, transcription des vocaux et analyse. Les analyses de clôture leur transmettent des
montants agrégés, sans nom de client.</li>
<li>Render : hébergement du service.</li>
<li>Cloudflare : diffusion du site web.</li>
</ul>
<p>Ces prestataires peuvent traiter les données hors de votre pays. Ils ne sont autorisés à
les utiliser que pour fournir leurs services à {platform}.</p>

<h2 id="conservation">5. Conservation et suppression</h2>
<p>Les données de votre commerce sont conservées tant que votre compte existe. Vous pouvez
délier votre numéro WhatsApp à tout moment depuis la page « Assistant WhatsApp » de l'espace
marchand. Vous pouvez demander l'accès à vos données, leur correction ou la suppression de
votre compte et de vos données en nous écrivant au contact indiqué ci-dessous. Après
suppression, nous ne conservons que les informations que la loi nous oblige à garder.</p>

<h2 id="securite">6. Sécurité</h2>
<p>Chaque commerce ne voit que ses propres données. Les mots de passe sont protégés, les
sessions sont contrôlées et aucune écriture financière n'est enregistrée sans votre confirmation.
Les accès internes sont limités aux personnes qui en ont besoin pour faire fonctionner le
service et vous assister.</p>

<h2 id="droits">7. Vos droits</h2>
<p>Vous pouvez demander l'accès à vos données, leur correction, leur effacement ainsi que,
selon la situation, la limitation ou l'opposition à leur traitement. Écrivez-nous au contact
ci-dessous : nous répondrons dans un délai raisonnable et nous vérifierons votre identité avant
toute communication de données.</p>

<h2 id="clients">8. Les clients des commerçants</h2>
<p>Un commerçant peut enregistrer le nom d'un client et le montant qu'il doit. Le commerçant
est responsable de l'exactitude de ces informations et de disposer du droit de les traiter.
{platform} les utilise uniquement pour afficher les crédits dans l'espace du commerce
concerné.</p>

<h2 id="cookies">9. Cookies et stockage local</h2>
<p>Le service utilise le stockage local de votre navigateur pour conserver votre session et
vos préférences d'affichage sur votre appareil. Nous n'utilisons pas de traceurs publicitaires
et nous ne vendons pas de données.</p>

<h2>10. Modifications de cette politique</h2>
<p>Lorsque cette politique change, la nouvelle version est publiée sur cette page avec sa date
de mise à jour. Si une modification change substantiellement vos droits, nous l'annonçons sur
la page d'accueil avant son entrée en vigueur.</p>

<h2>11. Nous contacter</h2>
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
