# Catatan audit & perubahan (5 Des 2026)

Ringkasan pemeriksaan kode SawitKU: bug, kode busuk (code smell), dan celah keamanan. Bagian A sudah diperbaiki di kode ini,
bagian B adalah saran yang **sengaja tidak diubah** karena mengubah perilaku/arsitektur dan perlu keputusanmu.

## A. Sudah diperbaiki

| # | Tingkat | Temuan | Perbaikan |
|---|---|---|---|
| 1 | **Sedang (bug bisnis)** | Sapu otomatis membatalkan pesanan `menunggu_bayar` yang lewat batas **walaupun Midtrans sudah mencatat `settlement`** (pembeli sudah bayar, belum sempat unggah bukti). Akibatnya stok dilepas ke orang lain padahal uang sudah masuk. | `PesananService.sapu` melewati pesanan berstatus Midtrans `settlement/capture`; admin yang memutuskan. Ada tesnya. |
| 2 | Rendah | Klik ganda "favorit"/"tambah keranjang" (dua request bersamaan) memicu `IntegrityError` → **HTTP 500**. | `Layanan._flush_unik()` mengubahnya menjadi 409 berpesan jelas. |
| 3 | Rendah | Tombol "Balas lewat email" (admin) menyusun `mailto:` dari email tamu tanpa di-encode; email seperti `a?cc=x@evil.com` bisa menyisipkan penerima/isi di aplikasi email admin. | `encodeURIComponent(p.email)`. |
| 4 | Smell (performa) | `Api.pesananById` mengunduh **semua** pesanan lalu mencari satu, padahal `GET /api/pesanan/<id>` sudah ada tetapi tidak pernah dipakai. | Memakai endpoint detail (halaman bayar & konfirmasi terima). |
| 5 | Smell (kode mati) | `konteks_ada()`, `Konteks.terbuka`, `ratingTeks()` (JS), `init()` kosong di `register/script.js`, 7 impor tak terpakai, sisa komentar ganda di `customer/script.js`. | Dihapus. |
| 6 | Smell (logika mustahil) | `ProfilService.ubah` mengecek "apakah email SAYA dipakai orang lain" (`cari_email(u.email, u.id)`), tidak mungkin terjadi karena kolom email unik. | Dihapus. |
| 7 | Smell (duplikasi) | Pesan validasi password ditulis dua versi berbeda; normalisasi email ditulis ulang di `email_minta`. | Memakai `PESAN_PASSWORD` dan `_email()`. |
| 8 | Smell | `raise` di dalam `except` tanpa `from` (8 tempat): traceback menampilkan dua galat dan menyesatkan saat debug. | `raise ... from None`. |
| 9 | Smell | `Image.MAX_IMAGE_PIXELS` (variabel global Pillow) diubah setiap `PenyimpanGambar()` dibuat. | Diatur sekali di tingkat modul. |
| 10 | Smell (testabilitas) | `import app` langsung memuat Flask + SQLAlchemy, jadi aturan bisnis murni tidak bisa diuji tanpa database. | Impor berat dipindah ke dalam `create_app()`. |
| 11 | Smell (dokumen) | Daftar isi README menunjuk 7 bagian yang tidak ada; jumlah blueprint salah. | Diperbarui. |
| 12 | Kebersihan | Zip berisi folder `__pycache__/*.pyc` (sudah di `.gitignore` tetapi ikut terkirim). | Tidak disertakan. |

### Perbaikan 26 Des 2026

| # | Tingkat | Temuan | Perbaikan |
|---|---|---|---|
| 13 | **Sedang** | Username/email yang diakhiri newline lolos validasi, jadi siapa pun bisa mendaftar sebagai `"admin\n"` yang tampil sebagai **admin** di ulasan. | `fullmatch` di `Validator`. |
| 14 | Rendah | Bukti bayar & foto terima bisa dibuka siapa pun yang punya URL-nya, selamanya. | URL bertanda tangan (`UrlMedia`, berlaku `MEDIA_TTL_DETIK`), `Cache-Control: no-store`. |
| 15 | Rendah | Pendaftaran dan ganti email membocorkan email mana yang punya akun. | Respons selalu sama; pemilik email diberi tahu lewat email, kode tidak dikirim. "Username sudah dipakai" tetap ada karena username memang tampil di ulasan. |
| 16 | Rendah | `/api/docs` dan `/api/openapi.json` publik. | 404 kecuali `API_DOCS=1` (atau `DEBUG=1`). |
| 17 | Rendah | Foto produk bisa diisi link luar (pelacakan pengunjung, gambar bisa berubah/hilang). | Hanya unggahan. Produk lama yang masih memakai link tetap bisa diedit dan tampil selama host-nya ada di `GAMBAR_HOST_BOLEH` (CSP `img-src`). |
| 18 | Rendah | Harga/stok/jumlah pecahan dibulatkan diam-diam. | `Validator.to_int` dihapus, semua memakai `Validator.bulat`. |

### Audit ulang + perampingan (ponytail), diuji juga di MariaDB 10.11

