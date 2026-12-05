"""Uji aturan voucher MURNI (app/diskon.py) dan pembatas laju: tanpa database, tanpa Flask. Cepat, dan bisa dijalankan walau
MariaDB/SQLAlchemy belum terpasang:  python -m unittest tests.test_diskon -v"""
import unittest

from app.diskon import AturanVoucher, Baris, DataVoucher, VoucherTidakBerlaku
from app.errors import ApiError, TerlaluBanyak
from app.infra.laju import PembatasLaju

JAM = 3_600_000


def persen(nilai, **k): return AturanVoucher(kode='UJI', jenis='persen', nilai=nilai, **k)
def nominal(nilai, **k): return AturanVoucher(kode='UJI', jenis='nominal', nilai=nilai, **k)


class TestPotongan(unittest.TestCase):
    KERANJANG = [Baris(1, 100_000, 2), Baris(2, 50_000, 1)]      # subtotal 250.000

    def test_persen_semua_barang_dibulatkan_ke_bawah(self):
        self.assertEqual(persen(10).potongan(self.KERANJANG), 25_000)
        self.assertEqual(persen(7).potongan([Baris(1, 14_999, 1)]), 1049)           # 1049,93 -> 1049 (pembeli tidak pernah rugi pecahan)

    def test_persen_dibatasi_maks_diskon(self):
        self.assertEqual(persen(50, maks_diskon=30_000).potongan(self.KERANJANG), 30_000)

    def test_nominal_tidak_melebihi_harga_barang(self):
        self.assertEqual(nominal(20_000).potongan(self.KERANJANG), 20_000)
        self.assertEqual(nominal(80_000, cakupan='produk', produk_id=2).potongan(self.KERANJANG), 50_000)   # hanya baris produk #2

    def test_cakupan_produk_hanya_memotong_baris_produk_itu(self):
        self.assertEqual(persen(10, cakupan='produk', produk_id=1).potongan(self.KERANJANG), 20_000)
        with self.assertRaisesRegex(VoucherTidakBerlaku, 'produk tertentu'):
            persen(10, cakupan='produk', produk_id=9).potongan(self.KERANJANG)

    def test_min_belanja_dihitung_dari_barang_yang_dipotong(self):
        a = persen(10, cakupan='produk', produk_id=2, min_belanja=60_000)
        with self.assertRaisesRegex(VoucherTidakBerlaku, r'Minimal belanja Rp60\.000'): a.potongan(self.KERANJANG)
        self.assertEqual(persen(10, min_belanja=250_000).potongan(self.KERANJANG), 25_000)      # tepat di batas: boleh

    def test_total_tidak_pernah_di_bawah_min_bayar(self):
        self.assertEqual(nominal(10_000).potongan([Baris(1, 5_000, 1)]), 4_000)           # sisa tagihan Rp1.000
        with self.assertRaises(VoucherTidakBerlaku): nominal(5_000).potongan([Baris(1, 1_000, 1)])

    def test_harga_promo_satu_unit(self):
        self.assertEqual(persen(15).harga_promo(1, 100_000), 85_000)
        self.assertIsNone(persen(15, min_belanja=200_000).harga_promo(1, 100_000))         # bersyarat: tidak dijadikan label harga
        self.assertIsNone(persen(15, cakupan='produk', produk_id=2).harga_promo(1, 100_000))

    def test_ringkasan(self):
        self.assertEqual(persen(10, maks_diskon=25_000, min_belanja=100_000).ringkasan(), 'Diskon 10% (maks. Rp25.000) · min. belanja Rp100.000')
        self.assertEqual(nominal(15_000).ringkasan(), 'Potongan Rp15.000')


