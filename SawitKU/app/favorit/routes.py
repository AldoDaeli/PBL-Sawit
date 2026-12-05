"""Blueprint favorit: daftar dan tombol suka produk. Prefix: /api/favorit."""
from ..blueprint_api import BlueprintApi, ok
from ..services.katalog import FavoritService
from ..services.keamanan import wajib

favorit_bp = BlueprintApi('favorit', __name__)


@favorit_bp.get('', tags=['Belanja'])
@wajib()
def favorit(u):
    return ok(FavoritService().daftar(u))


@favorit_bp.post('/<int:pid>/toggle', tags=['Belanja'])
@wajib('customer')
def fav_toggle(u, pid):
    return ok(FavoritService().toggle(u, pid))
