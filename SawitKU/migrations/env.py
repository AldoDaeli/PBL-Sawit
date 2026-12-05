"""Lingkungan Alembic: memakai model ORM (app/models) sebagai acuan dan URL database dari .env (DB_URL atau DB_HOST/PORT/USER/PASSWORD/NAME)."""
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app.config import cfg
from app.models import Base

konfigurasi = context.config
if konfigurasi.config_file_name: fileConfig(konfigurasi.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def migrasi_offline():
    """Hasilkan SQL saja (alembic upgrade head --sql), tanpa terhubung ke database."""
    context.configure(url=cfg.url_database, target_metadata=target_metadata, literal_binds=True, dialect_opts={'paramstyle': 'named'})
    with context.begin_transaction(): context.run_migrations()


def migrasi_online():
    url = cfg.url_database
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as sambungan:
        context.configure(connection=sambungan, target_metadata=target_metadata, compare_type=True,
                          render_as_batch=url.startswith('sqlite'))        # SQLite butuh mode batch untuk ALTER TABLE
        with context.begin_transaction(): context.run_migrations()


if context.is_offline_mode(): migrasi_offline()
else: migrasi_online()