class TestStatus(unittest.TestCase):
    def test_status_berurutan(self):
        t = 10 * JAM
        self.assertEqual(persen(10).status(t), 'aktif')
        self.assertEqual(persen(10, aktif=False).status(t), 'nonaktif')
        self.assertEqual(persen(10, mulai=t + 1).status(t), 'terjadwal')
        self.assertEqual(persen(10, berakhir=t - 1).status(t), 'kedaluwarsa')
        self.assertEqual(persen(10, kuota=3, terpakai=3).status(t), 'habis')
        self.assertEqual(persen(10, kuota=0, terpakai=999).status(t), 'aktif')            # kuota 0 = tanpa batas

    def test_pastikan_berlaku_melempar_pesan_jelas(self):
        with self.assertRaisesRegex(VoucherTidakBerlaku, 'kedaluwarsa'): persen(10, berakhir=1).pastikan_berlaku(JAM)


class TestDataVoucher(unittest.TestCase):
    DASAR = {'kode': ' hemat10 ', 'jenis': 'persen', 'nilai': 10}

    def data(self, **k): return DataVoucher.dari_body({**self.DASAR, **k})

    def test_kode_dinormalkan_dan_bawaan_terisi(self):
        d = self.data()
        self.assertEqual((d.kode, d.cakupan, d.produk_id, d.kuota, d.maks_per_pengguna, d.aktif, d.publik), ('HEMAT10', 'semua', None, 0, 1, True, True))

    def test_kode_tidak_valid_ditolak(self):
        for kode in ('', 'AB', 'A B C', 'KODE<script>', 'X' * 21, '-AWAL'):
            with self.assertRaises(ApiError, msg=kode): self.data(kode=kode)

    def test_nilai_harus_bulat_dan_dalam_rentang(self):
        for nilai in (0, 91, 10.5, '1e1', True, None, 'abc', float('nan')):
            with self.assertRaises(ApiError, msg=repr(nilai)): self.data(nilai=nilai)
        self.assertEqual(self.data(nilai='15').nilai, 15)
        with self.assertRaises(ApiError): self.data(jenis='nominal', nilai=500)
        self.assertEqual(self.data(jenis='nominal', nilai=5000, maksDiskon=99).maks_diskon, 0)   # maks diskon hanya untuk persen

    def test_jenis_dan_cakupan(self):
        with self.assertRaises(ApiError): self.data(jenis='gratis')
        with self.assertRaises(ApiError): self.data(cakupan='kategori')
        with self.assertRaisesRegex(ApiError, 'Pilih produk'): self.data(cakupan='produk')
        self.assertEqual(self.data(cakupan='produk', produkId=3).produk_id, 3)
        self.assertIsNone(self.data(cakupan='semua', produkId=3).produk_id)                       # produkId diabaikan untuk semua barang

    def test_periode(self):
        with self.assertRaisesRegex(ApiError, 'setelah tanggal mulai'): self.data(mulai=2 * JAM, berakhir=JAM)
        d = self.data(mulai='', berakhir=None)
        self.assertEqual((d.mulai, d.berakhir), (None, None))

    def test_terapkan_mengembalikan_jejak_perubahan(self):
        class Model: pass
        m = Model()
        self.data().terapkan(m)
        jejak = self.data(nilai=20, aktif=False).terapkan(m)
        self.assertEqual(jejak, {'nilai': [10, 20], 'aktif': [True, False]})


class TestPembatasLaju(unittest.TestCase):
    def test_batasi_mencatat_dan_menolak(self):
        laju = PembatasLaju()
        for _ in range(3): laju.batasi('x', 3, 60, 'ip1')
        with self.assertRaises(TerlaluBanyak): laju.batasi('x', 3, 60, 'ip1')
        laju.batasi('x', 3, 60, 'ip2')                                                    # kunci lain tidak terpengaruh

    def test_penuh_tidak_mencatat_catat_tidak_memeriksa(self):
        laju = PembatasLaju()
        for _ in range(5): self.assertFalse(laju.penuh('v', 2, 60, 'u1'))                 # memeriksa saja tidak menambah hitungan
        laju.catat('v', 60, 'u1'); laju.catat('v', 60, 'u1')
        self.assertTrue(laju.penuh('v', 2, 60, 'u1'))


if __name__ == '__main__':
    unittest.main()
