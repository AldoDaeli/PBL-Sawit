"""Konfigurasi aplikasi. Nilai dibaca dari .env (python-dotenv); tanpa .env dipakai nilai bawaan.

`Konfigurasi` adalah satu objek yang bisa dibaca sebagai atribut (`cfg.OTP_MENIT`) maupun kamus (`cfg['OTP_MENIT']`).
`cfg` dipakai seluruh aplikasi; `muat()` mengisinya ulang (dipakai `create_app` dan tes)."""
import os, re
from collections.abc import MutableMapping

from dotenv import load_dotenv

load_dotenv()

AKAR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
KATEGORI = ['Tanaman Hias Daun', 'Tanaman Berbunga', 'Sukulen & Kaktus', 'Tanaman Gantung', 'Pot & Media Tanam', 'Perawatan']
JENIS_KONTAK = ('Pertanyaan', 'Keluhan', 'Kerja sama')
# (nilai 'min-maks' dalam Rupiah, label) untuk filter harga di katalog; dirender lewat template Jinja
RENTANG_HARGA = (('0-50000', 'Di bawah Rp50 rb'), ('50000-100000', 'Rp50 rb – 100 rb'), ('100000-200000', 'Rp100 rb – 200 rb'),
                 ('200000-99999999', 'Di atas Rp200 rb'))


