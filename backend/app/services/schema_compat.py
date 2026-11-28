"""Compatibilité entre le code déployé et le schéma réel de la base.

Pourquoi ce module existe : en production le backend ne migre plus au démarrage
(``DB_AUTO_MIGRATE=false``), parce que plusieurs instances qui redémarrent en
même temps lanceraient deux ``alembic upgrade head`` concurrents. Les migrations
sont appliquées une seule fois par ``python -m scripts.migrate`` avant la mise en
ligne. Si cette étape est absente ou échoue, le service démarre quand même, avec
un schéma plus ancien que le code : chaque requête qui touche une colonne
nouvelle échoue alors en 500, sans indice exploitable côté opérateur.

Le contrôle ci-dessous rend ce décalage visible sur ``/health/ready``.

Il est **strictement en lecture seule** : il lit la révision courante dans
``alembic_version`` et la tête attendue dans les scripts Alembic. Il n'applique,
ne crée et ne modifie jamais rien. Une migration reste une décision humaine,
prise avec ``python -m scripts.migrate``.

Aucune panne de configuration ne doit dégrader la sonde en 500 : un
``alembic.ini`` absent, des scripts illisibles ou plusieurs têtes sont traités
comme « compatibilité indéterminable », donc 503 avec un journal explicite.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import inspect, text

from app.db.session import SessionLocal

if TYPE_CHECKING:  # pragma: no cover - uniquement pour les annotations
    from alembic.config import Config

logger = logging.getLogger(__name__)

# Statuts renvoyés par le contrôle. Ils sont volontairement grossiers : la
# réponse publique de readiness ne doit pas dévoiler l'état interne du schéma.
SCHEMA_OK = "ok"
SCHEMA_BEHIND = "behind"
SCHEMA_AHEAD = "ahead"
SCHEMA_UNKNOWN_REVISION = "unknown_revision"
SCHEMA_UNAVAILABLE = "unavailable"

VERSION_TABLE = "alembic_version"

# Convention de nommage du projet (`0018_whatsapp_onboarding`). Elle sert
# uniquement à formuler un diagnostic lisible : un identifiant de révision
# Alembic est une chaîne opaque, rien ne prouve formellement qu'une révision
# inconnue du code soit « plus récente ». Le statut `ahead` n'autorise donc rien,
# il explique seulement pourquoi le service refuse de se déclarer prêt.
_REVISION_ORDINAL = re.compile(r"^(\d{4})_")

BACKEND_DIR = Path(__file__).resolve().parents[2]

# Dernier statut journalisé : un healthcheck est interrogé en boucle, on ne
# journalise donc qu'aux transitions pour ne pas noyer les logs.
_last_logged_status: str | None = None


@dataclass(frozen=True)
class SchemaCompatibility:
    """Résultat du contrôle, sans secret ni chaîne de connexion."""

    status: str
    current: str | None
    expected: str | None

    @property
    def ok(self) -> bool:
        return self.status == SCHEMA_OK


def _alembic_config() -> "Config | None":
    """Configuration Alembic minimale, sans ouvrir de connexion."""
    from alembic.config import Config

    ini = BACKEND_DIR / "alembic.ini"
    if not ini.exists():
        return None
    cfg = Config(str(ini))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return cfg


@lru_cache(maxsize=1)
def expected_revision() -> str | None:
    """Révision attendue, lue dans les scripts Alembic du code déployé.

    Aucun accès à la base : seule l'arborescence ``alembic/versions`` est lue.
    ``None`` si les scripts sont absents de l'image (contexte de test allégé).
    """
    from alembic.script import ScriptDirectory

    cfg = _alembic_config()
    if cfg is None:
        logger.warning("alembic.ini introuvable : révision attendue indéterminable")
        return None
    return ScriptDirectory.from_config(cfg).get_current_head()


@lru_cache(maxsize=1)
def known_revisions() -> frozenset[str]:
    """Toutes les révisions connues du code, pour distinguer un retard d'une inconnue."""
    from alembic.script import ScriptDirectory

    cfg = _alembic_config()
    if cfg is None:
        return frozenset()
    return frozenset(
        script.revision for script in ScriptDirectory.from_config(cfg).walk_revisions()
    )


