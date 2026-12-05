# Berkas font SawitKu

Taruh berkas font di folder ini dengan nama persis seperti di bawah (`.woff2` paling ringan untuk mobile; `.ttf`/`.otf` juga dibaca):

| Font | Dipakai untuk | Nama berkas |
|---|---|---|
| Decemberain | judul besar (kelas `.font-judul`) | `Decemberain.woff2` / `.ttf` / `.otf` |
| Haleeza | teks keterangan tulisan tangan (kelas `.font-ket`) | `Haleeza.woff2` / `.ttf` / `.otf` |
| Archiero Bold | semua teks lainnya | `Archiero.woff2` / `.ttf` / `.otf` |

Periksa lisensi tiap font sebelum dipakai di situs yang dipublikasikan (versi "Demo" biasanya hanya untuk pemakaian pribadi dan bisa kekurangan karakter).
Mengganti font nanti cukup mengubah `--font-judul`, `--font-ket`, `--font-body` di `../fonts.css` (dan `fontFamily` di `tailwind.config.js` + `frontend/shared/tailwind.js`).