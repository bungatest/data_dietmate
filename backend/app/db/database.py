from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(DeclarativeBase):
    """Base class untuk model ORM SQLAlchemy."""

def _build_engine():
    database_url = settings.effective_database_url
    is_sqlite = database_url.startswith("sqlite")
    if is_sqlite:
        return create_engine(database_url, connect_args={"check_same_thread": False})
    if database_url.startswith("postgresql://"):
        database_url = "postgresql+psycopg2://" + database_url[len("postgresql://"):]
    return create_engine(
        database_url,
        connect_args={"connect_timeout": settings.DB_CONNECT_TIMEOUT},
        pool_pre_ping=True,
        pool_recycle=300,
    )

engine = _build_engine()

def init_db(target_engine=None) -> None:
    # Inisialisasi database
    import app.models

    bind = target_engine or engine
    Base.metadata.create_all(bind=bind, checkfirst=True)
    _add_missing_columns(bind)

_ADDED_COLUMNS: dict[str, dict[str, str]] = {
    "meal_plans": {
        "user_id": "VARCHAR(50)",
        "source": "VARCHAR(20) NOT NULL DEFAULT 'stub'",
        "note": "TEXT",
    },
    "generation_logs": {
        "embedding_model": "VARCHAR(100)",
    },
    "recipes": {
        "jenis": "VARCHAR(20)",
        "cocok_sarapan": "BOOLEAN",
        "cocok_siang": "BOOLEAN",
        "cocok_malam": "BOOLEAN",
        "alergen_kacang": "BOOLEAN",
        "alergen_kerang_udang": "BOOLEAN",
        "alergen_susu": "BOOLEAN",
        "alergen_gluten": "BOOLEAN",
        "alergen_telur": "BOOLEAN",
        "vegetarian": "BOOLEAN",
        "pedas": "BOOLEAN",
        "waktu_masak_menit": "INTEGER",
        "ringkasan": "TEXT",
        "sumber_label": "VARCHAR(20)",
    },
}

def _add_missing_columns(bind) -> None:
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())
    with bind.begin() as conn:
        for table, columns in _ADDED_COLUMNS.items():
            if table not in existing_tables:
                continue
            present = {col["name"] for col in inspector.get_columns(table)}
            for name, ddl in columns.items():
                if name not in present:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))