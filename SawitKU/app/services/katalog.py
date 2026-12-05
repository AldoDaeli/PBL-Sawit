"""Katalog dan belanja: produk, favorit, keranjang, ulasan, dan formulir kontak."""
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, selectinload

from ..config import KATEGORI, JENIS_KONTAK
from ..errors import ApiError, Konflik, Terlarang, TidakDitemukan
from ..models import Favorit, Keranjang, PesanKontak, Pesanan, PesananItem, Produk, StatusPesanan, Ulasan, UlasanBalas
from ..util import now_ms
from ..validator import Validator
from .dasar import Layanan
from .voucher import VoucherService


class KatalogService(Layanan):
    def kategori(self): return list(KATEGORI)

    def daftar(self):
        from .pesanan import PesananService
        self.lain(PesananService).sapu()          # pesanan kedaluwarsa dibatalkan dulu agar stok yang tampil akurat
        baris = self.sesi.execute(Produk.dengan_jumlah_ulasan().order_by(Produk.id)).all()
        return self.lain(VoucherService).tempel_promo([p.ke_dict(n) for p, n in baris])

    def baris(self, pid):
        """(Produk, jumlah_ulasan) atau 404."""
        b = self.sesi.execute(Produk.dengan_jumlah_ulasan().where(Produk.id == pid)).first()
        if b is None: raise TidakDitemukan('Produk tidak ditemukan.')
        return b

    def detail(self, pid):
        p, n = self.baris(pid)
        return self.lain(VoucherService).tempel_promo([p.ke_dict(n)], rinci=True)[0]

    def ulasan_produk(self, pid):
        return [r.ke_dict() for r in self.sesi.scalars(
            select(Ulasan).options(joinedload(Ulasan.pemilik), selectinload(Ulasan.lanjutan))
            .where(Ulasan.produk_id == pid).order_by(Ulasan.dibuat.desc())).all()]


class FavoritService(Layanan):
    def daftar(self, u):
        return list(self.sesi.scalars(select(Favorit.produk_id).where(Favorit.user_id == u.id).order_by(Favorit.produk_id)).all())

    def toggle(self, u, pid):
        p = self.ambil(Produk, pid, 'Produk tidak ditemukan.')
        f = self.sesi.get(Favorit, (u.id, pid))
        if f:
            self.sesi.delete(f)
            self.audit.catat('favorit.hapus', u, f'produk#{pid}', {'produk': p.nama})
            return {'aktif': False}
        self.sesi.add(Favorit(user_id=u.id, produk_id=pid))
        self._flush_unik('Permintaan ganda, coba lagi.')
        self.audit.catat('favorit.tambah', u, f'produk#{pid}', {'produk': p.nama})
        return {'aktif': True}


class KeranjangService(Layanan):
    def daftar(self, u):
        rows = self.sesi.scalars(select(Keranjang).options(joinedload(Keranjang.produk))
                                 .where(Keranjang.user_id == u.id).order_by(Keranjang.produk_id)).all()
        return [r.ke_dict() for r in rows]

    def tambah(self, u, b):
        pid, qty = Validator.to_int(b.produkId, 'Data produk tidak valid.'), Validator.to_int(b.qty, 'Data produk tidak valid.')
        p = self.sesi.get(Produk, pid)
        if not p or qty <= 0: raise ApiError('Data produk tidak valid.')
        c = self.sesi.get(Keranjang, (u.id, pid))
        n = (c.qty if c else 0) + qty
        if n > p.stok: raise Konflik(f'Stok hanya tersisa {p.stok}.')
        if c: c.qty = n
        else:
            self.sesi.add(Keranjang(user_id=u.id, produk_id=pid, qty=n))
            self._flush_unik('Permintaan ganda, coba lagi.')
        self.audit.catat('keranjang.tambah', u, f'produk#{pid}', {'produk': p.nama, 'ditambah': qty, 'qty_di_keranjang': n})

    def ubah(self, u, pid, b):
        qty = Validator.to_int(b.qty, 'Jumlah tidak valid.')
        p = self.sesi.get(Produk, pid)
        if not p or qty < 1 or qty > p.stok: raise ApiError(f"Jumlah harus 1–{p.stok if p else 0}.")
        c = self.sesi.get(Keranjang, (u.id, pid))
        if c is None: raise TidakDitemukan('Produk tidak ada di keranjang.')
        c.qty = qty
        self.audit.catat('keranjang.ubah', u, f'produk#{pid}', {'produk': p.nama, 'qty': qty})

    def hapus(self, u, pid):
        self.sesi.execute(delete(Keranjang).where(Keranjang.user_id == u.id, Keranjang.produk_id == pid))
        self.audit.catat('keranjang.hapus', u, f'produk#{pid}')


