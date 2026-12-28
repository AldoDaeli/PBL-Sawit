"""Perintah pengelolaan. Jalankan:  python manage.py --help
   init-db | migrasi | seed | buat-admin | impor-media | sapu"""
import gzip, os, shutil, subprocess, time

import click
from sqlalchemy import func, inspect, select, text
from sqlalchemy.engine import make_url

from app import create_app
from app.config import cfg
from app.kontainer import kontainer
from app.konteks import konteks
from app.models import Base, Media, Pengguna
from app.seed import Seeder
from app.util import now_ms
from app.validator import Validator


def _jalankan(fn):
    """Jalankan `fn(k)` di dalam konteks aplikasi dengan satu sesi database; sesi selalu ditutup."""
    app = create_app()
    with app.app_context():
        k = konteks()
        try: return fn(k)
        finally: k.tutup()


@click.group()
def cli(): """Pengelolaan database & akun SawitKu."""


@cli.command('init-db')
def init_db():
    """Buat semua tabel dari model ORM (aman diulang) dan lengkapi kolom baru di database lama."""
    def kerja(_k):
        basis = kontainer().basis
        basis.buat_tabel()
        for kolom in basis.lengkapi_kolom(): click.echo(f'Kolom ditambahkan: {kolom}')
        click.echo('Tabel siap.')
    _jalankan(kerja)


def _cadangkan(url, simpan=5):
    """Dump database ke cadangan/<waktu>.sql.gz; hanya `simpan` berkas terbaru yang dipertahankan."""
    u = make_url(url)
    os.makedirs('cadangan', mode=0o700, exist_ok=True)
    tujuan = time.strftime('cadangan/%Y%m%d-%H%M%S.sql.gz')
    # --skip-ssl: klien MariaDB 11 menolak server tanpa TLS (aplikasi juga terhubung tanpa TLS)
    perintah = ['mariadb-dump', '--skip-ssl', '--single-transaction', '--no-tablespaces', f'--host={u.host}', f'--port={u.port or 3306}', f'--user={u.username}', u.database]
    # nosemgrep: dangerous-subprocess-use-audit (daftar argumen tanpa shell, isinya dari .env)
    with subprocess.Popen(perintah, stdout=subprocess.PIPE, env={**os.environ, 'MYSQL_PWD': u.password or ''}) as p, gzip.open(tujuan, 'wb') as f:
        shutil.copyfileobj(p.stdout, f)
    if p.returncode:
        os.remove(tujuan)
        raise click.ClickException('Cadangan database gagal, migrasi dibatalkan.')
    for lama in sorted(n for n in os.listdir('cadangan') if n.endswith('.sql.gz'))[:-simpan]: os.remove(os.path.join('cadangan', lama))
    click.echo(f'Cadangan database: {tujuan}')


@cli.command('migrasi')
def migrasi():
    """Terapkan migrasi Alembic yang belum jalan, setelah mencadangkan database. Dipanggil otomatis tiap container webapp mulai."""
    from alembic import command
    from alembic.config import Config
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory

    def kerja(_k):
        konfigurasi, mesin = Config('alembic.ini'), kontainer().basis.engine
        skrip = ScriptDirectory.from_config(konfigurasi)
        with mesin.connect() as s:
            mariadb = mesin.dialect.name != 'sqlite'
            if mariadb: s.scalar(select(func.get_lock('sawitku_migrasi', 120)))      # dua web server yang mulai bersamaan bergantian
            versi = MigrationContext.configure(s).get_current_revision()
            ada_tabel = inspect(s).get_table_names()
            s.rollback()                                                             # lepas kunci metadata; get_lock tetap dipegang koneksi ini
            if versi == skrip.get_current_head(): return click.echo(f'Database sudah versi terbaru ({versi}).')
            if versi and versi not in {r.revision for r in skrip.walk_revisions()}:
                return click.echo(f'Database ({versi}) lebih baru dari kode ini: hasil rollback, migrasi dilewati.')
            if mariadb and ada_tabel: _cadangkan(cfg.url_database)
            jalur = f'{versi or "kosong"} -> {skrip.get_current_head()}'                 # kedua baris di bawah dibaca CD untuk alert Discord
            try: command.upgrade(konfigurasi, 'head')
            except Exception:
                click.echo(f'Migrasi GAGAL: {jalur}')
                raise
            click.echo(f'Migrasi selesai: {jalur}')
    _jalankan(kerja)


