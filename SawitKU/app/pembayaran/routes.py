"""Blueprint pembayaran: tagihan Midtrans (QRIS / VA), unggah bukti bayar, dan webhook. Prefix: /api."""
from ..blueprint_api import BlueprintApi, ok
from ..schemas import BuktiIn, Isi, MetodeIn, badan
from ..services.keamanan import wajib
from ..services.pembayaran import PembayaranService

pembayaran_bp = BlueprintApi('pembayaran', __name__)
pelanggan = wajib('customer')


@pembayaran_bp.get('/pembayaran/metode', tags=['Pembayaran'], summary='Daftar metode pembayaran Midtrans')
def metode_pembayaran():
    return ok(PembayaranService().metode())


@pembayaran_bp.post('/pesanan/<int:oid>/pembayaran', tags=['Pembayaran'], summary='Buat (atau ambil) tagihan Midtrans: QR atau nomor VA')
@pelanggan
def buat_pembayaran(u, oid):
    """Tanpa `metode`: memakai pilihan saat checkout. Metode berbeda -> tagihan lama dibatalkan dan dibuat yang baru."""
    return ok(PembayaranService().buat(u, oid, badan(MetodeIn)))


@pembayaran_bp.post('/pesanan/<int:oid>/pembayaran/cek', tags=['Pembayaran'], summary='Sinkronkan status tagihan dari Midtrans')
@pelanggan
def cek_pembayaran(u, oid):
    return ok(PembayaranService().cek(u, oid))


@pembayaran_bp.post('/pesanan/<int:oid>/bukti', tags=['Pembayaran'], summary='Unggah bukti bayar (wajib) untuk diperiksa admin')
@pelanggan
def unggah_bukti(u, oid):
    """Juga dipakai unggah ULANG setelah bukti ditolak (status kembali 'menunggu_bayar')."""
    PembayaranService().unggah_bukti(u, oid, badan(BuktiIn))
    return ok()


@pembayaran_bp.post('/midtrans/notifikasi', tags=['Pembayaran'], summary='Webhook Midtrans (wajib tanda tangan sah)')
def notifikasi():
    PembayaranService().notifikasi(badan(Isi).data())
    return ok()
