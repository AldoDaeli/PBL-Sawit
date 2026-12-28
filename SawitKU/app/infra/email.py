"""Pengiriman email (kode OTP dan pemberitahuan keamanan) lewat SMTP."""
import logging, smtplib, ssl, threading
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr

from flask import render_template

from ..errors import GerbangBermasalah, LayananTakTersedia

log = logging.getLogger('sawitku')


class PengirimEmail:
    """Pengirim email SMTP. Tes cukup membuat subkelas yang menimpa `kirim_*` (atau `_kirim`) agar tidak ada email sungguhan terkirim."""

    def __init__(self, cfg): self.cfg = cfg

    def _kirim(self, pesan, catatan_dev, latar=False):
        """Kirim lewat SMTP. latar=True: di thread lain, kegagalan hanya dicatat di log. Tanpa SMTP_HOST: hanya boleh di mode pengembangan (OTP_CETAK_KODE=1 atau --debug), selain itu
        DITOLAK agar produksi tidak diam-diam gagal dan kode tidak bocor ke log."""
        c = self.cfg
        if not c['SMTP_HOST']:
            if c['OTP_CETAK_KODE'] or c['DEBUG']:
                log.warning('[MODE PENGEMBANGAN: email TIDAK dikirim] %s', catatan_dev)
                return
            log.error('SMTP_HOST belum diisi: email tidak dapat dikirim.')
            raise LayananTakTersedia('Layanan email belum dikonfigurasi. Hubungi admin.')
        nama, alamat = parseaddr(c['SMTP_FROM'] or c['SMTP_USER'])
        pesan['From'] = formataddr((nama or 'SawitKu', alamat))
        # Tanpa Date dan Message-ID yang wajar, email lebih mudah dianggap spam
        pesan['Date'], pesan['Message-ID'] = formatdate(localtime=True), make_msgid(domain=alamat.rpartition('@')[2] or None)
        if latar: threading.Thread(target=self._smtp, args=(pesan,)).start()
        elif not self._smtp(pesan): raise GerbangBermasalah('Gagal mengirim email kode OTP. Periksa alamat email atau coba lagi nanti.')

    def _smtp(self, pesan):
        """True bila terkirim."""
        c = self.cfg
        try:
            if c['SMTP_MODE'] == 'ssl': s = smtplib.SMTP_SSL(c['SMTP_HOST'], c['SMTP_PORT'], timeout=10, context=ssl.create_default_context())
            else: s = smtplib.SMTP(c['SMTP_HOST'], c['SMTP_PORT'], timeout=10)
            with s:
                if c['SMTP_MODE'] == 'starttls': s.starttls(context=ssl.create_default_context())
                if c['SMTP_USER']: s.login(c['SMTP_USER'], c['SMTP_PASSWORD'])
                s.send_message(pesan)
            return True
        except (smtplib.SMTPException, OSError):
            log.exception('Gagal mengirim email ke %s', pesan['To'])
            return False

    def _pesan(self, tujuan, subjek, judul, *paragraf, username=None, kode=None):
        """Email dengan dua versi berisi teks yang sama: polos dan HTML (templates/email.html). `kode` tampil setelah paragraf pertama.
        Sengaja tanpa gambar dan tautan: keduanya membuat email OTP lebih mudah dianggap spam atau phishing."""
        salam = f'Halo {username},' if username else 'Halo,'
        m = EmailMessage()
        m['Subject'], m['To'] = subjek, tujuan
        m.set_content('\n\n'.join([salam, paragraf[0], *([f'    {kode}'] if kode else []), *paragraf[1:], 'SawitKu']) + '\n')
        m.add_alternative(render_template('email.html', judul=judul, salam=salam, paragraf=paragraf, kode=kode), subtype='html')
        return m

    def kirim_kode(self, email, username, kode, perihal='pendaftaran'):
        """Kode OTP ke `email`. perihal: 'pendaftaran' atau 'penggantian email'."""
        m = self._pesan(email, f'Kode verifikasi SawitKu: {kode}', 'Verifikasi email kamu', f'Ini kode verifikasi {perihal} SawitKu kamu:',
                        f"Kode berlaku {self.cfg['OTP_MENIT']} menit. Jangan bagikan kode ini kepada siapa pun, termasuk pihak yang mengaku dari SawitKu.",
                        'Jika kamu tidak merasa memintanya, abaikan email ini.', username=username, kode=kode)
        self._kirim(m, f'{email} -> kode {kode} ({perihal})')

    def kirim_info_sudah_terdaftar(self, email):
        """Pengganti kode OTP bila email sudah punya akun. Galat kirim diteruskan seperti kirim_kode agar responsnya tidak bisa dibedakan."""
        m = self._pesan(email, 'Email ini sudah terdaftar di SawitKu', 'Email ini sudah punya akun',
                        'Ada permintaan memakai alamat email ini untuk akun SawitKu, tetapi email ini sudah punya akun.',
                        'Jika itu kamu, masuk seperti biasa atau pakai fitur Lupa password.',
                        'Jika bukan kamu, abaikan email ini; akunmu tidak berubah.')
        self._kirim(m, f'{email}: sudah terdaftar, kode tidak dikirim')

    def kirim_reset(self, email, username, kode):
        """Kode OTP untuk mengatur ulang password. Di latar belakang: lama respons tidak boleh membocorkan bahwa email ini punya akun."""
        m = self._pesan(email, f'Kode reset password SawitKu: {kode}', 'Atur ulang password',
                        'Kami menerima permintaan mengatur ulang password akun SawitKu kamu. Kode verifikasinya:',
                        f"Kode berlaku {self.cfg['OTP_MENIT']} menit. Jangan bagikan kode ini kepada siapa pun.",
                        'Jika bukan kamu yang memintanya, abaikan email ini; password kamu tidak berubah.', username=username, kode=kode)
        self._kirim(m, f'{email} -> kode {kode} (reset password)', latar=True)

    def kirim_info_password_diubah(self, email, username):
        """Pemberitahuan password berhasil diubah (upaya terbaik)."""
        m = self._pesan(email, 'Password akun SawitKu kamu diubah', 'Password kamu sudah diubah',
                        'Password akun SawitKu kamu baru saja diubah lewat fitur lupa password. Semua sesi login lama sudah dikeluarkan.',
                        'Jika ini bukan kamu, segera hubungi admin SawitKu.', username=username)
        self._kirim(m, f'{email}: password diubah', latar=True)

    def kirim_info_email_diganti(self, email_lama, username, email_baru):
        """Pemberitahuan ke email LAMA bahwa email akun diganti (upaya terbaik: gagal kirim tidak membatalkan penggantian)."""
        m = self._pesan(email_lama, 'Email akun SawitKu kamu diganti', 'Email akun kamu diganti',
                        f'Email akun SawitKu kamu baru saja diganti menjadi {email_baru}.',
                        'Jika ini bukan kamu, segera hubungi admin SawitKu.', username=username)
        self._kirim(m, f'{email_lama}: email akun diganti menjadi {email_baru}', latar=True)
