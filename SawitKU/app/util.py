"""Alat kecil tanpa ketergantungan ke database: waktu, sandi, kode OTP, URL media, JSON aman, dan penormal teks."""
import hashlib, hmac, json, re, secrets, time

from werkzeug.security import check_password_hash, generate_password_hash

from .config import cfg


def now_ms():
    return int(time.time() * 1000)


def baca_json(teks, bawaan):
    """Urai JSON dari kolom teks; nilai kosong atau rusak mengembalikan `bawaan`."""
    try: return json.loads(teks) if teks else bawaan
    except ValueError: return bawaan


class Sandi:
    """Hash password (scrypt + garam acak lewat Werkzeug)."""
    _dummy = None

    @staticmethod
    def hash(sandi): return generate_password_hash(sandi)

    @staticmethod
    def cek(hash_, sandi): return check_password_hash(hash_, sandi)

    @classmethod
    def dummy(cls):
        """Hash palsu agar login dengan username yang tidak ada tetap memakan waktu sama dengan yang ada."""
        if cls._dummy is None: cls._dummy = generate_password_hash('dummy-password-untuk-menyamakan-waktu')
        return cls._dummy


class KodeOtp:
    """Pembuatan dan pencocokan kode OTP 6 angka. Yang disimpan di database hanya hash-nya (bersama garam acak)."""

    @staticmethod
    def buat(): return f'{secrets.randbelow(10 ** 6):06d}'          # 6 angka, acak kriptografis

    @staticmethod
    def garam(): return secrets.token_hex(16)

    @staticmethod
    def hash(email, kode, garam): return hashlib.sha256(f'{garam}:{email}:{kode}'.encode()).hexdigest()

    @staticmethod
    def cocok(a, b): return hmac.compare_digest(a, b)


class UrlMedia:
    """Path media relatif (`/media/<folder>/<nama>.jpg`) <-> URL yang dikirim ke klien."""
    POLA = re.compile(r'^/media/(produk|bukti|foto|terima)/[0-9a-f]{32}\.jpg$')

    @classmethod
    def sah(cls, path): return isinstance(path, str) and bool(cls.POLA.match(path))

    PRIVAT = ('bukti', 'terima')      # bukti bayar & foto terima: hanya dilayani dengan URL bertanda tangan berumur pendek

    @staticmethod
    def _tanda(path, exp):
        from .services.keamanan import TokenJwt        # impor lambat: util.py tidak boleh bergantung ke lapisan layanan saat dimuat
        kunci = hashlib.sha256(b'media:' + TokenJwt.rahasia().encode()).digest()
        return hmac.new(kunci, f'{path}|{exp}'.encode(), hashlib.sha256).hexdigest()[:32]

    @classmethod
    def privat(cls, path): return isinstance(path, str) and path.split('/')[2:3] and path.split('/')[2] in cls.PRIVAT

    @classmethod
    def tanda_sah(cls, path, exp, tanda):
        """True bila tanda tangan cocok (konstan-waktu) dan belum kedaluwarsa."""
        try: exp = int(exp)
        except (TypeError, ValueError): return False
        return exp >= int(time.time()) and hmac.compare_digest(cls._tanda(path, exp), str(tanda or ''))

    @classmethod
    def keluar(cls, nilai):
        """Path media relatif -> URL absolut (PUBLIC_BASE_URL); media privat ditambah ?e=<kedaluwarsa>&s=<tanda tangan>.
        URL https eksternal dibiarkan. URL hanya sampai ke pihak yang berhak (API sudah memfilter pemilik pesanan / admin)."""
        if nilai and cls.POLA.match(nilai):
            if cls.privat(nilai):
                exp = int(time.time()) + cfg['MEDIA_TTL_DETIK']
                return f"{cfg['PUBLIC_BASE_URL']}{nilai}?e={exp}&s={cls._tanda(nilai, exp)}"
            return cfg['PUBLIC_BASE_URL'] + nilai
        return nilai


class Teks:
    """Pembersih teks masukan."""
    _KONTROL = re.compile(r'[\x00-\x1f\x7f]')
    # Karakter kontrol + karakter arah teks (bidi override) dibuang: dipakai untuk menyamarkan/memalsukan tampilan pesan.
    _KONTROL_CHAT = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]')

    @classmethod
    def satu_baris(cls, v):
        t = cls._KONTROL.sub(' ', str(v or '')).strip()
        return re.sub(r'\s{2,}', ' ', t)

    @classmethod
    def chat(cls, v):
        s = cls._KONTROL_CHAT.sub('', v.replace('\r\n', '\n').replace('\r', '\n'))
        return re.sub(r'\n{3,}', '\n\n', s).strip()

    @staticmethod
    def rupiah(n):
        """12500 -> 'Rp12.500' (format yang sama dengan rp() di frontend)."""
        return f'Rp{int(n):,}'.replace(',', '.')

    @staticmethod
    def ringkas(teks, n=100):
        """Potongan awal teks untuk detail log."""
        t = ' '.join(str(teks or '').split())
        return t if len(t) <= n else t[:n - 1] + '…'
