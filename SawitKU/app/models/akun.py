"""Entitas akun: pengguna, sesi login, pembatas percobaan login, dan kode OTP (daftar, ganti email, lupa password)."""
from typing import Optional

from sqlalchemy import BigInteger, Boolean, CheckConstraint, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..config import cfg
from ..util import KodeOtp, Sandi, UrlMedia, now_ms
from .dasar import ModelDasar, tabel


class Pengguna(ModelDasar):
    """Akun pengguna (admin atau customer) beserta alamat pengiriman utamanya."""
    __tablename__ = 'pengguna'
    __table_args__ = tabel(CheckConstraint("peran IN ('admin','customer')", name='ck_pengguna_peran'))
    ADMIN, CUSTOMER = 'admin', 'customer'

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(20), unique=True)
    email: Mapped[str] = mapped_column(String(100), unique=True)
    hash: Mapped[str] = mapped_column(String(255))
    peran: Mapped[str] = mapped_column(String(10), default=CUSTOMER)
    aktif: Mapped[bool] = mapped_column(Boolean, default=True)
    foto: Mapped[Optional[str]] = mapped_column(String(255))
    # Alamat pengiriman utama (opsional; mengisi otomatis form checkout)
    telepon: Mapped[Optional[str]] = mapped_column(String(20))
    alamat: Mapped[Optional[str]] = mapped_column(String(255))
    kota: Mapped[Optional[str]] = mapped_column(String(60))
    kode_pos: Mapped[Optional[str]] = mapped_column(String(10))
    dibuat: Mapped[int] = mapped_column(BigInteger, default=now_ms)

    @property
    def adalah_admin(self): return self.peran == self.ADMIN

    def set_password(self, sandi): self.hash = Sandi.hash(sandi)
    def cek_password(self, sandi): return Sandi.cek(self.hash, sandi)

    @property
    def alamat_utama(self):
        return (self.telepon, self.alamat, self.kota, self.kode_pos)

    def simpan_alamat(self, telepon, alamat, kota, kode_pos):
        self.telepon, self.alamat, self.kota, self.kode_pos = telepon, alamat, kota, kode_pos

    def hapus_alamat(self):
        self.simpan_alamat(None, None, None, None)

    def ke_dict(self):
        return {'id': self.id, 'username': self.username, 'email': self.email, 'peran': self.peran,
                'aktif': bool(self.aktif), 'foto': UrlMedia.keluar(self.foto), 'dibuat': self.dibuat,
                'telepon': self.telepon or '', 'alamat': self.alamat or '', 'kota': self.kota or '', 'kodePos': self.kode_pos or ''}


class Sesi(ModelDasar):
    """Satu sesi login. Yang disimpan hanya hash `jti` JWT, sehingga logout/nonaktif/reset password bisa mencabut token seketika."""
    __tablename__ = 'sesi'
    __table_args__ = tabel(Index('idx_sesi_exp', 'kedaluwarsa'))

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('pengguna.id', ondelete='CASCADE'))
    kedaluwarsa: Mapped[int] = mapped_column(BigInteger)
    pengguna: Mapped[Pengguna] = relationship(lazy='joined')

    def sudah_habis(self, sekarang=None): return self.kedaluwarsa < (sekarang or now_ms())
    def perlu_diperpanjang(self, sekarang):
        return self.kedaluwarsa - sekarang < cfg['SESI_MENIT'] * 60000 // 2      # tanpa tulis DB di setiap request


class GagalLogin(ModelDasar):
    """Hitungan percobaan gagal per kunci (`u:<username>` atau `ip:<alamat>`) dan waktu blokir."""
    __tablename__ = 'gagal_login'
    __table_args__ = tabel()

    kunci: Mapped[str] = mapped_column(String(100), primary_key=True)
    n: Mapped[int] = mapped_column(Integer, default=0)
    blokir_hingga: Mapped[int] = mapped_column(BigInteger, default=0)

    def menit_blokir_tersisa(self):
        sisa = self.blokir_hingga - now_ms()
        return -(-sisa // 60000) if sisa > 0 else 0

    def tambah_gagal(self, maks):
        """Catat satu kegagalan; mencapai `maks` -> blokir selama BLOKIR_MENIT dan hitungan mulai dari nol."""
        self.n = (self.n or 0) + 1
        if self.n >= maks:
            self.blokir_hingga, self.n = now_ms() + cfg['BLOKIR_MENIT'] * 60000, 0


class KolomOtp:
    """Kolom dan perilaku bersama semua jenis kode OTP. Kode asli tidak pernah disimpan, hanya hash + garam."""
    kode_hash: Mapped[str] = mapped_column(String(64))
    garam: Mapped[str] = mapped_column(String(32))
    kedaluwarsa: Mapped[int] = mapped_column(BigInteger)
    salah: Mapped[int] = mapped_column(Integer, default=0)
    kirim_n: Mapped[int] = mapped_column(Integer, default=1)
    kirim_terakhir: Mapped[int] = mapped_column(BigInteger)

    def terbitkan(self, email, kode, kirim_n):
        """Isi dengan kode baru (kode lama tidak berlaku lagi). Mengembalikan kode asli untuk dikirim lewat email."""
        sekarang, self.garam = now_ms(), KodeOtp.garam()
        self.kode_hash = KodeOtp.hash(email, kode, self.garam)
        self.kedaluwarsa, self.salah, self.kirim_n, self.kirim_terakhir = sekarang + cfg['OTP_MENIT'] * 60000, 0, kirim_n, sekarang
        return kode

    def cocok(self, email, kode): return KodeOtp.cocok(KodeOtp.hash(email, kode, self.garam), self.kode_hash)
    def sudah_kedaluwarsa(self): return self.kedaluwarsa < now_ms()
    def terlalu_banyak_salah(self): return self.salah >= cfg['OTP_MAKS_SALAH']
    def sisa_percobaan(self): return cfg['OTP_MAKS_SALAH'] - self.salah
    def masih_dijeda(self): return now_ms() - self.kirim_terakhir < cfg['OTP_JEDA_DETIK'] * 1000

    def detik_jeda_tersisa(self):
        return max(1, -(-(self.kirim_terakhir + cfg['OTP_JEDA_DETIK'] * 1000 - now_ms()) // 1000))

    def kirim_n_jendela(self):
        """Jumlah kirim dalam jendela 1 jam terakhir (di luar jendela = 0)."""
        return self.kirim_n if now_ms() - self.kirim_terakhir < 3_600_000 else 0


class OtpDaftar(KolomOtp, ModelDasar):
    """Pendaftaran tertunda: akun baru dibuat hanya setelah kode OTP email benar."""
    __tablename__ = 'otp_daftar'
    __table_args__ = tabel()

    email: Mapped[str] = mapped_column(String(100), primary_key=True)
    username: Mapped[str] = mapped_column(String(20))
    hash: Mapped[str] = mapped_column(String(255))
    dibuat: Mapped[int] = mapped_column(BigInteger, default=now_ms)


class OtpEmail(KolomOtp, ModelDasar):
    """Permintaan ganti email: `email` adalah alamat BARU yang menunggu verifikasi."""
    __tablename__ = 'otp_email'
    __table_args__ = tabel()

    user_id: Mapped[int] = mapped_column(ForeignKey('pengguna.id', ondelete='CASCADE'), primary_key=True)
    email: Mapped[str] = mapped_column(String(100))


class OtpReset(KolomOtp, ModelDasar):
    """Permintaan reset password (lupa password), per email."""
    __tablename__ = 'otp_reset'
    __table_args__ = tabel()

    email: Mapped[str] = mapped_column(String(100), primary_key=True)
