"""Keamanan: sesi berbasis JWT, RBAC, dan pembatas percobaan login.

Sesi = JWT (HS256) yang membawa `jti`; `jti` (di-hash) juga dicatat di tabel `sesi`. Tanda tangan JWT ditolak lebih dulu bila palsu/kedaluwarsa
(murah), lalu tabel `sesi` dicek agar logout, nonaktifkan akun, dan reset password bisa mencabut token seketika. Peran pengguna selalu
dibaca dari database, bukan dari isi token."""
import hashlib, logging, os, secrets, time
from functools import wraps

import jwt
from flask import request
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from ..config import AKAR, cfg
from ..errors import Terlarang, TidakTerautentikasi
from ..konteks import konteks
from ..models import GagalLogin, Sesi
from ..util import now_ms
from .dasar import Layanan

log = logging.getLogger('sawitku')


class TokenJwt:
    ALGORITMA, PENERBIT = 'HS256', 'sawitku'

    @classmethod
    def rahasia(cls):
        """JWT_SECRET dari .env. Bila kosong: dibuat sekali lalu disimpan di .jwt_secret (dibagi semua worker, tetap sama setelah restart)."""
        if cfg['JWT_SECRET']: return cfg['JWT_SECRET']
        jalur = os.path.join(AKAR, '.jwt_secret')
        for _ in range(2):
            try:
                with open(jalur, encoding='ascii') as f: s = f.read().strip()
                if len(s) >= 32:
                    cfg['JWT_SECRET'] = s
                    return s
            except OSError: pass
            try:
                fd = os.open(jalur, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, 'w', encoding='ascii') as f: f.write(secrets.token_urlsafe(48))
            except FileExistsError: time.sleep(0.05)           # worker lain sedang membuatnya
            except OSError: break
        log.warning('JWT_SECRET kosong dan .jwt_secret tidak bisa ditulis: memakai kunci acak sementara (sesi hilang saat restart). Isi JWT_SECRET di .env.')
        cfg['JWT_SECRET'] = secrets.token_urlsafe(48)
        return cfg['JWT_SECRET']

    @classmethod
    def buat(cls, jti, user_id, peran, mulai_ms, exp_ms):
        return jwt.encode({'iss': cls.PENERBIT, 'sub': str(user_id), 'jti': jti, 'role': peran, 'iat': mulai_ms // 1000, 'exp': exp_ms // 1000},
                          cls.rahasia(), algorithm=cls.ALGORITMA)

    @classmethod
    def baca(cls, token, cek_exp=True):
        """Isi token bila tanda tangan sah (dan belum kedaluwarsa), selain itu None. Algoritma dikunci: 'none' dan HS384 ditolak."""
        if not token or len(token) > 1500: return None
        try:
            return jwt.decode(token, cls.rahasia(), algorithms=[cls.ALGORITMA], issuer=cls.PENERBIT,
                              options={'require': ['exp', 'sub', 'jti', 'iss'], 'verify_exp': cek_exp})
        except jwt.PyJWTError:
            return None

    @staticmethod
    def dari_header(req):
        h = req.headers.get('authorization', '')
        return h[7:].strip() if h.lower().startswith('bearer ') else None


class ManajerSesi(Layanan):
    """Membuat, memperpanjang, dan mencabut sesi login."""

    @staticmethod
    def _th(jti): return hashlib.sha256(jti.encode()).hexdigest()

    def buat(self, pengguna):
        """Sesi baru: catat jti di database, kembalikan JWT-nya."""
        jti, sekarang = secrets.token_urlsafe(16), now_ms()
        exp = sekarang + cfg['SESI_MENIT'] * 60000
        self.sesi.add(Sesi(token_hash=self._th(jti), user_id=pengguna.id, kedaluwarsa=exp))
        return TokenJwt.buat(jti, pengguna.id, pengguna.peran, sekarang, exp)

    def keluar(self, req):
        k = TokenJwt.baca(TokenJwt.dari_header(req), cek_exp=False)
        if k: self.sesi.execute(delete(Sesi).where(Sesi.token_hash == self._th(k['jti'])))

    def cabut_semua(self, user_id):
        """Keluarkan semua sesi milik `user_id` (nonaktifkan akun, reset password)."""
        self.sesi.execute(delete(Sesi).where(Sesi.user_id == user_id))

    def pengguna_sekarang(self, req):
        """Pengguna dari JWT Bearer, atau None. Masa berlaku diperpanjang (sliding) saat sisanya kurang dari separuh:
        token baru dikirim lewat header X-Token-Baru dan frontend menggantinya."""
        k = TokenJwt.baca(TokenJwt.dari_header(req))
        if not k: return None
        s = self.sesi.scalar(select(Sesi).where(Sesi.token_hash == self._th(k['jti'])))
        if s is None or str(s.user_id) != k['sub']: return None
        u, sekarang = s.pengguna, now_ms()
        if s.sudah_habis(sekarang) or not u.aktif:
            if s.sudah_habis(sekarang): self.audit.catat('auth.habis', u)       # sesi berakhir karena tidak aktif
            self.sesi.delete(s)
            self.k.simpan()
            return None
        if s.perlu_diperpanjang(sekarang):
            s.kedaluwarsa = sekarang + cfg['SESI_MENIT'] * 60000
            self.k.token_baru = TokenJwt.buat(k['jti'], u.id, u.peran, sekarang, s.kedaluwarsa)
        return u


class PembatasLogin(Layanan):
    """Pembatas percobaan salah (login, password saat ganti email) per kunci, disimpan di database agar berlaku lintas worker."""

    def sisa_blokir(self, kunci):
        """Menit blokir yang tersisa untuk `kunci` (0 = tidak diblokir)."""
        r = self.sesi.get(GagalLogin, kunci)
        return r.menit_blokir_tersisa() if r else 0

    def catat_gagal(self, kunci, maks=None):
        if self.sesi.get(GagalLogin, kunci) is None:      # dibuat & di-commit dulu: mengunci baris yang belum ada memicu deadlock MariaDB, hitungannya hilang
            self.sesi.add(GagalLogin(kunci=kunci, n=0, blokir_hingga=0))
            try: self.k.simpan()
            except IntegrityError: self.k.batal()         # request lain baru saja membuatnya
        r = self.kunci_baris(GagalLogin, GagalLogin.kunci == kunci)
        if r: r.tambah_gagal(maks or cfg['MAKS_GAGAL'])

    def reset(self, kunci):
        self.sesi.execute(delete(GagalLogin).where(GagalLogin.kunci == kunci))


class Otorisasi:
    """Dekorator RBAC untuk rute. peran=None -> cukup login; 'customer' / 'admin' -> harus sesuai.
    Objek Pengguna diteruskan sebagai ARGUMEN POSISI PERTAMA fungsi rute: `@wajib('admin') def x(u, pid): ...`."""

    def __init__(self, peran=None): self.peran = peran

    def __call__(self, fn):
        peran = self.peran

        @wraps(fn)
        def bungkus(*a, **kw):
            k = konteks()
            u = ManajerSesi(k).pengguna_sekarang(request)
            if not u: raise TidakTerautentikasi('Silakan masuk terlebih dahulu.')
            k.pengguna = u
            if peran and u.peran != peran:
                raise Terlarang('Fitur ini khusus akun customer.' if peran == 'customer' else 'Akses ditolak.')
            if u.adalah_admin and request.method != 'GET':      # jejak audit aksi admin
                log.info('AUDIT admin=%s %s %s ip=%s', u.id, request.method, request.path, k.ip[:60])
            return fn(u, *a, **kw)
        bungkus.peran = peran or 'login'                         # dibaca halaman dokumentasi /api/docs
        return bungkus


def wajib(peran=None):
    return Otorisasi(peran)