def _ordinal(revision: str | None) -> int | None:
    match = _REVISION_ORDINAL.match(revision or "")
    return int(match.group(1)) if match else None


def _looks_ahead(current: str, expected: str | None) -> bool:
    """Indice de diagnostic : la base semble issue d'un code plus récent."""
    current_ordinal, expected_ordinal = _ordinal(current), _ordinal(expected)
    if current_ordinal is None or expected_ordinal is None:
        return False
    return current_ordinal > expected_ordinal


def _classify(
    current: str | None,
    expected: str | None,
    known: frozenset[str],
) -> SchemaCompatibility:
    if expected is None:
        # Impossible de conclure sans la tête attendue : on refuse de dire « prêt ».
        return SchemaCompatibility(SCHEMA_UNKNOWN_REVISION, current, expected)
    if current is None:
        return SchemaCompatibility(SCHEMA_BEHIND, current, expected)
    if current == expected:
        return SchemaCompatibility(SCHEMA_OK, current, expected)
    if current in known:
        # Révision du code, mais pas la tête : migration non appliquée.
        return SchemaCompatibility(SCHEMA_BEHIND, current, expected)
    if _looks_ahead(current, expected):
        # Base migrée par un code plus récent (image précédente après rollback).
        # Incompatible malgré tout : un ancien backend ne doit pas se déclarer
        # prêt face à un schéma qu'il ne connaît pas.
        return SchemaCompatibility(SCHEMA_AHEAD, current, expected)
    # Ni connue, ni interprétable comme plus récente : révision étrangère.
    return SchemaCompatibility(SCHEMA_UNKNOWN_REVISION, current, expected)


def _read_current_revision() -> str | None:
    """Révision appliquée, ou ``None`` si la table de version n'existe pas encore."""
    with SessionLocal() as db:
        connection = db.connection()
        if not inspect(connection).has_table(VERSION_TABLE):
            return None
        return connection.execute(text("SELECT version_num FROM alembic_version")).scalar()


def _log_transition(result: SchemaCompatibility, detail: str = "") -> None:
    global _last_logged_status
    if result.ok:
        if _last_logged_status not in (None, SCHEMA_OK):
            logger.info(
                "Schéma de base de nouveau aligné sur la révision attendue (%s)",
                result.expected,
            )
    elif _last_logged_status != result.status:
        # Révisions et statut ne sont pas des secrets : ils sont indispensables
        # pour diagnostiquer un déploiement, et ne sortent que dans les logs.
        logger.warning(
            "Schéma de base incompatible%s : statut=%s, révision courante=%s, "
            "révision attendue=%s — appliquer `python -m scripts.migrate` avant "
            "d'ouvrir le trafic.",
            detail,
            result.status,
            result.current or "aucune",
            result.expected or "inconnue",
        )
    _last_logged_status = result.status


def check_schema_compatibility() -> SchemaCompatibility:
    """Compare la révision de la base à la tête Alembic du code. Ne migre jamais.

    Les deux sources d'erreur sont séparées pour rester diagnosticables :

    - scripts Alembic illisibles (``alembic.ini`` absent, plusieurs têtes,
      arborescence incomplète) → ``unknown_revision`` ;
    - base injoignable → ``unavailable``.

    Dans les deux cas la sonde renvoie 503, jamais 500.
    """
    detail = ""

    try:
        expected = expected_revision()
        known = known_revisions()
    except Exception as exc:  # noqa: BLE001 - une sonde ne doit jamais crasher
        logger.warning(
            "Scripts Alembic illisibles (%s) : compatibilité du schéma indéterminable",
            type(exc).__name__,
        )
        result = SchemaCompatibility(SCHEMA_UNKNOWN_REVISION, None, None)
        _log_transition(result)
        return result

    try:
        result = _classify(_read_current_revision(), expected, known)
    except Exception as exc:  # noqa: BLE001 - une sonde ne doit jamais crasher
        detail = f" ({type(exc).__name__})"
        result = SchemaCompatibility(SCHEMA_UNAVAILABLE, None, expected)

    _log_transition(result, detail)
    return result


def reset_log_state() -> None:
    """Réinitialise la mémoire de journalisation (utilisé par les tests)."""
    global _last_logged_status
    _last_logged_status = None
