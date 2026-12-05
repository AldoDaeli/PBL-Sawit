"""Layanan khusus admin: produk, pengguna, ulasan, pesan kontak, dan log audit. (Pesanan admin ada di services/pesanan.py.)"""
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.orm import joinedload, selectinload

from ..config import KATEGORI
from ..errors import ApiError, Konflik, TidakDitemukan
from ..models import LogAudit, Pengguna, PesanKontak, Produk, Ulasan, UlasanBalas
from ..util import now_ms
from ..validator import Validator
from .dasar import Layanan
from .gambar import PenyimpanGambar
from .katalog import KatalogService
from .keamanan import ManajerSesi


@dataclass
class DataProduk:
    """Isian produk dari form admin yang sudah divalidasi."""
    nama: str
    kategori: str
    harga: int
    stok: int
    deskripsi: str
    spesifikasi: dict
    best_seller: bool

    @classmethod
    def dari_body(cls, b):
        nama = str(b.get('nama') or '').strip()
        harga, stok = Validator.to_int(b.get('harga'), 'Harga tidak valid.'), Validator.to_int(b.get('stok'), 'Stok tidak valid.')
        if not 3 <= len(nama) <= 80: raise ApiError('Nama produk 3–80 karakter.')
        if b.get('kategori') not in KATEGORI: raise ApiError('Kategori tidak valid.')
        if not 1000 <= harga <= 100_000_000: raise ApiError('Harga tidak valid.')
        if not 0 <= stok <= 100_000: raise ApiError('Stok tidak valid.')
        if isinstance(b.get('spesifikasi'), dict):
            pasangan = [(str(k)[:30], str(v)[:120]) for k, v in b['spesifikasi'].items()]
        else:   # format teks "Nama: nilai" per baris, seperti form admin. Baris yang salah format DITOLAK dengan pesan, bukan dibuang diam-diam
            pasangan = []
            for n, baris in enumerate(str(b.get('spek') or '').splitlines(), 1):
                if not baris.strip(): continue
                a, pemisah, v = baris.partition(':')
                if not pemisah: a, pemisah, v = baris.partition('=')
                if not (a.strip() and v.strip()):
                    raise ApiError(f'Spesifikasi baris {n} harus berbentuk "Nama: nilai", contoh "Tinggi: 40 cm".')
                if len(a.strip()) > 30 or len(v.strip()) > 120:
                    raise ApiError(f'Spesifikasi baris {n} terlalu panjang (nama maks 30 karakter, nilai maks 120 karakter).')
                pasangan.append((a, v))
        if len(pasangan) > 12: raise ApiError('Spesifikasi maksimal 12 baris.')
        return cls(nama=nama, kategori=b['kategori'], harga=harga, stok=stok, deskripsi=str(b.get('deskripsi') or '').strip()[:400],
                   spesifikasi={k.strip(): v.strip() for k, v in pasangan}, best_seller=bool(b.get('bestSeller')))

    def terapkan(self, p):
        p.nama, p.kategori, p.harga, p.stok, p.deskripsi, p.best_seller = self.nama, self.kategori, self.harga, self.stok, self.deskripsi, self.best_seller
        p.set_spek(self.spesifikasi)


class AdminProdukService(Layanan):
    RINGKAS = ('deskripsi', 'spesifikasi')

    def buat(self, adm, b):
        d = DataProduk.dari_body(b.data())
        if not b.gambar: raise ApiError('Foto produk wajib (URL https atau unggah gambar).')
        p = Produk(terjual=0, rating=0, dibuat=now_ms(), gambar=self.lain(PenyimpanGambar).selesaikan(b.gambar, 'produk'))
        d.terapkan(p)
        self.sesi.add(p)
        self.sesi.flush()
        self.audit.catat('produk.tambah', adm, f'produk#{p.id}', {'nama': p.nama, 'kategori': p.kategori, 'harga': p.harga, 'stok': p.stok,
                                                                 'best_seller': bool(p.best_seller), 'deskripsi': self.audit.ringkas(p.deskripsi, 100)})
        return self.lain(KatalogService).detail(p.id)

    def ubah(self, adm, pid, b):
        p = self.kunci_baris(Produk, Produk.id == pid)
        if not p: raise TidakDitemukan('Produk tidak ditemukan.')
        d = DataProduk.dari_body(b.data())
        lama = {k: getattr(p, k) for k in ('nama', 'kategori', 'harga', 'stok', 'deskripsi', 'spesifikasi', 'gambar')}
        lama_bs = bool(p.best_seller)
        gambar = self.lain(PenyimpanGambar).selesaikan(b.gambar, 'produk', saat_ini=lama['gambar']) if b.gambar else lama['gambar']
        d.terapkan(p)
        p.gambar = gambar
        jejak = {}
        for k in ('nama', 'kategori', 'harga', 'stok', 'deskripsi', 'spesifikasi'):
            baru = getattr(p, k)
            if lama[k] != baru:
                jejak[k] = [self.audit.ringkas(str(lama[k]), 100), self.audit.ringkas(str(baru), 100)] if k in self.RINGKAS else [lama[k], baru]
        if lama_bs != bool(p.best_seller): jejak['best_seller'] = [lama_bs, bool(p.best_seller)]
        if gambar != lama['gambar']: jejak['gambar'] = 'diganti'
        self.audit.catat('produk.ubah', adm, f'produk#{pid}', {'nama': lama['nama'], 'perubahan': jejak or 'tidak ada perubahan'})
        if gambar != lama['gambar']:
            self.k.simpan()
            self.lain(PenyimpanGambar).hapus(lama['gambar'], aman=True)
        self.sesi.flush()
        return self.lain(KatalogService).detail(pid)

    def hapus(self, adm, pid):
        p = self.sesi.get(Produk, pid)
        if not p: raise TidakDitemukan('Produk tidak ditemukan.')
        self.audit.catat('produk.hapus', adm, f'produk#{pid}', {'nama': p.nama, 'kategori': p.kategori, 'harga': p.harga, 'stok_terakhir': p.stok})
        gambar = p.gambar
        self.sesi.delete(p)       # keranjang/favorit/ulasan ikut terhapus (ON DELETE CASCADE); riwayat pesanan tetap (salinan item)
        self.sesi.flush()
        self.k.simpan()
        self.lain(PenyimpanGambar).hapus(gambar, aman=True)


