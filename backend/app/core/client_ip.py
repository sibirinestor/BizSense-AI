"""Résolution de l'adresse IP client derrière un proxy de production.

Les limiteurs (échange de lien d'accès, OTP, inscription) comptent par IP. En
production, l'application est derrière le proxy de la plateforme : sans lecture
explicite de ``X-Forwarded-For`` **uniquement** lorsque le pair immédiat est un
proxy de confiance, tous les utilisateurs partagent la même adresse et le
limiteur se transforme en plafond global.

La fonction suit la même règle qu'uvicorn : on remonte ``X-Forwarded-For`` de
droite à gauche et on s'arrête à la première adresse qui n'est pas un proxy de
confiance. Une entrée invalide n'est jamais retenue.
"""

from __future__ import annotations

import ipaddress

IpNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network

UNKNOWN_CLIENT = "unknown"


def parse_trusted_networks(raw: str | None) -> tuple[tuple[IpNetwork, ...], bool]:
    """Analyse ``FORWARDED_ALLOW_IPS``.

    Retourne ``(réseaux, tout_est_de_confiance)``. ``"*"`` fait confiance à
    n'importe quel pair : à n'utiliser que si le port n'est pas joignable
    directement depuis Internet.
    """
    entries = [item.strip() for item in (raw or "").split(",") if item.strip()]
    networks: list[IpNetwork] = []
    trust_all = False
    for entry in entries:
        if entry == "*":
            trust_all = True
            continue
        try:
            networks.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            # Entrée illisible : on ignore plutôt que de faire confiance à tort.
            continue
    return tuple(networks), trust_all


def _is_trusted(address: ipaddress.IPv4Address | ipaddress.IPv6Address, networks, trust_all) -> bool:
    if trust_all:
        return True
    return any(address in network for network in networks)


def _parse_address(raw: str | None):
    if not raw:
        return None
    candidate = raw.strip().strip("[]")
    if not candidate:
        return None
    try:
        return ipaddress.ip_address(candidate)
    except ValueError:
        return None


def resolve_client_ip(
    peer_host: str | None,
    forwarded_for: str | None,
    trusted_raw: str | None,
) -> str:
    """Adresse IP du client, ou ``"unknown"`` si elle est indéterminable."""
    peer = _parse_address(peer_host)
    if peer is None:
        return UNKNOWN_CLIENT

    networks, trust_all = parse_trusted_networks(trusted_raw)
    if not _is_trusted(peer, networks, trust_all):
        # Le pair n'est pas un proxy de confiance : son adresse est la seule
        # information digne de foi, l'en-tête peut être falsifié.
        return str(peer)

    hops = [item for item in (forwarded_for or "").split(",") if item.strip()]
    for raw_hop in reversed(hops):
        hop = _parse_address(raw_hop)
        if hop is None:
            # Chaîne invalide : on ne devine pas, on garde le pair.
            return str(peer)
        if not _is_trusted(hop, networks, trust_all):
            return str(hop)
    # Tous les sauts sont des proxys de confiance : l'adresse la plus à gauche
    # est la seule candidate restante.
    if hops:
        leftmost = _parse_address(hops[0])
        if leftmost is not None:
            return str(leftmost)
    return str(peer)
