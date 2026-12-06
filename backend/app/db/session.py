import logging

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


# Connexion PostgreSQL : sans borne, une base dont l'hôte ne répond plus
# (panne réseau, compute Neon suspendu) bloque la sonde de readiness jusqu'au
# délai TCP du noyau, soit plus de deux minutes. 5 s suffisent pour un service
# managé joignable, et rendent la sonde rapide en cas de panne.
POSTGRES_CONNECT_TIMEOUT_SECONDS = 5


def _build_engine():
    settings = get_settings()
    url = settings.sqlalchemy_database_url
    is_sqlite = url.startswith("sqlite")
    connect_args = (
        {"check_same_thread": False}
        if is_sqlite
        else {"connect_timeout": POSTGRES_CONNECT_TIMEOUT_SECONDS}
    )
    # PostgreSQL managé (Neon, PgBouncer) : les connexions inactives sont
    # fermées côté serveur. Sans `pool_pre_ping`, la première requête après une
    # période calme échoue ; sans `pool_recycle`, une connexion recyclée plus
    # vite que le serveur peut être réutilisée fermée. La taille du pool reste
    # volontairement modeste : le plan gratuit Neon limite les connexions.
    pool_kwargs = {}
    if not is_sqlite:
        pool_kwargs = {
            "pool_pre_ping": True,
            "pool_recycle": max(60, int(settings.db_pool_recycle_seconds)),
            "pool_size": max(1, int(settings.db_pool_size)),
            "max_overflow": max(0, int(settings.db_max_overflow)),
            "pool_timeout": max(1, int(settings.db_pool_timeout_seconds)),
        }
    # hide_parameters : les messages des commerçants ne doivent pas finir dans les logs.
    engine = create_engine(
        url, connect_args=connect_args, future=True, hide_parameters=True, **pool_kwargs
    )
    if is_sqlite:
        # SQLite ignores foreign keys unless explicitly enabled per connection.
        # WAL + busy_timeout : les écrivains concurrents (threads du test OTP,
        # clients locaux) attendent jusqu'à 30 s au lieu d'échouer en
        # « database is locked » sous charge ; les lecteurs ne bloquent plus
        # l'écrivain unique. PostgreSQL n'est pas concerné (branche sqlite).
        @event.listens_for(engine, "connect")
        def _configure_sqlite_connection(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA busy_timeout=30000")
            finally:
                cursor.close()

    return engine


engine = _build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True, class_=Session)


def init_db() -> None:
    """Initialize/migrate DB schema.

    Prefers Alembic migrations when configured. create_all() is kept only as a
    last-resort fallback for environments without alembic.ini (e.g. stripped
    test contexts) and must not be treated as a production migration system.

    En production, `DB_AUTO_MIGRATE=false` désactive cette migration au
    démarrage : plusieurs instances démarrant en même temps lanceraient Alembic
    en parallèle. Les migrations sont alors appliquées une seule fois par
    `scripts/migrate.py` avant le déploiement.
    """
    import app.models  # noqa: F401

    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    if not get_settings().db_auto_migrate:
        logging.getLogger(__name__).info(
            "DB_AUTO_MIGRATE=false: migrations non exécutées au démarrage "
            "(appliquer scripts/migrate.py avant le déploiement)."
        )
        return

    backend_dir = Path(__file__).resolve().parents[2]
    ini = backend_dir / "alembic.ini"
    if ini.exists():
        cfg = Config(str(ini))
        cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        cfg.set_main_option("sqlalchemy.url", engine.url.render_as_string(hide_password=False))
        command.upgrade(cfg, "head")
        return

    Base.metadata.create_all(bind=engine)