class Konfigurasi(MutableMapping):
    """Pengaturan aplikasi yang dibaca dari environment. Berperilaku seperti kamus yang bisa diubah (dipakai tes) dan seperti objek
    beratribut (dipakai kode aplikasi)."""

    def __init__(self):
        self._nilai = {}
        self.muat()

    # ---- pembacaan environment ----
    @staticmethod
    def _int(kunci, bawaan): return int(os.getenv(kunci, bawaan))

    @staticmethod
    def _bool(kunci): return os.getenv(kunci, '0').strip() == '1'

    @staticmethod
    def _teks(kunci, bawaan=''): return os.getenv(kunci, bawaan).strip()

    def _dari_env(self):
        i, b, t = self._int, self._bool, self._teks
        return {
            # ---- Database (MariaDB lewat SQLAlchemy). DB_URL (opsional) menimpa DB_HOST/PORT/USER/PASSWORD/NAME. ----
            'DB_URL': t('DB_URL'),
            'DB_HOST': os.getenv('DB_HOST', '127.0.0.1'), 'DB_PORT': i('DB_PORT', 3306), 'DB_USER': os.getenv('DB_USER', 'sawitku'),
            'DB_PASSWORD': os.getenv('DB_PASSWORD', ''), 'DB_NAME': os.getenv('DB_NAME', 'sawitku'),
            'DB_ECHO': b('DB_ECHO'),                           # 1 = cetak semua SQL yang dibuat ORM (untuk belajar/debug)
            # ---- Web ----
            'CORS_ORIGINS': [o.strip() for o in os.getenv('CORS_ORIGINS', '').split(',') if o.strip()],
            # Kosong = URL gambar relatif (/media/...), cocok karena frontend & API satu origin.
            'PUBLIC_BASE_URL': os.getenv('PUBLIC_BASE_URL', '').rstrip('/'),
            'FRONTEND_DIR': os.path.abspath(os.getenv('FRONTEND_DIR', os.path.join(AKAR, 'frontend'))),
            'UPLOAD_DIR': os.path.abspath(os.getenv('UPLOAD_DIR', os.path.join(AKAR, 'uploads'))),
            'MAKS_BODY_MB': 6,
            # Jumlah proxy tepercaya di depan aplikasi (mis. 1 untuk Nginx) agar IP klien benar. 0 = langsung tanpa proxy.
            'PROXY_HOPS': i('PROXY_HOPS', 0),
            'DEBUG': b('DEBUG'),
            # Dokumentasi API (/api/docs, /api/openapi.json) membuka peta seluruh endpoint: hanya aktif bila API_DOCS=1 atau DEBUG=1.
            'API_DOCS': b('API_DOCS') or b('DEBUG'),
            # Host https yang boleh dipakai sebagai URL gambar produk (dipakai juga di CSP img-src). Kosong = hanya gambar unggahan.
            # Bawaan memuat host gambar demo di seed; kosongkan di produksi dan unggah gambar langsung.
            'GAMBAR_HOST_BOLEH': [h.strip().lower() for h in os.getenv('GAMBAR_HOST_BOLEH', 'loremflickr.com').split(',')
                                  if re.fullmatch(r'[a-z0-9.-]{3,100}', h.strip().lower())],
            'MEDIA_TTL_DETIK': i('MEDIA_TTL_DETIK', 3600),   # masa berlaku URL bertanda tangan untuk media privat (bukti bayar, foto terima)
            # ---- Sesi & JWT ----
            # Kosong = dibuat otomatis lalu disimpan di berkas .jwt_secret (lihat TokenJwt.rahasia).
            'JWT_SECRET': t('JWT_SECRET'),
            'SESI_MENIT': i('SESI_MENIT', 20),             # masa berlaku token; diperpanjang selama pengguna aktif
            'MAKS_GAGAL': i('MAKS_GAGAL', 5), 'BLOKIR_MENIT': i('BLOKIR_MENIT', 5),
            # ---- Pesanan ----
            'BATAS_BAYAR_JAM': i('BATAS_BAYAR_JAM', 24),
            'AUTO_TERIMA_JAM': i('AUTO_TERIMA_JAM', 24),    # pesanan 'dikirim' yang sudah ditandai tiba otomatis selesai setelah ini
            'MAKS_MB': i('MAKS_MB', 2),
            'MAKS_PESANAN_TERTUNDA': i('MAKS_PESANAN_TERTUNDA', 5),   # pesanan 'menunggu_bayar' per pengguna (cegah penimbunan stok)
            'SWEEP_INTERVAL_MS': 10_000,
            # ---- Log aktivitas masuk/keluar ----
            'LOG_DIR': os.getenv('LOG_DIR', 'logs').strip(),   # folder berkas aktivitas.log; kosong = hanya database
            'LOG_HARI': i('LOG_HARI', 180),                    # baris log di database dihapus setelah sekian hari
            # ---- Pembatas laju & chat ----
            'LAJU_DAFTAR': i('LAJU_DAFTAR', 10), 'LAJU_KONTAK': i('LAJU_KONTAK', 5),   # per IP per 10 menit
            'LAJU_CHAT': i('LAJU_CHAT', 20), 'CHAT_MAKS_BERUNTUN': i('CHAT_MAKS_BERUNTUN', 30),
            'LAMBAT_MS': i('LAMBAT_MS', 300),               # request lebih lama dari ini dicatat sebagai LAMBAT di log
            # ---- OTP email ----
            'OTP_MENIT': i('OTP_MENIT', 10), 'OTP_MAKS_SALAH': i('OTP_MAKS_SALAH', 5), 'OTP_JEDA_DETIK': i('OTP_JEDA_DETIK', 60),
            'OTP_MAKS_KIRIM': i('OTP_MAKS_KIRIM', 5), 'LAJU_OTP': i('LAJU_OTP', 30),
            # Tanpa SMTP_HOST, OTP ditolak (503) kecuali OTP_CETAK_KODE=1 (khusus pengembangan lokal: kode dicetak di terminal).
            'OTP_CETAK_KODE': b('OTP_CETAK_KODE'),
            'SMTP_HOST': t('SMTP_HOST'), 'SMTP_PORT': i('SMTP_PORT', 587), 'SMTP_USER': t('SMTP_USER'),
            'SMTP_PASSWORD': os.getenv('SMTP_PASSWORD', ''), 'SMTP_FROM': t('SMTP_FROM') or t('SMTP_USER'),
            'SMTP_MODE': t('SMTP_MODE', 'starttls').lower(),       # starttls (587) | ssl (465) | none
            # ---- Midtrans (Core API: QRIS + Virtual Account) ----
            'MIDTRANS_SERVER_KEY': t('MIDTRANS_SERVER_KEY'),
            'MIDTRANS_PRODUKSI': b('MIDTRANS_PRODUKSI'),            # 0 = sandbox, 1 = produksi
        }

    def muat(self, overrides=None):
        """Isi ulang dari .env lalu timpa dengan `overrides`. Objek yang sama dipertahankan (diubah di tempat)."""
        self._nilai.clear()
        self._nilai.update(self._dari_env())
        if overrides: self._nilai.update(overrides)
        return self

    @property
    def url_database(self):
        """URL SQLAlchemy: DB_URL bila diisi, selain itu dirakit dari DB_HOST/PORT/USER/PASSWORD/NAME (MariaDB lewat PyMySQL)."""
        if self._nilai['DB_URL']: return self._nilai['DB_URL']
        from sqlalchemy.engine import URL
        return URL.create('mysql+pymysql', username=self['DB_USER'], password=self['DB_PASSWORD'], host=self['DB_HOST'],
                          port=self['DB_PORT'], database=self['DB_NAME'], query={'charset': 'utf8mb4'}).render_as_string(hide_password=False)

    # ---- protokol kamus ----
    def __getitem__(self, kunci): return self._nilai[kunci]
    def __setitem__(self, kunci, nilai): self._nilai[kunci] = nilai
    def __delitem__(self, kunci): del self._nilai[kunci]
    def __iter__(self): return iter(self._nilai)
    def __len__(self): return len(self._nilai)

    def __getattr__(self, nama):
        if nama.startswith('_'): raise AttributeError(nama)
        try: return self._nilai[nama]
        except KeyError: raise AttributeError(nama) from None


cfg = Konfigurasi()


def muat(overrides=None):
    return cfg.muat(overrides)
