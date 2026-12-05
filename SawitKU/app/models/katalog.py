"""Entitas katalog: produk, favorit, keranjang, ulasan beserta balasannya."""
import json
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint,
                        func, select, update)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..util import UrlMedia, baca_json, now_ms
from .akun import Pengguna
from .dasar import ModelDasar, tabel


class Produk(ModelDasar):
    """Barang dagangan. Stok dikurangi/dikembalikan lewat UPDATE atomik agar aman dari balapan antar request."""
    __tablename__ = 'produk'
    __table_args__ = tabel(CheckConstraint('harga >= 0', name='ck_produk_harga'), CheckConstraint('stok >= 0', name='ck_produk_stok'),
                           Index('idx_produk_kategori', 'kategori'))

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nama: Mapped[str] = mapped_column(String(80))
    kategori: Mapped[str] = mapped_column(String(40))
    harga: Mapped[int] = mapped_column(Integer)
    stok: Mapped[int] = mapped_column(Integer, default=0)
    terjual: Mapped[int] = mapped_column(Integer, default=0)
    rating: Mapped[float] = mapped_column(Numeric(2, 1, asdecimal=False), default=0)    # rata-rata ulasan 1-5, 0 = belum ada ulasan
    best_seller: Mapped[bool] = mapped_column(Boolean, default=False)
    gambar: Mapped[str] = mapped_column(String(500))
    deskripsi: Mapped[str] = mapped_column(String(400), default='')
    spesifikasi: Mapped[str] = mapped_column(Text, default='{}')
    dibuat: Mapped[int] = mapped_column(BigInteger, default=now_ms)

    # ---- perilaku ----
    @property
    def daftar_spek(self): return baca_json(self.spesifikasi, {})

    def set_spek(self, kamus): self.spesifikasi = json.dumps(kamus, ensure_ascii=False)

    @staticmethod
    def dengan_jumlah_ulasan():
        """SELECT produk + jumlah ulasannya (satu query, tanpa N+1). Baris = (Produk, n_ulasan)."""
        n = select(func.count(Ulasan.id)).where(Ulasan.produk_id == Produk.id).correlate(Produk).scalar_subquery()
        return select(Produk, n.label('n_ulasan'))

    @classmethod
    def ambil_stok(cls, sesi, produk_id, qty):
        """Kurangi stok HANYA bila cukup (UPDATE ... WHERE stok >= qty). True bila berhasil."""
        hasil = sesi.execute(update(cls).where(cls.id == produk_id, cls.stok >= qty).values(stok=cls.stok - qty))
        return hasil.rowcount == 1

    @classmethod
    def kembalikan_stok(cls, sesi, produk_id, qty):
        sesi.execute(update(cls).where(cls.id == produk_id).values(stok=cls.stok + qty))

    @classmethod
    def tambah_terjual(cls, sesi, produk_id, qty):
        sesi.execute(update(cls).where(cls.id == produk_id).values(terjual=cls.terjual + qty))

    def hitung_ulang_rating(self, sesi):
        """Rating = rata-rata ulasan (1–5, satu desimal, pembulatan ke atas pada .x5); tanpa ulasan = 0."""
        rata = sesi.scalar(select(func.avg(Ulasan.rating)).where(Ulasan.produk_id == self.id))
        self.rating = float(Decimal(str(rata)).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)) if rata is not None else 0

    def ke_dict(self, n_ulasan=0):
        return {'id': self.id, 'nama': self.nama, 'kategori': self.kategori, 'harga': self.harga, 'stok': self.stok,
                'terjual': self.terjual, 'rating': float(self.rating or 0), 'jumlahUlasan': n_ulasan or 0, 'bestSeller': bool(self.best_seller),
                'gambar': UrlMedia.keluar(self.gambar), 'deskripsi': self.deskripsi, 'spesifikasi': self.daftar_spek, 'dibuat': self.dibuat}


class Favorit(ModelDasar):
    __tablename__ = 'favorit'
    __table_args__ = tabel()

    user_id: Mapped[int] = mapped_column(ForeignKey('pengguna.id', ondelete='CASCADE'), primary_key=True)
    produk_id: Mapped[int] = mapped_column(ForeignKey('produk.id', ondelete='CASCADE'), primary_key=True)


