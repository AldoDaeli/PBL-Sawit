"""Validasi masukan pengguna. `Validator` berisi aturan format; `Alamat` adalah value object alamat pengiriman yang sudah tervalidasi."""
import math
import re
from dataclasses import dataclass
from typing import Optional

from .errors import ApiError
from .util import Teks


class Validator:
    _USERNAME = re.compile(r'^[a-zA-Z0-9_]{4,20}$')
    _EMAIL = re.compile(r'^[^\s@]+@[^\s@]+\.[^\s@]{2,}$')
    _OTP = re.compile(r'\d{6}')

    @classmethod
    def username_ok(cls, u): return isinstance(u, str) and bool(cls._USERNAME.match(u))

    @classmethod
    def email_ok(cls, e): return isinstance(e, str) and bool(cls._EMAIL.match(e)) and len(e) <= 100

    @staticmethod
    def password_ok(p): return isinstance(p, str) and 8 <= len(p) <= 64 and bool(re.search('[a-zA-Z]', p)) and bool(re.search(r'\d', p))

    @classmethod
    def kode_otp(cls, v):
        """Kode OTP 6 angka (spasi dibuang). Lempar ApiError bila bentuknya salah."""
        kode = re.sub(r'\s', '', str(v or ''))
        if not cls._OTP.fullmatch(kode): raise ApiError('Kode OTP terdiri dari 6 angka.')
        return kode

    @staticmethod
    def to_int(v, pesan):
        """Ubah ke bilangan bulat (pecahan dibulatkan ke bawah); tolak bool, NaN, tak hingga, dan teks non-angka."""
        if isinstance(v, bool): raise ApiError(pesan)
        try: f = float(v)
        except (TypeError, ValueError): raise ApiError(pesan) from None
        if not math.isfinite(f): raise ApiError(pesan)
        return int(f)

    @staticmethod
    def bulat(v, pesan):
        """Bilangan bulat KETAT (untuk nilai uang & persen): 12, 12.0, dan '12' diterima; 12.5, '1e3', bool, NaN ditolak."""
        if isinstance(v, bool): raise ApiError(pesan)
        if isinstance(v, int): return v
        if isinstance(v, float) and math.isfinite(v) and v.is_integer(): return int(v)
        if isinstance(v, str) and re.fullmatch(r'-?\d{1,15}', v.strip()): return int(v)
        raise ApiError(pesan)

    @staticmethod
    def chat(v, maks=1000):
        """Normalkan isi chat: harus teks, tanpa karakter kontrol, maks 2 baris kosong berurutan, 1..maks karakter."""
        if not isinstance(v, str): raise ApiError('Pesan tidak valid.')
        s = Teks.chat(v)
        if not s: raise ApiError('Pesan tidak boleh kosong.')
        if len(s) > maks: raise ApiError(f'Pesan maksimal {maks} karakter.')
        return s


@dataclass(frozen=True)
class Alamat:
    """Alamat pengiriman yang sudah divalidasi dan dinormalkan (tidak bisa diubah setelah dibuat)."""
    telepon: str
    alamat: str
    kota: str
    kode_pos: str
    penerima: Optional[str] = None

    _TELEPON = re.compile(r'^(?:\+62|62|0)8\d{7,12}$')     # nomor seluler Indonesia
    _KODE_POS = re.compile(r'^\d{5}$')

    @staticmethod
    def _teks(v, nama, lo, hi):
        t = Teks.satu_baris(v)
        if not lo <= len(t) <= hi: raise ApiError(f'{nama} {lo}–{hi} karakter.')
        return t

    @classmethod
    def dari_body(cls, b, perlu_penerima=True):
        """Validasi & normalisasi alamat dari body JSON (dict). Lempar ApiError bila tidak valid."""
        telepon = re.sub(r'[\s\-.()]', '', str(b.get('telepon') or ''))
        if not cls._TELEPON.match(telepon): raise ApiError('Nomor HP tidak valid (contoh: 081234567890).')
        kode_pos = str(b.get('kodePos') or '').strip()
        if not cls._KODE_POS.match(kode_pos): raise ApiError('Kode pos harus 5 angka.')
        return cls(telepon=telepon, alamat=cls._teks(b.get('alamat'), 'Alamat', 10, 200), kota=cls._teks(b.get('kota'), 'Kota/Kabupaten', 2, 60),
                   kode_pos=kode_pos, penerima=cls._teks(b.get('penerima'), 'Nama penerima', 3, 80) if perlu_penerima else None)

    @property
    def kolom(self): return (self.telepon, self.alamat, self.kota, self.kode_pos)
