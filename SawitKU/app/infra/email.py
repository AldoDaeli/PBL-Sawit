"""Pengiriman email (kode OTP dan pemberitahuan keamanan) lewat SMTP."""
import logging, smtplib, ssl
from email.message import EmailMessage

from ..errors import ApiError, GerbangBermasalah, LayananTakTersedia

log = logging.getLogger('sawitku')


class PengirimEmail:
    """Pengirim email SMTP. Tes cukup membuat subkelas yang menimpa `kirim_*` (atau `_kirim`) agar tidak ada email sungguhan terkirim."""

    def __init__(self, cfg): self.cfg = cfg

    def _kirim(self, pesan, catatan_dev):
        """Kirim lewat SMTP. Tanpa SMTP_HOST: hanya boleh di mode pengembangan (OTP_CETAK_KODE=1 atau --debug), selain itu
        DITOLAK agar produksi tidak diam-diam gagal dan kode tidak bocor ke log."""
        c = self.cfg
        if not c['SMTP_HOST']:
            if c['OTP_CETAK_KODE'] or c['DEBUG']:
                log.warning('[MODE PENGEMBANGAN: email TIDAK dikirim] %s', catatan_dev)
                return
            log.error('SMTP_HOST belum diisi: email tidak dapat dikirim.')
            raise LayananTakTersedia('Layanan email belum dikonfigurasi. Hubungi admin.')
        pesan['From'] = c['SMTP_FROM'] or c['SMTP_USER']
        try:
            if c['SMTP_MODE'] == 'ssl': s = smtplib.SMTP_SSL(c['SMTP_HOST'], c['SMTP_PORT'], timeout=10, context=ssl.create_default_context())
            else: s = smtplib.SMTP(c['SMTP_HOST'], c['SMTP_PORT'], timeout=10)
            with s:
                if c['SMTP_MODE'] == 'starttls': s.starttls(context=ssl.create_default_context())
                if c['SMTP_USER']: s.login(c['SMTP_USER'], c['SMTP_PASSWORD'])
                s.send_message(pesan)
        except (smtplib.SMTPException, OSError):
            log.exception('Gagal mengirim email ke %s', pesan['To'])
            raise GerbangBermasalah('Gagal mengirim email kode OTP. Periksa alamat email atau coba lagi nanti.') from None

    def _pesan(self, tujuan, subjek, isi):
        m = EmailMessage()
        m['Subject'], m['To'] = subjek, tujuan
        m.set_content(isi)
        return m

    def kirim_kode(self, email, username, kode, perihal='pendaftaran'):
        """Kode OTP ke `email`. perihal: 'pendaftaran' atau 'penggantian email'."""
        m = self._pesan(email, f'Kode verifikasi SawitKu: {kode}',
                        f"Halo {username},\n\nKode verifikasi {perihal} SawitKu kamu:\n\n    {kode}\n\n"
                        f"Kode berlaku {self.cfg['OTP_MENIT']} menit. Jangan bagikan kode ini kepada siapa pun, termasuk pihak yang mengaku dari SawitKu.\n\n"
                        f"Jika kamu tidak merasa memintanya, abaikan email ini.\n\nSawitKu")
        self._kirim(m, f'{email} -> kode {kode} ({perihal})')

    def kirim_info_sudah_terdaftar(self, email, username):
        """Ada yang mencoba mendaftar dengan email yang sudah punya akun. Pemberitahuan ke pemilik (upaya terbaik; tanpa kode)."""
        m = self._pesan(email, 'Ada percobaan mendaftar dengan email kamu di SawitKu',
                        f"Halo {username},\n\nSeseorang baru saja mencoba mendaftar di SawitKu memakai email ini, padahal email ini sudah terhubung ke akun kamu "
                        f"({username}).\n\nJika itu kamu, cukup masuk memakai akun yang ada atau pakai fitur lupa password. Jika bukan kamu, abaikan email ini; "
                        f"tidak ada yang berubah pada akun kamu.\n\nSawitKu")
        try: self._kirim(m, f'{email}: percobaan mendaftar dengan email yang sudah terdaftar')
        except ApiError: pass

    def kirim_reset(self, email, username, kode):
        """Kode OTP untuk mengatur ulang password."""
        m = self._pesan(email, f'Kode reset password SawitKu: {kode}',
                        f"Halo {username},\n\nKami menerima permintaan mengatur ulang password akun SawitKu kamu. Kode verifikasinya:\n\n    {kode}\n\n"
                        f"Kode berlaku {self.cfg['OTP_MENIT']} menit. Jangan bagikan kode ini kepada siapa pun.\n\n"
                        f"Jika bukan kamu yang memintanya, abaikan email ini; password kamu tidak berubah.\n\nSawitKu")
        self._kirim(m, f'{email} -> kode {kode} (reset password)')

    def kirim_info_password_diubah(self, email, username):
        """Pemberitahuan password berhasil diubah (upaya terbaik)."""
        m = self._pesan(email, 'Password akun SawitKu kamu diubah',
                        f"Halo {username},\n\nPassword akun SawitKu kamu baru saja diubah lewat fitur lupa password. Semua sesi login lama sudah dikeluarkan.\n\n"
                        f"Jika ini bukan kamu, segera hubungi admin SawitKu.\n\nSawitKu")
        try: self._kirim(m, f'{email}: password diubah')
        except ApiError: pass

    def kirim_info_email_diganti(self, email_lama, username, email_baru):
        """Pemberitahuan ke email LAMA bahwa email akun diganti (upaya terbaik: gagal kirim tidak membatalkan penggantian)."""
        m = self._pesan(email_lama, 'Email akun SawitKu kamu diganti',
                        f"Halo {username},\n\nEmail akun SawitKu kamu baru saja diganti menjadi {email_baru}.\n\n"
                        f"Jika ini bukan kamu, segera hubungi admin SawitKu.\n\nSawitKu")
        try: self._kirim(m, f'{email_lama}: email akun diganti menjadi {email_baru}')
        except ApiError: pass
