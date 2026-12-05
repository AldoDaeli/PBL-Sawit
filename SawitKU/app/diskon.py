"""Aturan voucher TANPA database: validasi isian admin (`DataVoucher`) dan perhitungan potongan (`AturanVoucher`).

Dipisah dari model ORM agar aturan bisnisnya bisa diuji tanpa database dan dipakai di tiga tempat yang hasilnya harus sama:
pratinjau voucher di keranjang, checkout, dan label harga promo di katalog. Semua nominal dalam Rupiah (bilangan bulat).

Aturan:
  - jenis 'persen' (1–90%, boleh dibatasi `maks_diskon`) atau 'nominal' (potongan tetap);
  - cakupan 'semua' (seluruh isi keranjang) atau 'produk' (hanya baris produk tertentu);
  - `min_belanja` dihitung dari barang yang mendapat potongan;
  - total setelah potongan minimal MIN_BAYAR, karena tagihan Midtrans tidak boleh nol."""
import re
from dataclasses import dataclass
from typing import Optional

from .errors import ApiError
from .util import Teks
from .validator import Validator


class VoucherTidakBerlaku(ApiError):
    """Voucher ada, tetapi tidak bisa dipakai sekarang (nonaktif, kedaluwarsa, kuota habis, syarat belanja belum terpenuhi)."""


@dataclass(frozen=True)
class Baris:
    """Satu baris belanja. Harga selalu dari database, tidak pernah dari klien."""
    produk_id: int
    harga: int
    qty: int

    @property
    def subtotal(self): return self.harga * self.qty


@dataclass(frozen=True)
class AturanVoucher:
    PERSEN, NOMINAL = 'persen', 'nominal'
    SEMUA, PRODUK = 'semua', 'produk'
    MIN_BAYAR = 1000
    PESAN_STATUS = {'nonaktif': 'Voucher ini sedang tidak aktif.', 'terjadwal': 'Voucher ini belum mulai berlaku.',
                    'kedaluwarsa': 'Voucher ini sudah kedaluwarsa.', 'habis': 'Kuota voucher ini sudah habis.'}

    kode: str
    jenis: str
    nilai: int
    cakupan: str = SEMUA
    produk_id: Optional[int] = None
    min_belanja: int = 0
    maks_diskon: int = 0           # khusus persen; 0 = tanpa batas
    kuota: int = 0                 # 0 = tanpa batas
    terpakai: int = 0
    mulai: Optional[int] = None    # ms epoch; None = langsung berlaku
    berakhir: Optional[int] = None
    aktif: bool = True

    # ---------------- Status ----------------
    def status(self, sekarang):
        """'aktif' | 'nonaktif' | 'terjadwal' | 'kedaluwarsa' | 'habis'."""
        if not self.aktif: return 'nonaktif'
        if self.mulai and sekarang < self.mulai: return 'terjadwal'
        if self.berakhir and sekarang > self.berakhir: return 'kedaluwarsa'
        if self.kuota and self.terpakai >= self.kuota: return 'habis'
        return 'aktif'

    def pastikan_berlaku(self, sekarang):
        s = self.status(sekarang)
        if s != 'aktif': raise VoucherTidakBerlaku(self.PESAN_STATUS[s])

    # ---------------- Perhitungan ----------------
    def berlaku_untuk(self, produk_id): return self.cakupan == self.SEMUA or self.produk_id == produk_id

    def potongan(self, baris):
        """Potongan (Rupiah) untuk isi keranjang `baris`. Lempar VoucherTidakBerlaku bila syaratnya tidak terpenuhi."""
        subtotal = sum(b.subtotal for b in baris)
        dasar = sum(b.subtotal for b in baris if self.berlaku_untuk(b.produk_id))
        if not dasar: raise VoucherTidakBerlaku('Voucher ini hanya untuk produk tertentu yang tidak ada di keranjangmu.')
        if dasar < self.min_belanja:
            raise VoucherTidakBerlaku(f'Minimal belanja {Teks.rupiah(self.min_belanja)} untuk memakai voucher ini.')
        if self.jenis == self.PERSEN:
            hasil = dasar * self.nilai // 100
            if self.maks_diskon: hasil = min(hasil, self.maks_diskon)
        else:
            hasil = min(self.nilai, dasar)
        hasil = min(hasil, subtotal - self.MIN_BAYAR)
        if hasil <= 0: raise VoucherTidakBerlaku(f'Total belanja minimal {Teks.rupiah(self.MIN_BAYAR + 1)} untuk memakai voucher.')
        return hasil

    def harga_promo(self, produk_id, harga):
        """Harga SATU unit setelah voucher (untuk label di katalog), atau None bila voucher tidak berlaku untuk pembelian satu unit."""
        try: return harga - self.potongan([Baris(produk_id, harga, 1)])
        except VoucherTidakBerlaku: return None

    def ringkasan(self):
        """Teks singkat untuk pembeli, mis. 'Diskon 10% (maks. Rp20.000) · min. belanja Rp100.000'."""
        if self.jenis == self.PERSEN:
            teks = f'Diskon {self.nilai}%' + (f' (maks. {Teks.rupiah(self.maks_diskon)})' if self.maks_diskon else '')
        else:
            teks = f'Potongan {Teks.rupiah(self.nilai)}'
        return teks + (f' · min. belanja {Teks.rupiah(self.min_belanja)}' if self.min_belanja else '')


