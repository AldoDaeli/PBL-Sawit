"""Blueprint voucher (sisi pembeli): daftar voucher publik dan pratinjau voucher untuk isi keranjang. Prefix: /api/voucher.
Pengelolaan voucher ada di blueprint admin (/api/admin/voucher)."""
from ..blueprint_api import BlueprintApi, ok
from ..schemas import KodeVoucherIn, badan
from ..services.keamanan import wajib
from ..services.voucher import VoucherService

voucher_bp = BlueprintApi('voucher', __name__)


@voucher_bp.get('', tags=['Voucher'], summary='Voucher publik yang sedang berlaku')
def voucher_publik():
    return ok(VoucherService().publik())


@voucher_bp.post('/cek', tags=['Voucher'], summary='Pratinjau potongan voucher untuk isi keranjang (kuota belum dipakai)')
@wajib('customer')
def voucher_cek(u):
    return ok(VoucherService().cek(u, badan(KodeVoucherIn)))
