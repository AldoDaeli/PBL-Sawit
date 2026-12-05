"""Entitas transaksi: pesanan dan item pesanan, termasuk aturan perpindahan statusnya."""
from typing import Optional

from sqlalchemy import BigInteger, Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..config import cfg
from ..util import UrlMedia, baca_json, now_ms
from .akun import Pengguna
from .dasar import ModelDasar, tabel
from .katalog import Produk
from .promo import Voucher


class StatusPesanan:
    """Daftar status sah dan kelompoknya."""
    MENUNGGU_BAYAR, MENUNGGU_VERIFIKASI, DIPROSES = 'menunggu_bayar', 'menunggu_verifikasi', 'diproses'
    DIKIRIM, SELESAI, DIBATALKAN = 'dikirim', 'selesai', 'dibatalkan'
    SEMUA = (MENUNGGU_BAYAR, MENUNGGU_VERIFIKASI, DIPROSES, DIKIRIM, SELESAI, DIBATALKAN)
    TAK_BISA_DIBATALKAN = (DIBATALKAN, DIPROSES, DIKIRIM, SELESAI)
    MIDTRANS_LUNAS = ('settlement', 'capture')          # status transaksi Midtrans yang berarti dana sudah masuk


class Pesanan(ModelDasar):
    __tablename__ = 'pesanan'
    __table_args__ = tabel(
        CheckConstraint('status IN (' + ','.join(f"'{s}'" for s in StatusPesanan.SEMUA) + ')', name='ck_pesanan_status'),
        Index('idx_pesanan_user', 'user_id', 'dibuat'), Index('idx_pesanan_status', 'status', 'batas_bayar'))

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('pengguna.id', ondelete='CASCADE'))
    # total = yang harus dibayar = subtotal - diskon. subtotal NULL pada pesanan lama (sebelum ada voucher) berarti sama dengan total.
    total: Mapped[int] = mapped_column(BigInteger)
    subtotal: Mapped[Optional[int]] = mapped_column(BigInteger)
    diskon: Mapped[int] = mapped_column(BigInteger, default=0)
    # Voucher dihapus admin -> voucher_id jadi NULL, tetapi salinan kodenya tetap ada di riwayat
    voucher_id: Mapped[Optional[int]] = mapped_column(ForeignKey('voucher.id', ondelete='SET NULL', name='fk_pesanan_voucher'))
    voucher_kode: Mapped[Optional[str]] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default=StatusPesanan.MENUNGGU_BAYAR)
    bukti: Mapped[Optional[str]] = mapped_column(String(255))
    alasan: Mapped[str] = mapped_column(String(255), default='')
    # Salinan alamat tujuan saat checkout (tidak berubah walau pembeli mengganti alamat profilnya)
    penerima: Mapped[str] = mapped_column(String(80), default='')
    telepon: Mapped[str] = mapped_column(String(20), default='')
    alamat: Mapped[str] = mapped_column(String(255), default='')
    kota: Mapped[str] = mapped_column(String(60), default='')
    kode_pos: Mapped[str] = mapped_column(String(10), default='')
    dibuat: Mapped[int] = mapped_column(BigInteger, default=now_ms)
    batas_bayar: Mapped[int] = mapped_column(BigInteger)
    # Pembayaran ditolak admin: pesanan kembali 'menunggu_bayar' (bukan dibatalkan) agar bukti bisa diunggah ulang
    ditolak: Mapped[int] = mapped_column(Integer, default=0)
    # Pengiriman & pelacakan
    kurir: Mapped[Optional[str]] = mapped_column(String(30))
    resi: Mapped[Optional[str]] = mapped_column(String(40))
    t_bayar: Mapped[Optional[int]] = mapped_column(BigInteger)
    t_proses: Mapped[Optional[int]] = mapped_column(BigInteger)
    t_kirim: Mapped[Optional[int]] = mapped_column(BigInteger)
    t_selesai: Mapped[Optional[int]] = mapped_column(BigInteger)
    # Midtrans: metode = pilihan pembeli; midtrans_id = order_id unik per tagihan; midtrans_data = JSON tampilan (URL QR / nomor VA);
    # midtrans_status = status terakhir dari Midtrans (hanya bahan verifikasi admin)
    metode: Mapped[Optional[str]] = mapped_column(String(12))
    midtrans_id: Mapped[Optional[str]] = mapped_column(String(50))
    midtrans_status: Mapped[Optional[str]] = mapped_column(String(20))
    midtrans_data: Mapped[Optional[str]] = mapped_column(Text)
    # Konfirmasi terima: admin menandai tiba (t_sampai); pembeli konfirmasi + foto opsional, atau otomatis selesai setelah AUTO_TERIMA_JAM
    t_sampai: Mapped[Optional[int]] = mapped_column(BigInteger)
    foto_terima: Mapped[Optional[str]] = mapped_column(String(255))
    otomatis: Mapped[bool] = mapped_column(Boolean, default=False)

    items: Mapped[list['PesananItem']] = relationship(back_populates='pesanan', order_by='PesananItem.id', cascade='all, delete-orphan',
                                                      passive_deletes=True)
    pembeli: Mapped[Pengguna] = relationship()

    # ---- status ----
    def menunggu_bayar(self): return self.status == StatusPesanan.MENUNGGU_BAYAR
    def menunggu_verifikasi(self): return self.status == StatusPesanan.MENUNGGU_VERIFIKASI
    def diproses(self): return self.status == StatusPesanan.DIPROSES
    def dikirim(self): return self.status == StatusPesanan.DIKIRIM
    def milik(self, user_id): return self.user_id == user_id

    @property
    def data_midtrans(self): return baca_json(self.midtrans_data, {})

    @property
    def batas_terima(self):
        if self.t_sampai and self.dikirim(): return self.t_sampai + cfg['AUTO_TERIMA_JAM'] * 3600000
        return None

    # ---- perpindahan status ----
    def batalkan(self, sesi, alasan):
        """Batalkan pesanan yang belum diproses, kembalikan stok & kuota voucher. Pesanan diproses/dikirim/selesai tidak disentuh. True bila dibatalkan."""
        if self.status in StatusPesanan.TAK_BISA_DIBATALKAN: return False
        for i in self.items:
            if i.produk_id is not None: Produk.kembalikan_stok(sesi, i.produk_id, i.qty)
        if self.voucher_id is not None: Voucher.kembalikan_kuota(sesi, self.voucher_id)    # kuota voucher bisa dipakai orang lain
        self.status, self.alasan = StatusPesanan.DIBATALKAN, alasan[:255]
        return True

    def tandai_lunas(self, sesi):
        """Pembayaran disetujui admin: masuk 'diproses', jumlah terjual produk bertambah. Idempoten (False bila bukan menunggu)."""
        if self.status not in (StatusPesanan.MENUNGGU_BAYAR, StatusPesanan.MENUNGGU_VERIFIKASI): return False
        sekarang = now_ms()
        self.status, self.alasan, self.t_proses = StatusPesanan.DIPROSES, '', sekarang
        self.t_bayar = self.t_bayar or sekarang
        for i in self.items:
            if i.produk_id is not None: Produk.tambah_terjual(sesi, i.produk_id, i.qty)
        return True

    def tolak_pembayaran(self, alasan):
        """Bukti ditolak: kembali 'menunggu_bayar' dengan alasan, batas bayar diperpanjang, bukti lama dibuang."""
        self.status, self.alasan, self.bukti, self.t_bayar = StatusPesanan.MENUNGGU_BAYAR, alasan, None, None
        self.ditolak = (self.ditolak or 0) + 1
        self.batas_bayar = now_ms() + cfg['BATAS_BAYAR_JAM'] * 3600000

    def terima_bukti(self, path):
        self.bukti, self.status, self.alasan, self.t_bayar = path, StatusPesanan.MENUNGGU_VERIFIKASI, '', now_ms()

    def kirim(self, kurir, resi):
        self.status, self.kurir, self.resi, self.t_kirim = StatusPesanan.DIKIRIM, kurir, resi, now_ms()

    def tandai_sampai(self): self.t_sampai = now_ms()

    def selesaikan(self, foto=None):
        self.status, self.t_selesai, self.foto_terima = StatusPesanan.SELESAI, now_ms(), foto

    def catat_status_midtrans(self, status): self.midtrans_status = str(status)[:20]

    # ---- serialisasi ----
    @property
    def tujuan(self):
        if not self.alamat: return None
        return {'penerima': self.penerima, 'telepon': self.telepon, 'alamat': self.alamat, 'kota': self.kota, 'kodePos': self.kode_pos}

    def ke_dict(self):
        return {'id': self.id, 'userId': self.user_id, 'total': self.total, 'subtotal': self.subtotal or self.total, 'diskon': self.diskon or 0,
                'voucher': self.voucher_kode or '', 'status': self.status,
                'bukti': UrlMedia.keluar(self.bukti), 'alasan': self.alasan, 'dibuat': self.dibuat, 'batasBayar': self.batas_bayar,
                'ditolak': self.ditolak or 0, 'kurir': self.kurir or '', 'resi': self.resi or '', 'metode': self.metode or '',
                # Tagihan Midtrans (QR / nomor VA) + status terakhir dari Midtrans; hanya bahan verifikasi, bukan persetujuan
                'midtrans': {'status': self.midtrans_status or '', 'data': self.data_midtrans} if self.midtrans_id else None,
                'fotoTerima': UrlMedia.keluar(self.foto_terima), 'otomatis': bool(self.otomatis), 'batasTerima': self.batas_terima,
                'waktu': {'bayar': self.t_bayar, 'proses': self.t_proses, 'kirim': self.t_kirim, 'sampai': self.t_sampai, 'selesai': self.t_selesai},
                'pengiriman': self.tujuan, 'items': [i.ke_dict() for i in self.items]}


class PesananItem(ModelDasar):
    """Salinan baris belanja saat checkout (nama, gambar, harga), sehingga riwayat tetap utuh walau produk diubah atau dihapus."""
    __tablename__ = 'pesanan_item'
    __table_args__ = tabel(CheckConstraint('qty > 0', name='ck_item_qty'), Index('idx_item_pesanan', 'pesanan_id'))

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pesanan_id: Mapped[int] = mapped_column(ForeignKey('pesanan.id', ondelete='CASCADE'))
    produk_id: Mapped[Optional[int]] = mapped_column(ForeignKey('produk.id', ondelete='SET NULL'))
    nama: Mapped[str] = mapped_column(String(80))
    gambar: Mapped[str] = mapped_column(String(500))
    harga: Mapped[int] = mapped_column(Integer)
    qty: Mapped[int] = mapped_column(Integer)
    pesanan: Mapped[Pesanan] = relationship(back_populates='items')

    @property
    def subtotal(self): return self.harga * self.qty

    def ke_dict(self):
        return {'produkId': self.produk_id, 'nama': self.nama, 'gambar': UrlMedia.keluar(self.gambar), 'harga': self.harga, 'qty': self.qty}
