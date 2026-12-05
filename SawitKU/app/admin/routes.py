"""Blueprint admin: produk, voucher, pengguna, ulasan, kontak, log audit, pesanan, dan chat sisi admin. Prefix: /api/admin (semua khusus admin)."""
from flask import request

from ..blueprint_api import BlueprintApi, ok
from ..schemas import ChatIn, KirimIn, ProdukIn, TeksIn, VerifikasiIn, VoucherIn, badan
from ..services.admin import AdminProdukService, AdminService
from ..services.chat import ChatService
from ..services.keamanan import wajib
from ..services.pembayaran import PembayaranService
from ..services.pesanan import PesananService
from ..services.voucher import VoucherService

admin_bp = BlueprintApi('admin', __name__)
admin_saja = wajib('admin')


# ---------------- Produk ----------------
@admin_bp.post('/produk', status_code=201, tags=['Admin'])
@admin_saja
def produk_buat(adm):
    return ok(AdminProdukService().buat(adm, badan(ProdukIn)))


@admin_bp.put('/produk/<int:pid>', tags=['Admin'])
@admin_saja
def produk_ubah(adm, pid):
    return ok(AdminProdukService().ubah(adm, pid, badan(ProdukIn)))


@admin_bp.delete('/produk/<int:pid>', tags=['Admin'])
@admin_saja
def produk_hapus(adm, pid):
    AdminProdukService().hapus(adm, pid)
    return ok()


# ---------------- Voucher ----------------
@admin_bp.get('/voucher', tags=['Admin'], summary='Semua voucher beserta status dan pemakaiannya')
@admin_saja
def voucher_all(_):
    return ok(VoucherService().daftar_admin())


@admin_bp.post('/voucher', status_code=201, tags=['Admin'], summary='Buat voucher (persen/nominal, semua barang/satu produk)')
@admin_saja
def voucher_buat(adm):
    return ok(VoucherService().buat(adm, badan(VoucherIn)))


@admin_bp.put('/voucher/<int:vid>', tags=['Admin'])
@admin_saja
def voucher_ubah(adm, vid):
    return ok(VoucherService().ubah(adm, vid, badan(VoucherIn)))


@admin_bp.post('/voucher/<int:vid>/toggle', tags=['Admin'], summary='Aktifkan / nonaktifkan voucher')
@admin_saja
def voucher_toggle(adm, vid):
    return ok(VoucherService().toggle(adm, vid))


@admin_bp.delete('/voucher/<int:vid>', tags=['Admin'])
@admin_saja
def voucher_hapus(adm, vid):
    """Riwayat pesanan tetap menyimpan kode dan nominal diskon voucher yang dihapus."""
    VoucherService().hapus(adm, vid)
    return ok()


# ---------------- Pengguna, ulasan, kontak, log ----------------
@admin_bp.get('/pengguna', tags=['Admin'])
@admin_saja
def pengguna_all(_):
    return ok(AdminService().pengguna())


@admin_bp.post('/pengguna/<int:uid>/toggle', tags=['Admin'])
@admin_saja
def pengguna_toggle(adm, uid):
    return ok(AdminService().toggle_pengguna(adm, uid))


@admin_bp.get('/ulasan', tags=['Admin'])
@admin_saja
def ulasan_all(_):
    return ok(AdminService().ulasan())


@admin_bp.post('/ulasan/<int:rid>/balas', tags=['Admin'])
@admin_saja
def ulasan_balas(adm, rid):
    """Balasan pertama admin disimpan di ulasan; setelah pelanggan membalas, balasan berikutnya menjadi percakapan lanjutan."""
    AdminService().balas_ulasan(adm, rid, badan(TeksIn))
    return ok()


@admin_bp.get('/kontak', tags=['Admin'])
@admin_saja
def pesan_kontak(_):
    return ok(AdminService().kontak())


@admin_bp.get('/log', tags=['Admin'], summary='Log audit seluruh aktivitas')
@admin_saja
def log_audit(_):
    """Filter (opsional): aksi, kategori, peran, q, dari, sampai, hal, per (maks 200). Terbaru dulu."""
    return ok(AdminService().log(request.args))


# ---------------- Pesanan & pembayaran ----------------
@admin_bp.get('/pesanan', tags=['Admin'])
@admin_saja
def admin_pesanan(_):
    return ok(PesananService().semua())


@admin_bp.post('/pesanan/<int:oid>/verifikasi', tags=['Admin'], summary='Setujui / tolak bukti pembayaran')
@admin_saja
def verifikasi(adm, oid):
    PesananService().verifikasi(adm, oid, badan(VerifikasiIn))
    return ok()


@admin_bp.post('/pesanan/<int:oid>/kirim', tags=['Admin'], summary='Tandai dikirim (kurir + resi)')
@admin_saja
def kirim_pesanan(adm, oid):
    PesananService().kirim(adm, oid, badan(KirimIn))
    return ok()


@admin_bp.post('/pesanan/<int:oid>/sampai', tags=['Admin'], summary='Tandai barang sudah tiba/diantar ke pembeli')
@admin_saja
def tandai_sampai(adm, oid):
    """Memulai hitung mundur AUTO_TERIMA_JAM: tanpa konfirmasi pembeli, pesanan selesai otomatis."""
    PesananService().tandai_sampai(adm, oid)
    return ok()


@admin_bp.post('/pesanan/<int:oid>/midtrans/cek', tags=['Admin'], summary='Admin: cek status pembayaran ke Midtrans')
@admin_saja
def admin_cek(adm, oid):
    return ok(PembayaranService().admin_cek(adm, oid))


# ---------------- Chat ----------------
@admin_bp.get('/chat', tags=['Chat'])
@admin_saja
def admin_chat_daftar(_):
    return ok(ChatService().daftar_admin())


@admin_bp.get('/chat/belum', tags=['Chat'])
@admin_saja
def admin_chat_belum(_):
    return ok(ChatService().belum_admin())


@admin_bp.get('/chat/<int:uid>', tags=['Chat'])
@admin_saja
def admin_chat_baca(_, uid):
    return ok(ChatService().baca_admin(uid, request.args))


@admin_bp.post('/chat/<int:uid>', status_code=201, tags=['Chat'])
@admin_saja
def admin_chat_balas(adm, uid):
    return ok(ChatService().balas_admin(adm, uid, badan(ChatIn)))
