"""voucher: tabel voucher + kolom subtotal/diskon/voucher di pesanan

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-05

Idempoten: revisi 0001 memanggil create_all dari model terbaru, jadi pada database BARU tabel & kolom ini sudah ada;
pada database LAMA (sudah di-stamp 0001) semuanya ditambahkan di sini.
"""
import sqlalchemy as sa
from alembic import op

from app.models import Voucher

revision = '0002'
down_revision = '0001_awal'
branch_labels = None
depends_on = None

FK = 'fk_pesanan_voucher'          # nama sama dengan ForeignKey di model Pesanan.voucher_id


def kolom_pesanan():
    """Kolom baru pesanan (objek Column baru tiap panggilan: satu Column tidak boleh dipasang ke dua tabel)."""
    return (sa.Column('subtotal', sa.BigInteger(), nullable=True),
            sa.Column('diskon', sa.BigInteger(), nullable=False, server_default='0'),
            sa.Column('voucher_id', sa.Integer(), nullable=True),
            sa.Column('voucher_kode', sa.String(20), nullable=True))


def upgrade():
    bind = op.get_bind()
    Voucher.__table__.create(bind, checkfirst=True)
    ada = {k['name'] for k in sa.inspect(bind).get_columns('pesanan')}
    baru = [k for k in kolom_pesanan() if k.name not in ada]
    if not baru: return
    with op.batch_alter_table('pesanan') as t:
        for k in baru: t.add_column(k)
        if 'voucher_id' not in ada: t.create_foreign_key(FK, 'voucher', ['voucher_id'], ['id'], ondelete='SET NULL')


def downgrade():
    with op.batch_alter_table('pesanan') as t:
        t.drop_constraint(FK, type_='foreignkey')
        for k in reversed(kolom_pesanan()): t.drop_column(k.name)
    op.drop_table('voucher')