class AdminService(Layanan):
    # ---------------- Pengguna ----------------
    def pengguna(self):
        return [u.ke_dict() for u in self.sesi.scalars(select(Pengguna).where(Pengguna.peran == Pengguna.CUSTOMER).order_by(Pengguna.id)).all()]

    def toggle_pengguna(self, adm, uid):
        u = self.kunci_baris(Pengguna, Pengguna.id == uid, Pengguna.peran == Pengguna.CUSTOMER)
        if not u: raise TidakDitemukan('Akun tidak dapat diubah.')
        u.aktif = not u.aktif
        if not u.aktif: self.lain(ManajerSesi).cabut_semua(uid)        # akun dinonaktifkan -> langsung keluar
        self.audit.catat('pengguna.aktifkan' if u.aktif else 'pengguna.nonaktifkan', adm, f'pengguna#{uid}',
                         {'username': u.username, 'sesi_dicabut': not u.aktif})
        return {'aktif': bool(u.aktif)}

    # ---------------- Ulasan ----------------
    def ulasan(self):
        rows = self.sesi.scalars(select(Ulasan).options(joinedload(Ulasan.pemilik), joinedload(Ulasan.produk), selectinload(Ulasan.lanjutan))
                                 .order_by(Ulasan.dibuat.desc())).unique().all()
        return [{**r.ke_dict(), 'produk': r.produk.nama if r.produk else '-'} for r in rows]

    def balas_ulasan(self, adm, rid, b):
        """Balasan pertama admin disimpan di ulasan (boleh diubah selama pelanggan belum membalas).
        Setelah pelanggan membalas, balasan admin berikutnya ditambahkan sebagai percakapan lanjutan."""
        teks = str(b.teks or '').strip()
        r = self.kunci_baris(Ulasan, Ulasan.id == rid)
        if not r: raise TidakDitemukan('Ulasan tidak ditemukan.')
        if not 3 <= len(teks) <= 300: raise ApiError('Komentar 3–300 karakter.')
        ubah = bool(not r.lanjutan and r.balasan_teks)
        if not r.lanjutan: r.balasan_teks, r.balasan_dibuat = teks, now_ms()
        elif r.terakhir_dari == 'customer': r.lanjutan.append(UlasanBalas(dari='admin', user_id=adm.id, teks=teks))
        else: raise Konflik('Tunggu pelanggan membalas dulu.')
        self.audit.catat('ulasan.balas_admin', adm, f'ulasan#{rid}', {'pelanggan_id': r.user_id, 'produk_id': r.produk_id,
                                                                    'isi': self.audit.ringkas(teks, 100), 'ubah_balasan': ubah, 'panjang': len(teks)})

    # ---------------- Kontak & log ----------------
    def kontak(self):
        return [m.ke_dict() for m in self.sesi.scalars(select(PesanKontak).order_by(PesanKontak.dibuat.desc())).all()]

    @staticmethod
    def _angka(v):
        """Parameter query opsional: bilangan bulat, atau None bila kosong/tidak valid (filter diabaikan)."""
        try: return int(v)
        except (TypeError, ValueError): return None

    def log(self, a):
        """Filter (semua opsional): aksi (kode persis, mis. produk.hapus), kategori (auth, produk, pesanan, ...), peran (admin|customer|tamu|sistem),
        q (username / IP / target / isi detail), dari & sampai (ms epoch), hal, per (maks 200). Terbaru dulu."""
        syarat = []
        for kolom in ('aksi', 'kategori', 'peran'):
            v = (a.get(kolom) or '').strip()[:40]
            if v: syarat.append(getattr(LogAudit, kolom) == v)
        q = (a.get('q') or '').strip()[:60]
        if q:
            pola = f'%{q}%'
            syarat.append(or_(LogAudit.username.like(pola), LogAudit.ip.like(pola), LogAudit.target.like(pola), LogAudit.detail.like(pola)))
        dari, sampai = self._angka(a.get('dari')), self._angka(a.get('sampai'))
        if dari is not None: syarat.append(LogAudit.waktu >= dari)
        if sampai is not None: syarat.append(LogAudit.waktu <= sampai)
        per, hal = min(max(self._angka(a.get('per')) or 50, 1), 200), max(self._angka(a.get('hal')) or 1, 1)
        total = self.sesi.scalar(select(func.count()).select_from(LogAudit).where(*syarat))
        rows = self.sesi.scalars(select(LogAudit).where(*syarat).order_by(LogAudit.waktu.desc(), LogAudit.id.desc())
                                 .limit(per).offset((hal - 1) * per)).all()
        return {'total': total, 'hal': hal, 'per': per, 'items': [r.ke_dict() for r in rows]}
