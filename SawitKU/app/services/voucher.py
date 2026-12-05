"""Voucher: kelola (admin), daftar publik + label harga promo (katalog), pratinjau di keranjang, dan pemakaian saat checkout (pembeli).

Kode voucher bisa bersifat rahasia (mis. khusus pelanggan setia, `publik=False`), jadi TEBAKAN kode yang salah dibatasi per akun DAN
per IP. Hanya percobaan gagal yang dihitung (pembeli yang mengubah jumlah barang tidak kena batas), tetapi begitu batas tercapai
SEMUA pengecekan ditolak lebih dulu, termasuk kode yang benar, sehingga tidak ada celah untuk memastikan tebakan."""
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from ..diskon import AturanVoucher, Baris, DataVoucher, VoucherTidakBerlaku
from ..errors import ApiError, Konflik, TerlaluBanyak, TidakDitemukan
from ..infra.laju import PESAN as PESAN_LAJU
from ..models import Keranjang, Pesanan, Produk, StatusPesanan, Voucher
from ..util import now_ms
from .dasar import Layanan


class VoucherService(Layanan):
    PESAN_TIDAK_ADA = 'Kode voucher tidak ditemukan.'

    # ---------------- Admin ----------------
    def daftar_admin(self):
        sekarang = now_ms()
        rows = self.sesi.scalars(select(Voucher).options(joinedload(Voucher.produk)).order_by(Voucher.dibuat.desc(), Voucher.id.desc())).all()
        return [v.ke_dict(sekarang) for v in rows]

    def _validasi(self, b, kecuali_id=None):
        d = DataVoucher.dari_body(b.data())
        if d.produk_id is not None and self.sesi.get(Produk, d.produk_id) is None: raise ApiError('Produk untuk voucher tidak ditemukan.')
        q = select(Voucher.id).where(Voucher.kode == d.kode)
        if self.sesi.scalar(q.where(Voucher.id != kecuali_id) if kecuali_id else q) is not None: raise Konflik('Kode voucher sudah dipakai.')
        return d

    def buat(self, adm, b):
        d = self._validasi(b)
        v = Voucher(terpakai=0, dibuat=now_ms())
        d.terapkan(v)
        self.sesi.add(v)
        try: self.sesi.flush()
        except IntegrityError: raise Konflik('Kode voucher sudah dipakai.') from None     # balapan dua admin dengan kode sama
        self.audit.catat('voucher.buat', adm, f'voucher#{v.id}', {'kode': v.kode, 'ringkasan': v.aturan.ringkasan(), 'cakupan': v.cakupan,
                                                                  'produk_id': v.produk_id, 'kuota': v.kuota})
        return v.ke_dict()

    def ubah(self, adm, vid, b):
        v = self.kunci_baris(Voucher, Voucher.id == vid)
        if not v: raise TidakDitemukan('Voucher tidak ditemukan.')
        d = self._validasi(b, kecuali_id=vid)
        if d.kuota and d.kuota < v.terpakai: raise ApiError(f'Kuota tidak boleh lebih kecil dari yang sudah terpakai ({v.terpakai}).')
        jejak = d.terapkan(v)
        self.audit.catat('voucher.ubah', adm, f'voucher#{vid}', {'kode': v.kode, 'perubahan': jejak or 'tidak ada perubahan'})
        self.sesi.flush()
        return v.ke_dict()

    def toggle(self, adm, vid):
        v = self.kunci_baris(Voucher, Voucher.id == vid)
        if not v: raise TidakDitemukan('Voucher tidak ditemukan.')
        v.aktif = not v.aktif
        self.audit.catat('voucher.aktifkan' if v.aktif else 'voucher.nonaktifkan', adm, f'voucher#{vid}', {'kode': v.kode})
        return {'aktif': bool(v.aktif)}

    def hapus(self, adm, vid):
        """Pesanan lama tetap menyimpan kode & nominal diskonnya (voucher_id menjadi NULL)."""
        v = self.ambil(Voucher, vid, 'Voucher tidak ditemukan.')
        self.audit.catat('voucher.hapus', adm, f'voucher#{vid}', {'kode': v.kode, 'terpakai': v.terpakai})
        self.sesi.delete(v)

    # ---------------- Publik (katalog & keranjang) ----------------
    def _berlaku_publik(self):
        """Voucher publik yang bisa dipakai sekarang (aktif, dalam periode, kuota tersisa)."""
        sekarang = now_ms()
        rows = self.sesi.scalars(select(Voucher).options(joinedload(Voucher.produk)).where(Voucher.publik.is_(True), Voucher.aktif.is_(True))
                                 .order_by(Voucher.id)).all()
        return [v for v in rows if v.aturan.status(sekarang) == 'aktif']

    def publik(self): return [v.ke_dict_publik() for v in self._berlaku_publik()]

    def tempel_promo(self, produk, rinci=False):
        """Tambahkan `promo` ke tiap dict produk: harga satu unit termurah setelah voucher publik terbaik, atau None.
        Dihitung server (aturan yang sama dengan checkout) agar label di katalog tidak pernah berbeda dari tagihan.
        rinci=True (halaman detail): tambahkan juga daftar `voucher` yang bisa dipakai untuk produk itu, termasuk yang bersyarat."""
        aturan = [v.aturan for v in self._berlaku_publik()]
        for p in produk:
            terbaik = None
            for a in aturan:
                if not a.berlaku_untuk(p['id']): continue
                harga = a.harga_promo(p['id'], p['harga'])
                if harga is not None and (terbaik is None or harga < terbaik[1]): terbaik = (a, harga)
            p['promo'] = None if terbaik is None else {
                'kode': terbaik[0].kode, 'harga': terbaik[1], 'hemat': p['harga'] - terbaik[1],
                'persen': max(1, round((p['harga'] - terbaik[1]) * 100 / p['harga'])), 'ringkasan': terbaik[0].ringkasan()}
            if rinci: p['voucher'] = [{'kode': a.kode, 'ringkasan': a.ringkasan(), 'khusus': a.cakupan == AturanVoucher.PRODUK}
                                      for a in aturan if a.berlaku_untuk(p['id'])]
        return produk

    # ---------------- Pembeli ----------------
    BATAS_TEBAK = (('voucher', 20, 'u'), ('voucher-ip', 60, 'ip'))       # (nama, maks gagal per 10 menit, per akun/IP)

    def _kunci_laju(self, u): return [(nama, maks, f'u{u.id}' if per == 'u' else self.ip) for nama, maks, per in self.BATAS_TEBAK]

    def _cari(self, u, kode, kunci=False):
        laju = self.kontainer.laju
        if any(laju.penuh(nama, maks, 600, siapa) for nama, maks, siapa in self._kunci_laju(u)): raise TerlaluBanyak(PESAN_LAJU)
        kode = DataVoucher.normal_kode(kode)
        q = select(Voucher).where(Voucher.kode == kode)
        v = self.sesi.scalar(q.with_for_update() if kunci else q) if DataVoucher.POLA_KODE.match(kode) else None
        if v is None:
            for nama, _, siapa in self._kunci_laju(u): laju.catat(nama, 600, siapa)
            raise ApiError(self.PESAN_TIDAK_ADA)
        return v

    def _hitung(self, u, v, baris):
        """Potongan untuk `baris` milik `u`; lempar VoucherTidakBerlaku bila voucher tidak bisa dipakai."""
        v.aturan.pastikan_berlaku(now_ms())
        dipakai = self.sesi.scalar(select(func.count()).select_from(Pesanan).where(
            Pesanan.user_id == u.id, Pesanan.voucher_id == v.id, Pesanan.status != StatusPesanan.DIBATALKAN))
        if dipakai >= v.maks_per_pengguna:
            raise VoucherTidakBerlaku('Kamu sudah memakai voucher ini.' if v.maks_per_pengguna == 1 else
                                      f'Voucher ini maksimal dipakai {v.maks_per_pengguna} kali per akun.')
        return v.aturan.potongan(baris)

    def cek(self, u, b):
        """Pratinjau di keranjang: hitung potongan untuk isi keranjang saat ini tanpa memakai kuota."""
        baris = [Baris(p.id, p.harga, k.qty) for k, p in self.sesi.execute(
            select(Keranjang, Produk).join(Produk, Produk.id == Keranjang.produk_id).where(Keranjang.user_id == u.id)).all()]
        if not baris: raise ApiError('Keranjang kosong.')
        v = self._cari(u, b.kode)
        diskon, subtotal = self._hitung(u, v, baris), sum(x.subtotal for x in baris)
        return {'kode': v.kode, 'ringkasan': v.aturan.ringkasan(), 'subtotal': subtotal, 'diskon': diskon, 'total': subtotal - diskon}

    def pakai(self, u, kode, baris):
        """Dipanggil checkout (di dalam transaksinya): kunci baris voucher, hitung potongan, lalu pakai satu kuota secara atomik.
        Bila checkout gagal sesudahnya, transaksi di-rollback sehingga kuota ikut kembali. Mengembalikan (voucher, diskon)."""
        v = self._cari(u, kode, kunci=True)
        diskon = self._hitung(u, v, baris)
        if not Voucher.pakai_kuota(self.sesi, v.id): raise VoucherTidakBerlaku(AturanVoucher.PESAN_STATUS['habis'])
        return v, diskon
