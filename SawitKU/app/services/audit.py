"""Jejak audit: siapa mengerjakan apa, kapan, dari mana. Mencakup login/logout, semua aksi admin (produk, akun, pesanan, pembayaran, chat,
ulasan), semua aksi customer (favorit, keranjang, profil, email, pesanan, bayar, terima, ulasan, chat) dan aksi tamu (daftar, lupa password,
formulir kontak), serta kejadian otomatis sistem (webhook Midtrans, pembatalan/penyelesaian otomatis pesanan).

Tiap baris: waktu, pelaku (user_id, username, peran: admin | customer | tamu | sistem), aksi (`kategori.kejadian`, mis. `produk.ubah`),
target (mis. `produk#12`, `pesanan#7`), detail (JSON: apa yang berubah), IP, dan perangkat (User-Agent).

Disimpan di dua tempat:
  1. tabel `log_audit` (admin membacanya lewat GET /api/admin/log; dihapus otomatis setelah LOG_HARI hari);
  2. berkas `logs/aktivitas.log` (berputar otomatis 1 MB x 5), berguna untuk dibaca langsung di server.

Aturan privasi: password, token, kode OTP, dan isi gambar TIDAK pernah dicatat. Teks panjang (ulasan, pesan) dipotong; isi chat customer
tidak dicatat (hanya panjangnya), sedangkan balasan admin dicatat potongan awalnya agar tindakan admin bisa dipertanggungjawabkan.
Pencatatan tidak boleh menggagalkan aksi aslinya: galat apa pun hanya jadi peringatan.
Semua endpoint yang mengubah data (POST/PUT/DELETE) tetap tercatat walau belum diberi pencatat khusus: `catat_umum` menambahkan
baris umum `lain.<endpoint>` sebagai jaring pengaman."""
import json, logging, os
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler

from flask import has_request_context, request

from ..config import AKAR
from ..models import LogAudit
from ..util import Teks, now_ms

log = logging.getLogger('sawitku')
berkas = logging.getLogger('sawitku.aktivitas')
berkas.propagate = False                      # hanya ke berkas, agar konsol tidak ganda dengan log 'sawitku'


@dataclass(frozen=True)
class Pelaku:
    """Salinan ringkas identitas pelaku pada saat kejadian (tidak ikut berubah bila objek Pengguna diubah kemudian)."""
    id: int
    username: str
    peran: str

    @classmethod
    def dari(cls, pengguna): return cls(pengguna.id, pengguna.username, pengguna.peran)


class JejakAudit:
    RAHASIA = {'password', 'password_lama', 'password_baru', 'pw', 'token', 'kode', 'otp', 'hash', 'bukti', 'secret', 'data_url'}
    ringkas = staticmethod(Teks.ringkas)

    def __init__(self, k): self.k = k

    @staticmethod
    def siapkan(cfg):
        """Pasang penulis berkas log (sekali). LOG_DIR kosong atau mode TESTING = tanpa berkas."""
        folder = (cfg.get('LOG_DIR') or '').strip()
        if cfg.get('TESTING') or not folder: return
        if not os.path.isabs(folder): folder = os.path.join(AKAR, folder)
        jalur = os.path.join(folder, 'aktivitas.log')
        if any(getattr(h, 'baseFilename', None) == jalur for h in berkas.handlers): return
        try:
            os.makedirs(folder, exist_ok=True)
            h = RotatingFileHandler(jalur, maxBytes=1_000_000, backupCount=5, encoding='utf-8')
            h.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
            berkas.addHandler(h)
            berkas.setLevel(logging.INFO)
        except OSError:
            log.warning('Folder log %s tidak bisa ditulis: log aktivitas hanya masuk ke database.', folder)

    @classmethod
    def _bersih(cls, v, dalam=0):
        """Buang kolom rahasia, potong teks panjang, batasi kedalaman dan jumlah item."""
        if isinstance(v, dict):
            return {str(k)[:40]: cls._bersih(x, dalam + 1) for k, x in list(v.items())[:30] if str(k).lower() not in cls.RAHASIA} if dalam < 4 else '…'
        if isinstance(v, (list, tuple)): return [cls._bersih(x, dalam + 1) for x in v[:20]] if dalam < 4 else '…'
        if isinstance(v, str): return v if len(v) <= 150 else v[:149] + '…'
        return v

    def catat(self, aksi, pelaku=None, target='', detail=None, peran=None):
        """Catat satu kejadian. `pelaku` = Pengguna/Pelaku (None = tamu, atau sistem bila peran='sistem'). `peran` menimpa peran bawaan.
        Kejadian peran 'sistem' tidak menandai request sebagai "sudah tercatat" (lihat catat_umum)."""
        try:
            peran = peran or (pelaku.peran if pelaku else 'tamu')
            if peran != 'sistem': self.k.tercatat = True
            ip = self.k.ip[:60]
            ua = (request.headers.get('User-Agent') or '')[:200] if has_request_context() else ''      # sapu terjadwal berjalan tanpa request
            uid, nama = (pelaku.id, pelaku.username) if pelaku else (None, '')
            d = json.dumps(self._bersih(detail), ensure_ascii=False, default=str) if detail else ''
            if len(d) > 2000: d = json.dumps({'terpotong': True})
            self.k.sesi.add(LogAudit(user_id=uid, username=nama[:30], peran=peran[:10], aksi=aksi[:40], kategori=aksi.split('.')[0][:20],
                                     target=str(target)[:80], detail=d, ip=ip, perangkat=ua, waktu=now_ms()))
            berkas.info('%s peran=%s user_id=%s username=%s target=%s ip=%s detail=%s perangkat="%s"',
                        aksi, peran, uid or '-', nama or '-', target or '-', ip, d or '-', ua)
        except Exception:
            log.warning('Gagal mencatat log aktivitas (%s)', aksi, exc_info=True)

    def catat_umum(self):
        """Jaring pengaman: request yang mengubah data tetapi belum punya pencatat khusus tetap meninggalkan jejak."""
        rute = request.url_rule.rule if request.url_rule else request.path
        self.catat('lain.' + (request.endpoint or '?').split('.')[-1], self.k.pengguna, request.path, {'metode': request.method, 'rute': rute})
