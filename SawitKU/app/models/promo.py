"""Entitas promo: voucher potongan harga (untuk seluruh barang atau satu produk). Aturan hitungnya ada di app/diskon.py."""
from typing import Optional

from sqlalchemy import BigInteger, Boolean, CheckConstraint, ForeignKey, Index, Integer, String, or_, update
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..diskon import AturanVoucher
from ..util import now_ms
from .dasar import ModelDasar, tabel
from .katalog import Produk


class Voucher(ModelDasar):
    """Kode voucher. Kuota dipakai lewat UPDATE atomik (aman dari balapan) dan dikembalikan bila pesanannya batal."""
    __tablename__ = 'voucher'
    __table_args__ = tabel(CheckConstraint("jenis IN ('persen','nominal')", name='ck_voucher_jenis'),
                           CheckConstraint("cakupan IN ('semua','produk')", name='ck_voucher_cakupan'),
                           CheckConstraint('nilai > 0', name='ck_voucher_nilai'), CheckConstraint('terpakai >= 0', name='ck_voucher_terpakai'),
                           Index('idx_voucher_produk', 'produk_id'))

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kode: Mapped[str] = mapped_column(String(20), unique=True)                 # selalu huruf besar
    jenis: Mapped[str] = mapped_column(String(8))
    nilai: Mapped[int] = mapped_column(Integer)
    cakupan: Mapped[str] = mapped_column(String(8), default=AturanVoucher.SEMUA)
    # Produk dihapus -> vouchernya ikut terhapus (bukan berubah menjadi voucher semua produk). Riwayat pesanan menyimpan salinan kodenya.
    produk_id: Mapped[Optional[int]] = mapped_column(ForeignKey('produk.id', ondelete='CASCADE'))
    min_belanja: Mapped[int] = mapped_column(Integer, default=0)
    maks_diskon: Mapped[int] = mapped_column(Integer, default=0)
    kuota: Mapped[int] = mapped_column(Integer, default=0)
    terpakai: Mapped[int] = mapped_column(Integer, default=0)
    maks_per_pengguna: Mapped[int] = mapped_column(Integer, default=1)
    mulai: Mapped[Optional[int]] = mapped_column(BigInteger)
    berakhir: Mapped[Optional[int]] = mapped_column(BigInteger)
    aktif: Mapped[bool] = mapped_column(Boolean, default=True)
    publik: Mapped[bool] = mapped_column(Boolean, default=True)                # tampil di katalog & keranjang
    dibuat: Mapped[int] = mapped_column(BigInteger, default=now_ms)

    produk: Mapped[Optional[Produk]] = relationship()

    @property
    def aturan(self):
        return AturanVoucher(kode=self.kode, jenis=self.jenis, nilai=self.nilai, cakupan=self.cakupan, produk_id=self.produk_id,
                             min_belanja=self.min_belanja or 0, maks_diskon=self.maks_diskon or 0, kuota=self.kuota or 0,
                             terpakai=self.terpakai or 0, mulai=self.mulai, berakhir=self.berakhir, aktif=bool(self.aktif))

    @classmethod
    def pakai_kuota(cls, sesi, vid):
        """Tambah `terpakai` HANYA bila kuota masih ada (UPDATE ... WHERE kuota = 0 OR terpakai < kuota). True bila berhasil."""
        hasil = sesi.execute(update(cls).where(cls.id == vid, or_(cls.kuota == 0, cls.terpakai < cls.kuota)).values(terpakai=cls.terpakai + 1))
        return hasil.rowcount == 1

    @classmethod
    def kembalikan_kuota(cls, sesi, vid):
        sesi.execute(update(cls).where(cls.id == vid, cls.terpakai > 0).values(terpakai=cls.terpakai - 1))

    def ke_dict_publik(self):
        """Yang boleh dilihat pembeli (tanpa angka kuota)."""
        return {'kode': self.kode, 'jenis': self.jenis, 'nilai': self.nilai, 'cakupan': self.cakupan, 'produkId': self.produk_id,
                'produk': self.produk.nama if self.produk else None, 'minBelanja': self.min_belanja or 0, 'maksDiskon': self.maks_diskon or 0,
                'berakhir': self.berakhir, 'ringkasan': self.aturan.ringkasan()}

    def ke_dict(self, sekarang=None):
        return {**self.ke_dict_publik(), 'id': self.id, 'kuota': self.kuota or 0, 'terpakai': self.terpakai or 0,
                'maksPerPengguna': self.maks_per_pengguna, 'mulai': self.mulai, 'aktif': bool(self.aktif), 'publik': bool(self.publik),
                'status': self.aturan.status(sekarang or now_ms()), 'dibuat': self.dibuat}
