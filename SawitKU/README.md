# SawitKu — Toko Online (Flask + MariaDB)

Frontend (HTML + JS + Tailwind) dan backend **Flask** berjalan dalam satu aplikasi, satu origin (tanpa CORS).
Database MariaDB lewat PyMySQL. Autentikasi **JWT**. Pembayaran **Midtrans** (QRIS dan Virtual Account) dengan **bukti bayar yang wajib diperiksa admin**.

## Daftar isi
1. [Yang berubah di revisi ini](#yang-berubah-di-revisi-ini)
2. [Voucher & diskon](#voucher--diskon)
3. [Struktur kode](#struktur-kode)
4. [Font](#font)
5. [Template engine (Jinja2)](#template-engine-jinja2)
6. [Migrasi database (Alembic)](#migrasi-database-alembic)
7. [Tes](#tes)
8. [Upgrade dari versi lama](#upgrade-dari-versi-lama)
9. [Produksi](#produksi)

## Yang berubah di revisi ini
Revisi ini memperbaiki empat hal. Semua endpoint, format respons (`{"data": ...}` / `{"error": "..."}`), frontend, JWT, OTP, Midtrans, dan tabel database
**tetap sama**, jadi database lama dan frontend lama langsung cocok.

1. **SQLAlchemy ORM (bukan SQL mentah).** Tabel kini didefinisikan sebagai kelas model di `app/models/` (`Pengguna`, `Produk`, `Pesanan`, ...). Semua query ditulis
   dengan `select()/update()/delete()` dan relasi ORM; tidak ada lagi string SQL di kode aplikasi. `schema.sql` dihapus: tabel dibuat dari model
   (`python manage.py init-db`). Database yang dipakai ditentukan `DB_URL` (opsional) atau `DB_HOST/PORT/USER/PASSWORD/NAME` (MariaDB lewat PyMySQL); tes memakai SQLite.
   Set `DB_ECHO=1` untuk melihat SQL yang dibuat ORM.
2. **Blueprint per modul.** Satu blueprint besar dipecah menjadi 14 blueprint (termasuk `voucher`), masing-masing di `app/<modul>/routes.py` dengan `url_prefix` saat didaftarkan
   di `create_app()` (seperti di materi Blueprint). Halaman web punya folder `templates/` sendiri di blueprint `web`.
3. **OOP penuh.** Tidak ada lagi fungsi lepas yang memakai `dict` baris. Model adalah entitas berperilaku (`pesanan.batalkan()`, `pesanan.tandai_lunas()`,
   `Produk.ambil_stok()`, `pengguna.cek_password()`), logika bisnis ada di kelas layanan (`AuthService`, `PesananService`, `PembayaranService`, ...) yang mewarisi `Layanan`,
   komponen infrastruktur berupa kelas (`BasisData`, `PengirimEmail`, `KlienMidtrans`, `PembatasLaju`) yang dikumpulkan di `Kontainer` per aplikasi.
4. **Font baru.** Decemberain (judul besar), Haleeza (teks keterangan tulisan tangan), dan Archiero (semua teks lainnya); lihat [Font](#font).

| Bagian | Sebelumnya | Sekarang |
|---|---|---|
| Akses data | PyMySQL + SQL mentah, baris berupa `dict` | SQLAlchemy 2.0 ORM, baris berupa objek model |
| Route | satu `Blueprint` `api` berisi semua route di `app/routes/` | 14 blueprint `app/<modul>/routes.py` + `url_prefix` |
| Logika bisnis | fungsi di `services.py`, `security.py`, `otp.py`, ... | kelas layanan di `app/services/` |
| Konfigurasi | `dict` `cfg` | kelas `Konfigurasi` (atribut `cfg.OTP_MENIT` dan kamus `cfg['OTP_MENIT']`) |
| Galat | `ApiError(pesan, status)` | hierarki `ApiError` → `TidakDitemukan`, `Konflik`, `Terlarang`, ... |
| Metode bayar | kamus `METODE` | kelas polimorfik `Qris`, `VirtualAccount`, `MandiriBill` (turunan `MetodeBayar`) |
| Tes | adapter SQLite buatan sendiri | SQLite lewat `DB_URL`; email & Midtrans diganti lewat `Kontainer` |

Rating produk dihitung dari rata-rata ulasan (1–5, satu desimal). Produk tanpa ulasan bernilai `0` dan tampil "Belum ada ulasan" (admin tidak lagi mengisi rating manual). Filter katalog: 1, 2, 3, 4, atau 5 ke atas.

## Voucher & diskon
Admin membuat voucher di dashboard (**Voucher & Diskon**); pembeli memasukkan kodenya di keranjang.

| Pengaturan | Pilihan |
|---|---|
| Jenis | `persen` (1–90%, opsional maks. potongan) atau `nominal` (Rp1.000–Rp10.000.000) |
| Cakupan | `semua` barang, atau `produk` tertentu (hanya baris produk itu yang dipotong) |
| Syarat | minimal belanja (dihitung dari barang yang dipotong), kuota total, batas pakai per pembeli, periode mulai/berakhir |
| Tampil di katalog | `publik=true`: harga produk tampil dicoret + lencana "−15%" + kodenya; `publik=false`: kode rahasia |

Aturan penting (semua dihitung **server**, nilai dari klien diabaikan):
- Logika hitung ada di `app/diskon.py` (tanpa database) dan dipakai bersama oleh pratinjau keranjang, checkout, dan label harga di katalog, jadi angkanya selalu sama.
- Total setelah potongan minimal Rp1.000 (Midtrans menolak tagihan nol). Ke Midtrans potongan dikirim sebagai baris `VOUCHER` berharga negatif, dan server menolak membuat tagihan bila jumlah rincian ≠ total.
- Kuota dipakai lewat `UPDATE ... WHERE kuota = 0 OR terpakai < kuota` (aman dari balapan) dan **dikembalikan** bila pesanan dibatalkan/kedaluwarsa. Checkout yang gagal di tengah jalan ikut me-rollback kuota.
- Tebakan kode yang salah dibatasi 20 per akun dan 60 per IP tiap 10 menit. Setelah batas tercapai semua pengecekan ditolak, termasuk kode yang benar.
- Pesanan menyimpan `subtotal`, `diskon`, dan salinan `voucher_kode`, jadi riwayat tetap utuh walau voucher dihapus. Voucher khusus produk ikut terhapus bila produknya dihapus.

Endpoint: `GET /api/voucher` (publik), `POST /api/voucher/cek` (pratinjau, customer), `GET|POST /api/admin/voucher`, `PUT|DELETE /api/admin/voucher/<id>`,
`POST /api/admin/voucher/<id>/toggle`; checkout menerima kolom opsional `voucher`. `python manage.py seed` menambahkan contoh `HEMAT10` dan `MONSTERA15`.

## Struktur kode
```
main.py                  titik masuk WSGI: app = create_app()  →  flask --app main run / gunicorn main:app
manage.py                perintah: init-db, seed, buat-admin, impor-media
app/__init__.py          create_app: Kontainer, register_blueprint(..., url_prefix=...), hook request
app/config.py            kelas Konfigurasi (dibaca dari .env)
app/errors.py            hierarki ApiError
app/util.py              now_ms, Sandi, KodeOtp, UrlMedia, Teks
app/validator.py         Validator + value object Alamat
app/diskon.py            aturan voucher tanpa database: AturanVoucher (hitung potongan/status), DataVoucher (validasi form admin)
app/schemas.py           badan(): pembaca body JSON + kelas Isi
app/kontainer.py         Kontainer: basis data, email, Midtrans, pembatas laju (satu per aplikasi)
app/konteks.py           Konteks per request (sesi ORM, IP, pengguna) di flask.g
app/blueprint_api.py     BlueprintApi: Blueprint + transaksi per endpoint + metadata dokumentasi
app/middleware.py        IpProxy (WSGI) + PenangananRequest (CORS, gzip, header keamanan, galat JSON)
app/models/              MODEL ORM: dasar, akun (Pengguna, Sesi, Otp*), katalog (Produk, Ulasan, ...), promo (Voucher), transaksi (Pesanan), sistem (LogAudit, ChatPesan, Media)
app/infra/               BasisData (engine+sesi), PembatasLaju, PengirimEmail, KlienMidtrans + MetodeBayar
app/services/            LAYANAN (logika bisnis): akun, katalog, voucher, pesanan, pembayaran, chat, admin, gambar, keamanan, audit
app/auth/ profil/ katalog/ kontak/ favorit/ keranjang/ voucher/ ulasan/ pesanan/ pembayaran/ chat/ admin/ sistem/
                         BLUEPRINT: tiap folder berisi routes.py (controller tipis yang memanggil layanan)
app/web/                 blueprint halaman: routes.py, aset.py (cache+gzip), templates/ (Jinja2)
migrations/              Alembic: env.py (membaca model + .env), versions/ (file migrasi)
app/seed.py              kelas Seeder (data contoh)
frontend/shared/         core.js, base.css, fonts.css (+ fonts/), icons.svg, chat.js
frontend/<halaman>/      script.js (data) + style.css; markup-nya ada di app/web/templates/<halaman>.html
tests/test_api.py        tes alur bisnis end-to-end (SQLite)
tests/test_diskon.py     tes aturan voucher & pembatas laju tanpa database (cepat)
```

Alur satu request: **Blueprint** (`routes.py`, parsing body & hak akses `@wajib`) → **Layanan** (aturan bisnis, `PesananService.checkout`) →
**Model/ORM** (`Pesanan`, `Produk`) → database. `BlueprintApi` membungkus tiap endpoint dalam satu transaksi (commit bila sukses, rollback bila galat).

## Font
`frontend/shared/fonts.css` mendefinisikan tiga font: `--font-judul` (Decemberain, kelas `.font-judul` untuk judul besar dan logo), `--font-ket` (Haleeza, kelas `.font-ket` untuk teks keterangan seperti "Paling dicari!"),
dan `--font-body` (Archiero, semua teks lainnya). Berkas font **tidak ikut** di repo (lisensi): taruh di `frontend/shared/fonts/` sesuai `fonts/README.md`; sebelum berkas ada, browser memakai fallback.
Font dimuat lewat `@font-face` sehingga sama di desktop dan HP; gunakan `.woff2` agar ringan di jaringan seluler. Di layar sempit (≤480px) judul besar otomatis dikecilkan.

## Template engine (Jinja2)
Semua halaman HTML dirender server lewat Jinja2 dari `app/web/templates/`:
- `base.html` memuat `<head>` bersama (CSP, favicon, font, Tailwind) dengan blok `judul`, `robots`, `css`, `isi`, `scripts`. Halaman turunan hanya mengisi blok.
- `auth.html` (turunan `base.html`) adalah kartu login/daftar/lupa; `_tab_auth.html` berisi makro tab Masuk/Daftar; `_dashboard.html` dan `_balasan.html` berisi template yang dipakai beberapa halaman.
- Data dari server disisipkan di template: kategori, rentang harga, jenis pesan kontak (dari `app/config.py`), dan tahun hak cipta. Opsi filter ini langsung ada di HTML.
- `aset('/shared/core.js')` menambah `?v=<waktu ubah>` agar cache browser selalu segar. Tailwind CDN hanya dipakai saat `DEBUG=1` dan `shared/app.css` belum di-build.
- Browser yang membuka alamat salah mendapat halaman `galat.html`; klien API tetap menerima JSON.

Setelah mengubah kelas Tailwind di template, jalankan ulang `npm run css` (sudah memindai `app/web/templates/`).

## Migrasi database (Alembic)
Folder `migrations/` + `alembic.ini` memakai model di `app/models` sebagai acuan; URL database dibaca dari `.env`.

```bash
pip install -r requirements.txt

alembic upgrade head                                  # database BARU: buat semua tabel
alembic revision --autogenerate -m "tambah kolom x"   # setelah mengubah model: buat file migrasi baru (periksa isinya!)
alembic upgrade head                                  # terapkan
alembic downgrade -1                                  # batalkan migrasi terakhir
alembic current                                       # versi database sekarang
```

Database LAMA yang sudah berisi data: jalankan `python manage.py init-db` dulu (menambah kolom yang belum ada), lalu `alembic stamp head`
(menandai database sudah sesuai versi awal tanpa mengubah apa pun). Sesudah itu migrasi berikutnya memakai alur autogenerate di atas.
`python manage.py init-db` tetap bisa dipakai untuk setup cepat di komputer lokal.

## Tes
```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v          # semua tes; memakai SQLite, tidak butuh MariaDB
python -m unittest tests.test_diskon -v          # hanya aturan voucher (tanpa database, < 1 detik)
```

## Upgrade dari versi lama
**Fitur voucher** butuh tabel `voucher` dan kolom baru `pesanan.subtotal / diskon / voucher_id / voucher_kode`. Pilih salah satu:
```bash
alembic upgrade head            # disarankan: migrasi 0002_voucher (juga membuat foreign key voucher_id -> voucher.id)
python manage.py init-db        # cara cepat: CREATE TABLE + ALTER kolom (tanpa foreign key; pakai Alembic untuk produksi)
```

Database yang sudah ada perlu kolom baru (aman diulang):
```bash
pip install -r requirements.txt
python manage.py init-db        # CREATE TABLE IF NOT EXISTS + ALTER kolom baru (midtrans_status, midtrans_data, t_sampai, foto_terima, otomatis)
```
Lalu hitung ulang rating produk dari ulasan (rating lama yang diisi manual diganti rata-rata ulasan):
```sql
UPDATE produk p SET rating = COALESCE((SELECT ROUND(AVG(rating),1) FROM ulasan u WHERE u.produk_id = p.id), 0);
```
Dari versi FastAPI: jalankan `pip install -r requirements.txt` (FastAPI, uvicorn, dan httpx tidak dipakai lagi; boleh di-`pip uninstall`), lalu ganti `uvicorn main:app` dengan `gunicorn main:app`. Skema database tidak berubah.
Pesanan lama bermetode `qris` manual tetap terbaca; pesanan "menunggu bayar" lama akan membuat tagihan Midtrans saat dibuka di `/bayar/<id>`.

## Produksi
- Jalankan: `pip install gunicorn` lalu `gunicorn -w 2 --threads 4 -b 127.0.0.1:5000 main:app` di belakang Nginx (HTTPS). Di Windows pakai `pip install waitress` lalu `waitress-serve --listen=127.0.0.1:5000 main:app`. Isi `PROXY_HOPS=1`. Jangan memakai `flask run`/`python main.py` di produksi (server pengembangan).
- Isi `JWT_SECRET` dengan nilai acak panjang, `MIDTRANS_SERVER_KEY` kunci produksi dengan `MIDTRANS_PRODUKSI=1`, dan SMTP untuk OTP. Ganti semua password akun contoh.
- Tailwind: bangun CSS statis dengan `npm install && npm run css` (Dockerfile sudah melakukannya). Tanpa build, halaman hanya bergaya bila `DEBUG=1` (Tailwind CDN).
- Cadangkan database dan folder `uploads/`. Bukti bayar dan foto barang bersifat privat (cache `private`).