class UlasanService(Layanan):
    def kirim(self, u, b):
        pid, rating = Validator.to_int(b.produkId, 'Produk tidak valid.'), Validator.to_int(b.rating, 'Pilih rating 1–5.')
        teks = str(b.teks or '').strip()
        if not 1 <= rating <= 5: raise ApiError('Pilih rating 1–5.')
        if not 5 <= len(teks) <= 300: raise ApiError('Ulasan 5–300 karakter.')
        sudah_beli = self.sesi.scalar(select(Pesanan.id).join(PesananItem, PesananItem.pesanan_id == Pesanan.id)
                                      .where(Pesanan.user_id == u.id, Pesanan.status == StatusPesanan.SELESAI, PesananItem.produk_id == pid).limit(1))
        if sudah_beli is None: raise Terlarang('Ulasan hanya untuk barang yang sudah diterima.')
        if self.sudah_mengulas(u.id, pid): raise Konflik('Kamu sudah mengulas produk ini.')
        self.sesi.add(Ulasan(produk_id=pid, user_id=u.id, rating=rating, teks=teks))
        try: self.sesi.flush()
        except IntegrityError: raise Konflik('Kamu sudah mengulas produk ini.') from None
        produk = self.sesi.get(Produk, pid)
        if produk: produk.hitung_ulang_rating(self.sesi)
        self.audit.catat('ulasan.kirim', u, f'produk#{pid}', {'rating': rating, 'teks': self.audit.ringkas(teks, 120)})

    def sudah_mengulas(self, uid, pid):
        return self.sesi.scalar(select(Ulasan.id).where(Ulasan.user_id == uid, Ulasan.produk_id == pid)) is not None

    def balas(self, u, rid, b):
        """Pemilik ulasan membalas komentar admin. Bergantian: hanya boleh bila pesan terakhir dari admin; maks 5 balasan pelanggan per ulasan."""
        teks = str(b.teks or '').strip()
        r = self.kunci_baris(Ulasan, Ulasan.id == rid)
        if not r or r.user_id != u.id: raise TidakDitemukan('Ulasan tidak ditemukan.')
        if not r.sudah_dibalas_admin: raise Konflik('Admin belum membalas ulasan ini.')
        if not 3 <= len(teks) <= 300: raise ApiError('Balasan 3–300 karakter.')
        if r.terakhir_dari == 'customer': raise Konflik('Tunggu balasan admin dulu.')
        if r.balasan_pelanggan >= Ulasan.MAKS_BALASAN_PELANGGAN: raise Konflik('Batas balasan untuk ulasan ini sudah tercapai.')
        r.lanjutan.append(UlasanBalas(dari='customer', user_id=u.id, teks=teks))
        self.audit.catat('ulasan.balas_customer', u, f'ulasan#{rid}', {'teks': self.audit.ringkas(teks, 120)})


class KontakService(Layanan):
    def kirim(self, b):
        self.batasi_laju('kontak', self.cfg['LAJU_KONTAK'], 600)
        nama, email, jenis, isi = str(b.nama or '').strip(), b.email, b.jenis, str(b.isi or '').strip()
        if len(nama) < 3 or len(nama) > 100: raise ApiError('Nama minimal 3 karakter.')
        if not Validator.email_ok(email): raise ApiError('Format email tidak valid.')
        if jenis not in JENIS_KONTAK: raise ApiError('Jenis pesan tidak valid.')
        if len(isi) < 10 or len(isi) > 500: raise ApiError('Pesan 10–500 karakter.')
        self.sesi.add(PesanKontak(nama=nama, email=email, jenis=jenis, isi=isi, dibuat=now_ms()))
        self.audit.catat('kontak.kirim', None, 'email:' + str(email),    # tamu lewat landing page
                         {'nama': nama, 'email': email, 'jenis': jenis, 'isi': self.audit.ringkas(isi, 120)})