class Keranjang(ModelDasar):
    __tablename__ = 'keranjang'
    __table_args__ = tabel(CheckConstraint('qty > 0', name='ck_keranjang_qty'))

    user_id: Mapped[int] = mapped_column(ForeignKey('pengguna.id', ondelete='CASCADE'), primary_key=True)
    produk_id: Mapped[int] = mapped_column(ForeignKey('produk.id', ondelete='CASCADE'), primary_key=True)
    qty: Mapped[int] = mapped_column(Integer)
    produk: Mapped[Produk] = relationship()

    def ke_dict(self):
        return {'produkId': self.produk_id, 'qty': self.qty, 'p': self.produk.ke_dict()}


class Ulasan(ModelDasar):
    """Ulasan satu pembeli untuk satu produk (unik per pasangan). Balasan pertama admin disimpan di baris ini; percakapan
    lanjutan admin <-> pemilik ulasan ada di `lanjutan`."""
    __tablename__ = 'ulasan'
    __table_args__ = tabel(UniqueConstraint('produk_id', 'user_id', name='uq_ulasan_produk_user'),
                           CheckConstraint('rating BETWEEN 1 AND 5', name='ck_ulasan_rating'))
    MAKS_BALASAN_PELANGGAN = 5

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    produk_id: Mapped[int] = mapped_column(ForeignKey('produk.id', ondelete='CASCADE'))
    user_id: Mapped[int] = mapped_column(ForeignKey('pengguna.id', ondelete='CASCADE'))
    rating: Mapped[int] = mapped_column(Integer)
    teks: Mapped[str] = mapped_column(String(300))
    balasan_teks: Mapped[Optional[str]] = mapped_column(String(300))
    balasan_dibuat: Mapped[Optional[int]] = mapped_column(BigInteger)
    dibuat: Mapped[int] = mapped_column(BigInteger, default=now_ms)

    pemilik: Mapped[Pengguna] = relationship()
    produk: Mapped[Produk] = relationship()
    lanjutan: Mapped[list['UlasanBalas']] = relationship(back_populates='ulasan', order_by='UlasanBalas.id', cascade='all, delete-orphan',
                                                         passive_deletes=True)

    @property
    def sudah_dibalas_admin(self): return bool(self.balasan_teks)

    @property
    def terakhir_dari(self):
        """'customer' / 'admin' dari balasan lanjutan terakhir; None bila belum ada lanjutan."""
        return self.lanjutan[-1].dari if self.lanjutan else None

    @property
    def balasan_pelanggan(self): return sum(1 for x in self.lanjutan if x.dari == 'customer')

    def ke_dict(self):
        return {'id': self.id, 'produkId': self.produk_id, 'userId': self.user_id, 'nama': self.pemilik.username,
                'rating': self.rating, 'teks': self.teks, 'dibuat': self.dibuat,
                'balasan': {'teks': self.balasan_teks, 'dibuat': self.balasan_dibuat} if self.balasan_teks else None,
                'lanjutan': [x.ke_dict() for x in self.lanjutan]}


class UlasanBalas(ModelDasar):
    """Balasan lanjutan (bergantian admin dan pemilik ulasan)."""
    __tablename__ = 'ulasan_balas'
    __table_args__ = tabel(Index('idx_ulasan_balas', 'ulasan_id', 'id'))

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ulasan_id: Mapped[int] = mapped_column(ForeignKey('ulasan.id', ondelete='CASCADE'))
    dari: Mapped[str] = mapped_column(String(8))
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey('pengguna.id', ondelete='SET NULL'))
    teks: Mapped[str] = mapped_column(String(300))
    dibuat: Mapped[int] = mapped_column(BigInteger, default=now_ms)
    ulasan: Mapped[Ulasan] = relationship(back_populates='lanjutan')

    def ke_dict(self): return {'dari': self.dari, 'teks': self.teks, 'dibuat': self.dibuat}
