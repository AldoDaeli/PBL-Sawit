"""Akun: masuk/keluar, pendaftaran dengan OTP email, lupa password, dan profil (termasuk ganti email)."""
import logging

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from ..errors import ApiError, Konflik, TerlaluBanyak, Terlarang, TidakDitemukan, TidakTerautentikasi
from ..models import OtpDaftar, OtpEmail, OtpReset, Pengguna
from ..util import KodeOtp, Sandi, now_ms
from ..validator import Alamat, Validator
from .audit import Pelaku
from .dasar import Layanan
from .gambar import PenyimpanGambar
from .keamanan import ManajerSesi, PembatasLogin

log = logging.getLogger('sawitku')
PESAN_USERNAME = 'Username 4–20 karakter (huruf, angka, garis bawah).'
PESAN_PASSWORD = 'Password 8–64 karakter, kombinasi huruf dan angka.'


def _email(v): return str(v or '').strip().lower()[:100]


class AkunDasar(Layanan):
    """Pencarian akun yang dipakai bersama layanan akun."""

    def cari_username(self, username, kecuali_id=None):
        q = select(Pengguna.id).where(func.lower(Pengguna.username) == str(username).lower())
        return self.sesi.scalar(q.where(Pengguna.id != kecuali_id) if kecuali_id else q) is not None

    def cari_email(self, email, kecuali_id=None):
        q = select(Pengguna.id).where(func.lower(Pengguna.email) == str(email).lower())
        return self.sesi.scalar(q.where(Pengguna.id != kecuali_id) if kecuali_id else q) is not None

    def pengguna_dari_email(self, email):
        return self.sesi.scalar(select(Pengguna).where(func.lower(Pengguna.email) == email))

    def info_otp(self, email):
        return {'berlaku': self.cfg['OTP_MENIT'], 'jeda': self.cfg['OTP_JEDA_DETIK'], **({'email': email} if email else {})}