@cli.command('impor-media')
def impor_media():
    """Pindahkan gambar lama di folder uploads/ ke database (sekali saja setelah upgrade; aman diulang)."""
    def kerja(k):
        n = 0
        for folder in ('produk', 'bukti', 'foto'):
            d = os.path.join(cfg['UPLOAD_DIR'], folder)
            if not os.path.isdir(d): continue
            for nama in os.listdir(d):
                if not nama.endswith('.jpg') or k.sesi.get(Media, (folder, nama)): continue
                with open(os.path.join(d, nama), 'rb') as f: k.sesi.add(Media(folder=folder, nama=nama, data=f.read(), dibuat=int(time.time() * 1000)))
                n += 1
        k.simpan()
        click.echo(f'{n} gambar dipindahkan ke database.')
    _jalankan(kerja)


@cli.command('sapu')
@click.option('--ulang', type=int, default=0, help='Ulangi tiap N detik (untuk sidecar/cron); 0 = sekali jalan.')
def sapu(ulang):
    """Batalkan pesanan kedaluwarsa, selesaikan otomatis pesanan tiba, dan buang sesi/log lama. Menggantikan sapu di GET publik."""
    from app.services.pesanan import PesananService

    def kerja(k):
        while True:
            PesananService(k).sapu(paksa=True)
            k.tutup()                                  # koneksi kembali ke pool selama menunggu
            click.echo('Sapu selesai.')
            if ulang <= 0: break
            time.sleep(ulang)
    _jalankan(kerja)


@cli.command('seed')
@click.option('--pesanan-contoh', is_flag=True, help='Buat pesanan contoh (hanya demo lokal; tidak lunas di Midtrans sehingga tidak masuk grafik).')
@click.option('--riwayat/--tanpa-riwayat', default=True, help='Dengan --pesanan-contoh: tambahkan riwayat ±4 bulan.')
@click.option('--reset', is_flag=True, help='KOSONGKAN semua tabel lebih dulu (menghapus seluruh data!).')
def seed(pesanan_contoh, riwayat, reset):
    """Isi data awal (produk, akun demo, contoh voucher, ulasan; pesanan contoh bila diminta)."""
    def kerja(k):
        if reset:
            click.confirm('Semua data akan dihapus. Lanjutkan?', abort=True)
            k.sesi.execute(text('SET FOREIGN_KEY_CHECKS=0'))
            for tabel in reversed(Base.metadata.sorted_tables): k.sesi.execute(text(f'TRUNCATE TABLE {tabel.name}'))
            k.sesi.execute(text('SET FOREIGN_KEY_CHECKS=1'))
        pembuat = Seeder(k.sesi)
        if not pembuat.kosong():
            raise click.ClickException('Database sudah berisi data. Pakai --reset bila ingin mengulang dari nol.')
        return pembuat.jalankan(riwayat, acak=True, pesanan=pesanan_contoh, voucher=True)
    kredensial = _jalankan(kerja)
    click.echo('Seed selesai. Password akun demo diacak; catat sekarang (tidak ditampilkan lagi):')
    for u, pw in kredensial: click.echo(f'  {u} / {pw}')
    click.echo('PENTING: hapus akun demo sebelum produksi.')


@cli.command('buat-admin')
@click.argument('username')
@click.argument('email')
def buat_admin(username, email):
    """Buat akun admin baru; password ditanyakan secara interaktif."""
    if not Validator.username_ok(username): raise click.ClickException('Username 4–20 karakter (huruf, angka, garis bawah).')
    if not Validator.email_ok(email): raise click.ClickException('Format email tidak valid.')
    pw = click.prompt('Password', hide_input=True, confirmation_prompt=True)
    if not Validator.password_ok(pw): raise click.ClickException('Password 8–64 karakter, kombinasi huruf dan angka.')

    def kerja(k):
        admin = Pengguna(username=username, email=email, peran=Pengguna.ADMIN, aktif=True, dibuat=now_ms())
        admin.set_password(pw)
        k.sesi.add(admin)
        k.simpan()
    _jalankan(kerja)
    click.echo(f'Admin {username} dibuat.')


if __name__ == '__main__':
    cli()