"""Politique de confidentialité publique, exigée par Meta pour publier l'app."""

from html import escape

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.core.config import get_settings

router = APIRouter(tags=["privacy"])

_PAGE = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Politique de confidentialité · BizSense AI</title>
<style>
body{{font:16px/1.6 system-ui,sans-serif;max-width:720px;margin:0 auto;padding:32px 16px;color:#16241f;background:#fff}}
h1{{font-size:28px;line-height:1.2}}h2{{font-size:19px;margin-top:32px}}
</style>
</head>
<body>
<h1>Politique de confidentialité de BizSense AI</h1>
<p>Dernière mise à jour : 25 novembre 2026</p>

<p>BizSense AI aide les commerçants à suivre leurs ventes, dépenses et crédits clients, depuis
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
    email = escape(get_settings().privacy_contact_email.strip(), quote=True)
    contact = (
        f'<a href="mailto:{email}">{email}</a>'
        if email
        else "Écrivez-nous depuis votre conversation WhatsApp avec BizSense AI."
    )
    return HTMLResponse(_PAGE.format(contact=contact))