class AuthService(AkunDasar):
    # ---------------- Masuk / keluar ----------------
    def masuk(self, b):
        k, pw = str(b.username or '').strip().lower()[:90], str(b.password or '')[:200]
        if not k or not pw: raise ApiError('Username dan password wajib diisi.')
        # Dua pembatas: per username ('u:' + nama) dan per IP ('ip:' + alamat). Awalan memisahkan ruang kunci sehingga
        # input pengguna tidak bisa menabrak kunci IP. Batas IP lebih longgar karena satu IP bisa dipakai banyak orang (NAT).
        ku, ki, batas = 'u:' + k, 'ip:' + self.ip, self.lain(PembatasLogin)
        sisa = max(batas.sisa_blokir(ku), batas.sisa_blokir(ki))
        if sisa: raise TerlaluBanyak(f'Terlalu banyak percobaan. Coba lagi {sisa} menit lagi.')
        u = self.sesi.scalar(select(Pengguna).where(func.lower(Pengguna.username) == k))
        benar = Sandi.cek(u.hash if u else Sandi.dummy(), pw) and u is not None      # selalu verifikasi hash: waktu respons seragam
        if not benar:
            log.warning('LOGIN GAGAL akun_ada=%s ip=%s', bool(u), self.ip)      # nama pengguna tidak dicatat (bisa berisi password salah ketik)
            batas.catat_gagal(ku)
            batas.catat_gagal(ki, self.cfg['MAKS_GAGAL'] * 4)
            self.audit.catat('auth.gagal', u)         # u = None bila username tidak ada (nama yang diketik tidak disimpan)
            self.k.simpan()                            # commit agar hitungan gagal tetap tersimpan
            raise TidakTerautentikasi('Username atau password salah.')
        if not u.aktif: raise Terlarang('Akun dinonaktifkan. Hubungi admin.')
        batas.reset(ku)
        log.info('LOGIN OK user_id=%s ip=%s', u.id, self.ip)
        self.audit.catat('auth.masuk', u)
        return {'token': self.lain(ManajerSesi).buat(u), 'user': u.ke_dict()}

    def keluar(self, u, req):
        self.lain(ManajerSesi).keluar(req)
        self.audit.catat('auth.keluar', u)

    # ---------------- Daftar (OTP) ----------------
    def _terbitkan(self, p, email, username, hash_sandi, kirim_n):
        """Buat/perbarui pendaftaran tertunda dengan kode baru. Mengembalikan kode asli untuk dikirim."""
        if p is None:
            p = OtpDaftar(email=email)
            self.sesi.add(p)
        p.username, p.hash = username, hash_sandi
        return p.terbitkan(email, KodeOtp.buat(), kirim_n)

    def _daftar_email_ada(self, email):
        """Email sudah terdaftar: balasan ke peminta SAMA dengan pendaftaran baru ("kode dikirim"); pemilik akun diberi tahu lewat email.
        Dibatasi satu email per OTP_JEDA_DETIK per alamat agar tidak bisa dipakai membanjiri kotak masuk korban."""
        jeda, laju = self.cfg['OTP_JEDA_DETIK'], self.kontainer.laju
        if laju.penuh('daftar_ada', 1, jeda, email): raise TerlaluBanyak(f'Kode sudah dikirim. Tunggu {jeda} detik sebelum mencoba lagi.')
        laju.catat('daftar_ada', jeda, email)
        pemilik = self.pengguna_dari_email(email)
        if pemilik: self.kontainer.email.kirim_info_sudah_terdaftar(email, pemilik.username)
        self.audit.catat('auth.daftar_email_ada', None, 'email:' + email, {'email': email})
        return self.info_otp(email)

    def daftar(self, b):
        """Validasi data, simpan sebagai pendaftaran tertunda, kirim kode OTP ke email. Akun BELUM dibuat."""
        self.batasi_laju('daftar', self.cfg['LAJU_DAFTAR'], 600)
        username, pw, email = b.username, b.password, _email(b.email)
        if not Validator.username_ok(username): raise ApiError(PESAN_USERNAME)
        if not Validator.email_ok(email): raise ApiError('Format email tidak valid.')
        if not Validator.password_ok(pw): raise ApiError(PESAN_PASSWORD)
        if self.cari_username(username): raise Konflik('Username sudah dipakai.')
        if self.cari_email(email): return self._daftar_email_ada(email)       # balasan sama persis dengan email baru: tidak membocorkan akun
        self.sesi.execute(delete(OtpDaftar).where(OtpDaftar.dibuat < now_ms() - 86_400_000))      # buang pendaftaran tertunda yang basi (>1 hari)
        p = self.sesi.get(OtpDaftar, email)
        if p and p.masih_dijeda():
            raise TerlaluBanyak(f'Kode sudah dikirim. Tunggu {p.detik_jeda_tersisa()} detik sebelum mencoba lagi.')
        kode = self._terbitkan(p, email, username, Sandi.hash(pw), 1)         # pendaftaran ulang dari awal: hitungan kirim dimulai lagi
        self.audit.catat('auth.daftar_minta', None, 'email:' + email, {'username': username, 'email': email})    # tamu mendaftar (akun belum dibuat)
        self.kontainer.email.kirim_kode(email, username, kode)       # gagal kirim -> ApiError -> transaksi di-rollback
        return self.info_otp(email)

    def verifikasi_daftar(self, b):
        self.batasi_laju('otp', self.cfg['LAJU_OTP'], 600)
        email, kode = _email(b.email), Validator.kode_otp(b.kode)
        p = self.sesi.get(OtpDaftar, email)
        if not p: raise TidakDitemukan('Pendaftaran tidak ditemukan. Silakan daftar ulang.')
        if p.sudah_kedaluwarsa(): raise ApiError('Kode OTP sudah kedaluwarsa. Kirim ulang kode baru.')
        if p.terlalu_banyak_salah(): raise TerlaluBanyak('Terlalu banyak kode salah. Kirim ulang kode baru.')
        if not p.cocok(email, kode):
            log.warning('OTP DAFTAR SALAH ip=%s', self.ip)
            self.audit.catat('auth.otp_salah', None, 'email:' + email, {'tujuan': 'daftar', 'email': email})
            p.salah += 1
            self.k.simpan()                              # commit agar hitungan salah tetap tersimpan
            sisa = p.sisa_percobaan()
            raise ApiError(f'Kode OTP salah. Sisa percobaan: {sisa}.' if sisa > 0 else 'Kode OTP salah. Kirim ulang kode baru.')
        if self.cari_username(p.username): raise Konflik('Username sudah dipakai. Silakan daftar ulang.')
        if self.cari_email(email): raise Konflik('Email sudah terdaftar.')
        baru = Pengguna(username=p.username, email=email, hash=p.hash, peran=Pengguna.CUSTOMER, aktif=True)
        self.sesi.add(baru)
        try: self.sesi.flush()
        except IntegrityError: raise Konflik('Username atau email sudah terdaftar.') from None
        self.sesi.delete(p)
        self.audit.catat('auth.daftar_selesai', baru, f'pengguna#{baru.id}', {'email': email})

    def kirim_ulang(self, b):
        """Kode lama tidak berlaku lagi. Dibatasi jeda antar kirim dan jumlah kirim per pendaftaran."""
        self.batasi_laju('otp', self.cfg['LAJU_OTP'], 600)
        email = _email(b.email)
        p = self.sesi.get(OtpDaftar, email)
        if not p: raise TidakDitemukan('Pendaftaran tidak ditemukan. Silakan daftar ulang.')
        if p.masih_dijeda(): raise TerlaluBanyak(f'Tunggu {p.detik_jeda_tersisa()} detik sebelum meminta kode lagi.')
        if p.kirim_n >= self.cfg['OTP_MAKS_KIRIM']: raise TerlaluBanyak('Batas pengiriman kode tercapai. Silakan daftar ulang beberapa saat lagi.')
        kode = self._terbitkan(p, email, p.username, p.hash, p.kirim_n + 1)
        self.audit.catat('auth.daftar_kirim_ulang', None, 'email:' + email, {'username': p.username, 'email': email})
        self.kontainer.email.kirim_kode(email, p.username, kode)
        return self.info_otp(email)

    # ---------------- Lupa password ----------------
    def lupa(self, b):
        """Langkah 1 reset password. Respons SELALU sama (email terdaftar atau tidak) agar penyerang tidak bisa memeriksa email mana yang punya akun."""
        self.batasi_laju('lupa', self.cfg['LAJU_OTP'], 600)
        email = _email(b.email)
        if not Validator.email_ok(email): raise ApiError('Format email tidak valid.')
        umum = self.info_otp(None)
        u = self.pengguna_dari_email(email)
        self.audit.catat('auth.lupa_minta', None, 'email:' + email, {'email': email, 'akun_terdaftar': bool(u and u.aktif)})   # tamu minta reset password
        if not u or not u.aktif: return umum
        p = self.sesi.get(OtpReset, email)
        if p and p.masih_dijeda(): return umum                                  # jeda kirim ulang
        n = p.kirim_n_jendela() if p else 0                                     # jendela 1 jam
        if n >= self.cfg['OTP_MAKS_KIRIM']: return umum
        if p is None:
            p = OtpReset(email=email)
            self.sesi.add(p)
        kode = p.terbitkan(email, KodeOtp.buat(), n + 1)
        self.k.simpan()
        try: self.kontainer.email.kirim_reset(email, u.username, kode)
        except ApiError as e:
            if e.status == 503: raise                    # SMTP belum dikonfigurasi: pesan jelas untuk admin (tidak membocorkan keberadaan akun)
            log.warning('Reset password: email gagal terkirim')
        return umum

    def reset_password(self, b):
        """Langkah 2: berhasil -> password diganti, semua sesi lama dikeluarkan, blokir login dibuka."""
        self.batasi_laju('otp', self.cfg['LAJU_OTP'], 600)
        email, kode, pw = _email(b.email), Validator.kode_otp(b.kode), str(b.password or '')
        if not Validator.password_ok(pw): raise ApiError(PESAN_PASSWORD)
        gagal = 'Kode salah atau sudah kedaluwarsa. Minta kode baru.'
        p = self.sesi.get(OtpReset, email)
        if not p or p.sudah_kedaluwarsa() or p.terlalu_banyak_salah(): raise ApiError(gagal)
        if not p.cocok(email, kode):
            log.warning('OTP RESET SALAH ip=%s', self.ip)
            self.audit.catat('auth.otp_salah', None, 'email:' + email, {'tujuan': 'lupa_password', 'email': email})
            p.salah += 1
            self.k.simpan()
            raise ApiError(gagal)
        u = self.pengguna_dari_email(email)
        if not u or not u.aktif: raise ApiError(gagal)
        u.set_password(pw)
        self.sesi.delete(p)
        self.lain(ManajerSesi).cabut_semua(u.id)
        self.lain(PembatasLogin).reset('u:' + u.username.lower())
        self.audit.catat('auth.password_reset', u, f'pengguna#{u.id}', {'email': email, 'sesi_lain_dikeluarkan': True})
        self.k.simpan()
        log.info('PASSWORD RESET user_id=%s ip=%s', u.id, self.ip)
        self.kontainer.email.kirim_info_password_diubah(email, u.username)


