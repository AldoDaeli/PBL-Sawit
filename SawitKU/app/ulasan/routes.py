"""Blueprint ulasan (sisi customer): kirim ulasan, balas admin, cek sudah mengulas. Prefix: /api/ulasan."""
from ..blueprint_api import BlueprintApi, ok
from ..schemas import badan
from ..services.katalog import UlasanService
from ..services.keamanan import wajib

ulasan_bp = BlueprintApi('ulasan', __name__)


@ulasan_bp.post('', status_code=201, tags=['Ulasan'], summary='Kirim ulasan (rating 1–5) untuk barang yang sudah diterima')
@wajib('customer')
def kirim_ulasan(u):
    UlasanService().kirim(u, badan())
    return ok()


@ulasan_bp.post('/<int:rid>/balas', status_code=201, tags=['Ulasan'])
@wajib('customer')
def balas_ulasan(u, rid):
    """Pemilik ulasan membalas komentar admin (bergantian; maks 5 balasan pelanggan per ulasan)."""
    UlasanService().balas(u, rid, badan())
    return ok()


@ulasan_bp.get('/sudah', tags=['Ulasan'], summary='Id produk yang sudah saya ulas')
@wajib('customer')
def sudah_ulas(u):
    return ok(UlasanService().sudah(u.id))
