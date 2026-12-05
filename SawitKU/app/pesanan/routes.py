"""Blueprint pesanan (sisi customer): checkout, riwayat, batal, konfirmasi terima, dan lacak paket. Prefix: /api."""
from flask import request

from ..blueprint_api import BlueprintApi, ok
from ..schemas import CheckoutIn, TerimaIn, badan
from ..services.keamanan import wajib
from ..services.pesanan import PesananService

pesanan_bp = BlueprintApi('pesanan', __name__)
pelanggan = wajib('customer')


@pesanan_bp.post('/checkout', status_code=201, tags=['Pesanan'], summary='Buat pesanan dari keranjang (harga & stok dihitung server)')
@pelanggan
def checkout(u):
    """Body wajib berisi alamat tujuan (penerima, telepon, alamat, kota, kodePos), metode bayar, dan opsional simpan=true."""
    return ok(PesananService().checkout(u, badan(CheckoutIn)))


@pesanan_bp.get('/pesanan/saya', tags=['Pesanan'])
@pelanggan
def pesanan_saya(u):
    return ok(PesananService().daftar_saya(u))


@pesanan_bp.get('/pesanan/<int:oid>', tags=['Pesanan'])
@pelanggan
def pesanan_detail(u, oid):
    return ok(PesananService().detail(u, oid))


@pesanan_bp.post('/pesanan/<int:oid>/batal', tags=['Pesanan'])
@pelanggan
def batal(u, oid):
    PesananService().batal(u, oid)
    return ok()


@pesanan_bp.post('/pesanan/<int:oid>/terima', tags=['Pesanan'], summary='Konfirmasi barang diterima (foto opsional)')
@pelanggan
def terima(u, oid):
    """Pembeli boleh melampirkan foto barang yang tiba. Tanpa konfirmasi, pesanan selesai otomatis setelah AUTO_TERIMA_JAM."""
    PesananService().terima(u, oid, badan(TerimaIn, wajib=False))
    return ok()


@pesanan_bp.get('/lacak', tags=['Pesanan'], summary='Lacak berdasarkan nomor pesanan atau nomor resi')
@wajib()
def lacak(u):
    """Customer hanya pesanannya sendiri; admin semua."""
    return ok(PesananService().lacak(u, request.args.get('kode')))