| # | Tingkat | Temuan | Perbaikan |
|---|---|---|---|
| 19 | **Sedang** | Tebakan OTP yang dikirim serentak tidak terhitung semua (12 tebakan tercatat 4), jadi batas 5 kali salah bisa dilewati. | Baris OTP dikunci (`FOR UPDATE`) dan pemeriksaannya disatukan di `AkunDasar.periksa_kode`. |
| 20 | **Sedang** | Login gagal serentak memicu deadlock MariaDB: respons 500 dan hitungan anti brute force hilang. | `PembatasLogin.catat_gagal` membuat barisnya lebih dulu; `kunci_baris` selalu membaca isi terbaru. |
| 21 | **Sedang (bug bisnis)** | Admin menyimpan form produk yang sudah lama terbuka: stok kembali ke angka lama, penjualan sejak itu hilang (oversell). | Stok hanya dikirim bila diubah admin. |
| 22 | Sedang | Lupa password membocorkan email terdaftar lewat lama respons (menunggu SMTP vs langsung). | Email reset & pemberitahuan dikirim di thread latar. |
| 23 | Rendah | Klik ganda "Daftar" memicu deadlock (500), karena tiap pendaftaran membersihkan seluruh tabel OTP. | Pembersihan dipindah ke `sapu()`; permintaan ganda menjadi 409. |
| 24 | Rendah | Email `x,korban@mail.com` diterima dan dikirim SMTP ke dua alamat. | Tanda baca daftar alamat ditolak `Validator.email_ok`. |
| 25 | Rendah | Galat saat admin menyetujui pembayaran / pembeli mengulas tidak muncul di layar. | `await` yang hilang di `script.js`. |
| 26 | Rendah | Klik ganda "tambah keranjang" serentak: sukses tetapi jumlahnya kurang. | Penjumlahan dilakukan database. |
| 27 | Rampingkan | 23 kelas schema tanpa isi, `KATEGORI` ganda di JS, tema Tailwind ganda, fungsi & template dashboard dobel, cek "sudah diulas" satu request per produk, ikon/CSS/berkas mati. | Digabung atau dihapus. Tampilan sama (dibandingkan per piksel). |
| 28 | Rendah | `GET /api/produk` publik menulis ke database. | `python manage.py sapu [--ulang 60]`, dijalankan container `sapu` di docker-compose; satu koneksi database dipakai terus. |
| 29 | Rendah | Produksi tanpa `npm run css` diam-diam memakai Tailwind CDN. | CSP tetap ketat + log CRITICAL saat start (`PelayanAset.periksa_build`). |

`TestHakAkses` memeriksa semua endpoint: tanpa login 401, salah peran 403. Endpoint baru yang lupa `@wajib` langsung menggagalkan tes.

## B. Saran (belum diubah)

| Tingkat | Temuan | Saran |
|---|---|---|
| Sedang | Token JWT disimpan di `localStorage`; satu XSS saja cukup untuk mencurinya. CSP di produksi sudah ketat: Tailwind CDN + `unsafe-eval` hanya saat `DEBUG=1`. | Jangka panjang: cookie `HttpOnly; SameSite=Strict`. |
| Smell | `CFG` di `core.js` (SESI_MENIT, AUTO_TERIMA_JAM, MAKS_MB) harus sama dengan `.env`. | Samakan manual bila `.env` diubah. |
| Smell | Dashboard admin mengambil **semua** pesanan tanpa paginasi. | Paginasi bila pesanan sudah ribuan. |
| Rendah | Kontainer berjalan sebagai root (`Dockerfile` tanpa `USER`). | Tambah pengguna biasa; pastikan volume `uploads` dan folder `logs` bisa ditulis. |
| Rendah | Akun bisa sengaja diblokir orang lain dengan 5 login salah (username tampil di ulasan). | Pantau `auth.gagal`; pertimbangkan 2FA untuk admin. |
| Info | Pembatas laju disimpan di memori proses (N worker = N× batas). | `limit_req` di Nginx, contoh di `deploy/nginx.conf.example`. |
| Info | Pillow 13.0.0: CVE-2026-137940 (`ImageMath`, tidak dipakai di sini), perbaikan di 13.1.0. | Naikkan versi begitu 13.1.0 rilis; sampai saat itu pip-audit merah. |

## C. Pengujian yang dijalankan

- `tests/test_diskon.py`: 18 tes aturan voucher & pembatas laju (tanpa database) — **lulus**.
- Frontend di Chrome sungguhan (Playwright) dengan API tiruan yang memakai aturan voucher asli: label promo katalog, detail produk, kelola voucher admin, pakai/lepas voucher di keranjang + checkout, rincian di halaman bayar — **6/6 lulus**, tanpa galat JavaScript.
- Semua template Jinja dirender, pemeriksaan struktur frontend (id & template yang dipakai JS ada di HTML), `node --check`, `ruff`, `pyright`.
- Seluruh tes (`python -m unittest discover -s tests`, SQLite): **152 lulus**; `test_api.py` juga lulus di MariaDB 10.11 (26 Des 2026).
