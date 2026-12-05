"""Blueprint keranjang belanja (khusus customer). Prefix: /api/keranjang."""
from ..blueprint_api import BlueprintApi, ok
from ..schemas import KeranjangIn, QtyIn, badan
from ..services.katalog import KeranjangService
from ..services.keamanan import wajib

keranjang_bp = BlueprintApi('keranjang', __name__)
pelanggan = wajib('customer')


@keranjang_bp.get('', tags=['Belanja'])
@pelanggan
def keranjang(u):
    return ok(KeranjangService().daftar(u))


@keranjang_bp.post('', status_code=201, tags=['Belanja'])
@pelanggan
def ker_add(u):
    KeranjangService().tambah(u, badan(KeranjangIn))
    return ok()


@keranjang_bp.put('/<int:pid>', tags=['Belanja'])
@pelanggan
def ker_set(u, pid):
    KeranjangService().ubah(u, pid, badan(QtyIn))
    return ok()


@keranjang_bp.delete('/<int:pid>', tags=['Belanja'])
@pelanggan
def ker_hapus(u, pid):
    KeranjangService().hapus(u, pid)
    return ok()