class ProfilService(AkunDasar):
    def ubah(self, u, b):
        pelaku = Pelaku.dari(u)                         # identitas SEBELUM diubah, untuk log
        username, email, foto = b.username, b.email, b.foto
        if not Validator.username_ok(username): raise ApiError(PESAN_USERNAME)
        if not Validator.email_ok(email): raise ApiError('Format email tidak valid.')
        if email.strip().lower() != u.email.lower():     # ganti email wajib lewat verifikasi OTP ke email baru
            raise ApiError('Email hanya bisa diganti lewat verifikasi kode OTP (tombol Ganti di samping email).')
        if self.cari_username(username, u.id): raise Konflik('Username sudah dipakai.')
        foto_lama, alamat_lama, jejak = u.foto, u.alamat_utama, {}       # ringkasan perubahan untuk log (nilai pribadi tidak disalin utuh)
        if username != u.username: jejak['username'] = [u.username, username]
        path_foto = foto_lama
        if foto:   # hanya unggahan baru (atau foto sendiri yang tak berubah); URL eksternal ditolak: pelacakan IP admin & kolom DB 255
            path_foto = self.lain(PenyimpanGambar).selesaikan(foto, 'foto', saat_ini=foto_lama, boleh_url=False)
        u.username, u.foto = username, path_foto
        if b.ada('alamat'):       # kunci ada: semua kosong = hapus alamat; selain itu divalidasi utuh
            isi = [str(getattr(b, k) or '').strip() for k in ('telepon', 'alamat', 'kota', 'kodePos')]
            if any(isi):
                a = Alamat.dari_body(b.data(), perlu_penerima=False)
                u.simpan_alamat(*a.kolom)
                if a.kolom != alamat_lama: jejak['alamat'], jejak['kota'] = 'diubah', a.kota
            else:
                u.hapus_alamat()
                if alamat_lama[1]: jejak['alamat'] = 'dihapus'
        if path_foto != foto_lama: jejak['foto'] = 'diganti'
        self.audit.catat('profil.ubah', pelaku, f'pengguna#{u.id}', jejak or {'perubahan': 'tidak ada'})
        if path_foto != foto_lama:
            self.k.simpan()
            self.lain(PenyimpanGambar).hapus(foto_lama, aman=True)     # hapus berkas lama hanya setelah basis data tersimpan
        return u.ke_dict()

    def email_minta(self, u, b):
        """Ganti email langkah 1. Email lama tetap berlaku sampai kode benar."""
        self.batasi_laju('otp', self.cfg['LAJU_OTP'], 600)
        kunci, batas = 'pw:' + str(u.id), self.lain(PembatasLogin)
        sisa = batas.sisa_blokir(kunci)
        if sisa: raise TerlaluBanyak(f'Terlalu banyak percobaan. Coba lagi {sisa} menit lagi.')
        if not u.cek_password(str(b.password or '')[:200]):
            batas.catat_gagal(kunci)
            self.audit.catat('profil.password_salah', u, f'pengguna#{u.id}', {'untuk': 'ganti_email'})
            self.k.simpan()
            raise Terlarang('Password saat ini salah.')          # 403 (bukan 401) agar frontend tidak mengira sesi berakhir
        batas.reset(kunci)
        email = _email(b.email)
        if not Validator.email_ok(email): raise ApiError('Format email tidak valid.')
        if email == u.email.lower(): raise ApiError('Itu sudah email akunmu saat ini.')
        if self.cari_email(email, u.id): raise Konflik('Email sudah terdaftar.')
        p = self.sesi.get(OtpEmail, u.id)
        if p and p.masih_dijeda(): raise TerlaluBanyak(f'Tunggu {p.detik_jeda_tersisa()} detik sebelum meminta kode lagi.')
        n = p.kirim_n_jendela() if p else 0                      # jendela 1 jam
        if n >= self.cfg['OTP_MAKS_KIRIM']: raise TerlaluBanyak('Batas pengiriman kode tercapai. Coba lagi dalam 1 jam.')
        if p is None:
            p = OtpEmail(user_id=u.id)
            self.sesi.add(p)
        p.email = email
        kode = p.terbitkan(email, KodeOtp.buat(), n + 1)
        self.audit.catat('profil.email_minta', u, f'pengguna#{u.id}', {'email_lama': u.email, 'email_baru': email})
        self.kontainer.email.kirim_kode(email, u.username, kode, perihal='penggantian email')
        return self.info_otp(email)

    def email_verifikasi(self, u, b):
        """Ganti email langkah 2: kode benar -> email akun diganti, email lama diberi pemberitahuan."""
        self.batasi_laju('otp', self.cfg['LAJU_OTP'], 600)
        kode = Validator.kode_otp(b.kode)
        p = self.sesi.get(OtpEmail, u.id)
        if not p: raise TidakDitemukan('Tidak ada permintaan ganti email. Mulai lagi dari awal.')
        if p.sudah_kedaluwarsa(): raise ApiError('Kode OTP sudah kedaluwarsa. Minta kode baru.')
        if p.terlalu_banyak_salah(): raise TerlaluBanyak('Terlalu banyak kode salah. Minta kode baru.')
        if not p.cocok(p.email, kode):
            log.warning('OTP EMAIL SALAH user_id=%s ip=%s', u.id, self.ip)
            self.audit.catat('auth.otp_salah', u, f'pengguna#{u.id}', {'tujuan': 'ganti_email', 'email_baru': p.email})
            p.salah += 1
            self.k.simpan()
            sisa = p.sisa_percobaan()
            raise ApiError(f'Kode OTP salah. Sisa percobaan: {sisa}.' if sisa > 0 else 'Kode OTP salah. Minta kode baru.')
        if self.cari_email(p.email, u.id): raise Konflik('Email sudah terdaftar.')
        email_lama, email_baru = u.email, p.email
        u.email = email_baru
        self.sesi.delete(p)
        self.audit.catat('profil.email_ganti', u, f'pengguna#{u.id}', {'email_lama': email_lama, 'email_baru': email_baru})
        self.k.simpan()
        self.kontainer.email.kirim_info_email_diganti(email_lama, u.username, email_baru)
        return u.ke_dict()
