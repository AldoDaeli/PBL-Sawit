"""Data awal contoh SawitKu: 12 produk, 3 akun demo, pesanan, ulasan."""
import json, os, random, secrets, time

from sqlalchemy import func, select

from .models import Pengguna, Pesanan, PesananItem, Produk, Ulasan, Voucher
from .util import Sandi


class Seeder:
    HARI = 86_400_000
    AKUN = [  # (username, email, password, peran, umur_hari)
        ('admin', 'admin@sawitku.id', 'Admin12345', 'admin', 200),
        ('budi_santoso', 'budi@mail.com', 'Budi12345', 'customer', 90),
        ('siti_aulia', 'siti@mail.com', 'Siti12345', 'customer', 60),
    ]
    ALAMAT = {  # nomor urut akun (mulai 1) -> alamat demo (hanya contoh; ganti/hapus akun demo sebelum produksi)
        2: ('Budi Santoso', '081234567801', 'Jl. Merdeka No. 12, RT 03/RW 05, Kel. Sukajadi', 'Kota Bandung', '40162'),
        3: ('Siti Aulia', '081234567802', 'Jl. Melati Raya No. 7, Perum Griya Asri Blok C', 'Kota Batam', '29444'),
    }
    # (nomor urut pembeli, [(produk_id, qty)], umur_hari, status, alasan)
    PESANAN = [
        (2, [(1, 1), (10, 1)], 75, 'selesai', ''), (2, [(2, 2)], 48, 'selesai', ''), (3, [(4, 1)], 40, 'selesai', ''),
        (2, [(7, 2)], 33, 'selesai', ''), (2, [(6, 3), (12, 1)], 26, 'selesai', ''), (3, [(2, 2), (12, 2)], 22, 'selesai', ''),
        (3, [(3, 2), (7, 3)], 19, 'selesai', ''), (3, [(10, 2), (11, 1)], 15, 'selesai', ''), (2, [(5, 1)], 12, 'selesai', ''),
        (3, [(8, 1)], 9, 'dibatalkan', 'Bukti pembayaran tidak sesuai nominal.'), (2, [(4, 1)], 7, 'selesai', ''),
        (2, [(9, 2)], 5, 'selesai', ''), (3, [(1, 1), (11, 2)], 3, 'dikirim', ''), (2, [(3, 1)], 2, 'diproses', ''),
        (2, [(2, 1), (7, 2)], 1, 'menunggu_verifikasi', ''), (3, [(6, 2)], 0.2, 'menunggu_bayar', ''),
    ]
    ULASAN = [  # (produk, no. akun, rating, teks, balasan, umur_hari, umur_balasan). Hanya produk yang memang dibeli pemiliknya (pesanan selesai)
        (1, 2, 5, 'Tanaman sampai segar dan packing rapi sekali.', 'Terima kasih Kak Budi! Selamat merawat monsteranya.', 70, 69),
        (2, 2, 5, 'Sansevieria kokoh, daunnya tebal. Recommended.', None, 44, 0),
        (4, 3, 4, 'Bunganya cantik, pengiriman agak lama tetapi aman.', 'Terima kasih masukannya, kami akan percepat pengiriman.', 36, 35),
        (3, 3, 5, 'Lucu banget untuk meja kerja!', None, 2, 0),
        (10, 2, 4, 'Pot-nya kokoh dan warnanya sesuai foto.', None, 72, 0),
        (10, 3, 3, 'Bagus, tetapi ada goresan kecil di sisi bawah.', 'Maaf atas ketidaknyamanannya, silakan hubungi kami untuk penggantian.', 12, 11),
        (7, 2, 2, 'Dua daun menguning saat tiba. Semoga cepat pulih.', 'Terima kasih laporannya, kami tambah packing agar lebih aman.', 30, 29),
        (7, 3, 4, 'Tumbuh bagus setelah seminggu.', None, 17, 0),
        (6, 2, 5, 'Segar dan lengkap, sesuai deskripsi.', None, 24, 0),
        (4, 2, 1, 'Pesanan datang terlambat dan tanaman layu.', 'Mohon maaf, kami akan memperbaiki pengemasan. Silakan chat admin untuk penggantian.', 8, 7),
        (12, 2, 4, 'Media tanam gembur, tanaman suka.', None, 24, 0),
        (12, 3, 5, 'Kualitas bagus, harga bersahabat.', None, 20, 0),
        (5, 2, 3, 'Cukup bagus, bunganya belum mekar saat tiba.', None, 10, 0),
        (9, 2, 5, 'Gantungannya kuat dan cantik.', None, 3, 0),
        (11, 3, 4, 'Cocok untuk pemula, mudah dirawat.', None, 13, 0),
    ]
    VOUCHER = [  # contoh voucher: satu untuk semua barang, satu khusus produk #1
        dict(kode='HEMAT10', jenis='persen', nilai=10, cakupan='semua', min_belanja=100_000, maks_diskon=25_000, kuota=100),
        dict(kode='MONSTERA15', jenis='persen', nilai=15, cakupan='produk', produk_id=1, kuota=50),
    ]
    UMUR_PRODUK = {8: 1, 5: 3, 9: 5, 4: 9}   # id produk -> umur (hari); yang lain: 10 + id hari. Dipakai kotak "Baru Masuk" di landing

    def __init__(self, sesi): self.sesi = sesi

    def kosong(self):
        return self.sesi.scalar(select(func.count()).select_from(Pengguna)) == 0

    def jalankan(self, riwayat=True, acak=False, pesanan=False, voucher=False):
        """acak=True (dipakai perintah `seed`): password tiap akun demo diacak dan dikembalikan sebagai [(username, password)],
        jadi tidak ada kredensial tetap yang bisa ditebak dari README. Default (acak=False) dipakai tes.
        pesanan=False (default): TIDAK membuat pesanan contoh, jadi grafik dashboard hanya berisi transaksi asli (lunas di Midtrans).
        pesanan=True hanya untuk tes / demo lokal. voucher=True: tambahkan contoh voucher (VOUCHER)."""
        s, H = self.sesi, self.HARI
        now, kredensial, akun = int(time.time() * 1000), [], {}
        for no, (nama, email, pw, peran, umur) in enumerate(self.AKUN, 1):
            if acak:
                pw = 'Sk' + secrets.token_hex(6) + '9'
                kredensial.append((nama, pw))
            u = Pengguna(username=nama, email=email, hash=Sandi.hash(pw), peran=peran, aktif=True, dibuat=now - umur * H)
            if no in self.ALAMAT: u.simpan_alamat(*self.ALAMAT[no][1:])
            s.add(u)
            s.flush()                                   # id akun terbit berurutan
            akun[no] = u
        with open(os.path.join(os.path.dirname(__file__), 'seed_produk.json'), encoding='utf-8') as f: daftar = json.load(f)
        info = {}
        for p in daftar:
            obj = Produk(id=p['id'], nama=p['nama'], kategori=p['kategori'], harga=p['harga'], stok=p['stok'], terjual=p['terjual'], rating=0,
                         best_seller=bool(p['bestSeller']), gambar=p['gambar'], deskripsi=p['deskripsi'], dibuat=now - self.UMUR_PRODUK.get(p['id'], 10 + p['id']) * H)
            obj.set_spek(p['spesifikasi'])
            s.add(obj)
            info[p['id']] = p
        s.flush()

        rencana = list(self.PESANAN) if pesanan else []
        if pesanan and riwayat:   # riwayat tambahan agar grafik tren punya sebaran wajar (deterministik)
            r = random.Random(20260930)
            for d in range(118, 3, -1):
                if r.random() >= 0.18 + (1 - d / 118) * 0.32: continue
                no, dipakai, isi = r.choice([2, 3]), set(), []
                for _ in range(1 + (1 if r.random() < 0.35 else 0)):
                    pid = r.randint(1, len(info))
                    while pid in dipakai: pid = r.randint(1, len(info))
                    dipakai.add(pid)
                    isi.append((pid, r.randint(1, 3)))
                batal = r.random() < 0.07
                rencana.append((no, isi, d + r.random(), 'dibatalkan' if batal else 'selesai', 'Bukti pembayaran tidak sesuai nominal.' if batal else ''))
        for no, isi, umur, status, alasan in sorted(rencana, key=lambda x: -x[2]):   # terlama dulu -> id naik menurut waktu
            dibuat = int(now - umur * H)
            pen, tel, alm, kota, pos = self.ALAMAT[no]
            o = Pesanan(user_id=akun[no].id, total=sum(info[p]['harga'] * q for p, q in isi), status=status, alasan=alasan, penerima=pen, telepon=tel,
                        alamat=alm, kota=kota, kode_pos=pos, dibuat=dibuat, batas_bayar=now + 20 * 3600000 if status == 'menunggu_bayar' else dibuat + H)
            for p, q in isi:
                o.items.append(PesananItem(produk_id=p, nama=info[p]['nama'], gambar=info[p]['gambar'], harga=info[p]['harga'], qty=q))
            s.add(o)
            s.flush()
        for pid, no, rating, teks, balasan, umur, umur_b in self.ULASAN:
            s.add(Ulasan(produk_id=pid, user_id=akun[no].id, rating=rating, teks=teks, balasan_teks=balasan,
                         balasan_dibuat=int(now - umur_b * H) if balasan else None, dibuat=int(now - umur * H)))
        s.flush()
        for pid in info: s.get(Produk, pid).hitung_ulang_rating(s)         # rating produk = rata-rata ulasan; tanpa ulasan = 0
        if voucher:
            for v in self.VOUCHER: s.add(Voucher(**v, terpakai=0, dibuat=now))
        s.commit()
        return kredensial