@dataclass
class DataVoucher:
    """Isian voucher dari form admin yang sudah divalidasi."""
    POLA_KODE = re.compile(r'^[A-Z0-9][A-Z0-9_-]{2,19}$')
    MAKS_MS = 4_102_444_800_000            # 1 Jan 2100: batas wajar tanggal (ms epoch)

    kode: str
    jenis: str
    nilai: int
    cakupan: str
    produk_id: Optional[int]
    min_belanja: int
    maks_diskon: int
    kuota: int
    maks_per_pengguna: int
    mulai: Optional[int]
    berakhir: Optional[int]
    aktif: bool
    publik: bool

    @staticmethod
    def _angka(b, kunci, pesan, lo, hi, bawaan=None):
        """Bilangan bulat lo..hi dari body. Kosong -> `bawaan` (bila None berarti wajib diisi)."""
        v = b.get(kunci)
        if v is None or v == '':
            if bawaan is None: raise ApiError(pesan)
            return bawaan
        n = Validator.bulat(v, pesan)
        if not lo <= n <= hi: raise ApiError(pesan)
        return n

    @classmethod
    def normal_kode(cls, v): return str(v or '').strip().upper()       # panjang divalidasi POLA_KODE (tidak dipotong diam-diam)

    @classmethod
    def dari_body(cls, b):
        kode = cls.normal_kode(b.get('kode'))
        if not cls.POLA_KODE.match(kode): raise ApiError('Kode voucher 3–20 karakter: huruf, angka, garis bawah, atau strip.')
        jenis = b.get('jenis')
        if jenis == AturanVoucher.PERSEN:
            nilai = cls._angka(b, 'nilai', 'Diskon persen harus 1–90%.', 1, 90)
            maks_diskon = cls._angka(b, 'maksDiskon', 'Batas maksimal diskon Rp0–Rp10.000.000 (0 = tanpa batas).', 0, 10_000_000, 0)
        elif jenis == AturanVoucher.NOMINAL:
            nilai, maks_diskon = cls._angka(b, 'nilai', 'Potongan nominal Rp1.000–Rp10.000.000.', 1000, 10_000_000), 0
        else:
            raise ApiError('Jenis voucher tidak valid.')
        cakupan = b.get('cakupan') or AturanVoucher.SEMUA
        if cakupan not in (AturanVoucher.SEMUA, AturanVoucher.PRODUK): raise ApiError('Cakupan voucher tidak valid.')
        produk_id = cls._angka(b, 'produkId', 'Pilih produk untuk voucher ini.', 1, 2**31 - 1) if cakupan == AturanVoucher.PRODUK else None
        mulai = cls._angka(b, 'mulai', 'Tanggal mulai tidak valid.', 0, cls.MAKS_MS, 0) or None
        berakhir = cls._angka(b, 'berakhir', 'Tanggal berakhir tidak valid.', 0, cls.MAKS_MS, 0) or None
        if mulai and berakhir and berakhir <= mulai: raise ApiError('Tanggal berakhir harus setelah tanggal mulai.')
        return cls(kode=kode, jenis=jenis, nilai=nilai, cakupan=cakupan, produk_id=produk_id,
                   min_belanja=cls._angka(b, 'minBelanja', 'Minimal belanja Rp0–Rp100.000.000.', 0, 100_000_000, 0),
                   maks_diskon=maks_diskon,
                   kuota=cls._angka(b, 'kuota', 'Kuota 0–1.000.000 (0 = tanpa batas).', 0, 1_000_000, 0),
                   maks_per_pengguna=cls._angka(b, 'maksPerPengguna', 'Batas pemakaian per pembeli 1–100.', 1, 100, 1),
                   mulai=mulai, berakhir=berakhir, aktif=b.get('aktif') is not False, publik=b.get('publik') is not False)

    KOLOM = ('kode', 'jenis', 'nilai', 'cakupan', 'produk_id', 'min_belanja', 'maks_diskon', 'kuota', 'maks_per_pengguna',
             'mulai', 'berakhir', 'aktif', 'publik')

    def terapkan(self, v):
        """Salin isian ke model Voucher; kembalikan {kolom: [lama, baru]} untuk jejak audit."""
        jejak = {}
        for k in self.KOLOM:
            lama, baru = getattr(v, k, None), getattr(self, k)
            if lama != baru: jejak[k] = [lama, baru]
            setattr(v, k, baru)
        return jejak
