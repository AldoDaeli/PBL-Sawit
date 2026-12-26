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

## B. Saran (belum diubah)

| Tingkat | Temuan | Saran |
|---|---|---|
| Sedang | Token JWT disimpan di `localStorage`; satu XSS saja cukup untuk mencurinya. CSP sudah ketat **kecuali** selama Tailwind CDN dipakai (`'unsafe-eval'` + skrip pihak ketiga). | Di produksi wajib `npm run css` (CDN & `unsafe-eval` otomatis hilang). Jangka panjang: cookie `HttpOnly; SameSite=Strict`. |
| Rendah | Enumerasi akun lewat pendaftaran: respons "Username sudah dipakai" / "Email sudah terdaftar" membocorkan akun mana yang ada (padahal fitur lupa password sudah anti-enumerasi). | Untuk email: selalu balas "kode dikirim", lalu kirim email "akun sudah ada" ke pemiliknya. |
| Rendah | Bukti bayar & foto terima di `/media/bukti/...` bisa dibuka siapa pun yang tahu URL-nya (nama acak 128-bit, jadi tidak bisa ditebak, tetapi bisa bocor lewat tangkapan layar/riwayat). | URL bertanda tangan berumur pendek untuk folder `bukti` dan `terima`. |
| Rendah | `/api/docs` dan `/api/openapi.json` publik: memperlihatkan daftar endpoint admin. | Batasi ke admin atau matikan di produksi. |
| Rendah | `Validator.to_int` diam-diam membulatkan pecahan (`"1500.9"` → 1500) untuk harga/stok. | Pakai `Validator.bulat` (baru, ketat) seperti pada voucher. |
| Smell | `GET /api/produk` menjalankan `sapu()` yang **menulis** ke database (membatalkan pesanan, menghapus sesi/log). Efek samping pada GET publik. | Jadikan perintah terjadwal (`cron` / `flask sapu`). |
| Smell | Konfigurasi ganda: `CFG` (SESI_MENIT, dll.) dan `KATEGORI` di `core.js` harus sama dengan `.env`/`config.py`. Bila `.env` diubah, timer logout di browser tidak ikut. | Sisipkan dari server (template Jinja / `GET /api/kategori` yang sudah ada). |
| Smell | Dashboard admin mengambil **semua** pesanan tanpa paginasi; daftar pesanan customer memanggil `sudahUlas` sekali per produk (N request). | Paginasi + satu endpoint "produk yang sudah saya ulas". |
| Info | Pembatas laju disimpan di memori proses (N worker = N× batas). | Sudah didokumentasikan; tambah `limit_req` di Nginx. |

## C. Pengujian yang dijalankan

- `tests/test_diskon.py`: 18 tes aturan voucher & pembatas laju (tanpa database) — **lulus**.
- Frontend di Chrome sungguhan (Playwright) dengan API tiruan yang memakai aturan voucher asli: label promo katalog, detail produk, kelola voucher admin, pakai/lepas voucher di keranjang + checkout, rincian di halaman bayar — **6/6 lulus**, tanpa galat JavaScript.
- Semua template Jinja dirender, pemeriksaan struktur frontend (id & template yang dipakai JS ada di HTML), `node --check`, `ruff`, `pyright`.
- `tests/test_api.py` (135 tes lama + 10 tes baru: 9 voucher, 1 sapu) **belum dijalankan** di lingkungan pemeriksa karena SQLAlchemy tidak terpasang. Jalankan: `python -m unittest discover -s tests -v`.

## Perbaikan setelah security review 17 Des 2026

| Temuan | Perbaikan |
|---|---|
| M1 CSP lemah bila `npm run css` terlewat | Tailwind CDN + `unsafe-eval` hanya saat `DEBUG=1`. Produksi tanpa `app.css` tetap CSP ketat + log CRITICAL saat start (`PelayanAset.periksa_build`). Pemindahan JWT ke cookie HttpOnly **belum** dikerjakan (perubahan frontend + CSRF; lihat saran jangka panjang). |
| L1 media privat tanpa otorisasi | `bukti`/`terima` hanya dilayani dengan URL bertanda tangan HMAC (`?e=&s=`, `MEDIA_TTL_DETIK`, terikat ke path, `Cache-Control: private, no-store`). URL hanya diberikan API ke pemilik pesanan / admin. |
| L2 enumerasi email saat daftar | Email yang sudah ada dibalas sama seperti email baru; pemilik diberi tahu lewat email (dibatasi 1 per jeda OTP per alamat). Enumerasi *username* tetap ada (perlu untuk UX). |
| L3 `/api/docs` publik | 404 kecuali `API_DOCS=1` / `DEBUG=1`. |
| L4 GET publik menulis DB | `KatalogService.daftar` murni baca. Pekerjaan berkala: `python manage.py sapu [--ulang 60]` (sidecar `sapu` di docker-compose). |
| L5 gambar produk eksternal | Host harus ada di `GAMBAR_HOST_BOLEH`; CSP `img-src` memakai daftar yang sama (+ host Midtrans) alih-alih `https:`. |
| L6 limiter per-proses | `deploy/nginx.conf.example` (limit_req global). |
| Minor | Harga/stok admin memakai `Validator.bulat` (pecahan ditolak). `style-src 'unsafe-inline'` dibiarkan. |
