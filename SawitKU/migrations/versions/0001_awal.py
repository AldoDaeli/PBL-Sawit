"""awal: seluruh tabel SawitKu

Revision ID: 0001
Revises:
Create Date: 2026-11-18
"""
from alembic import op

from app.models import Base

revision = '0001_awal'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    """Buat semua tabel yang belum ada (checkfirst: aman bila sebagian tabel sudah ada dari versi lama)."""
    Base.metadata.create_all(bind=op.get_bind())


def downgrade():
    Base.metadata.drop_all(bind=op.get_bind())