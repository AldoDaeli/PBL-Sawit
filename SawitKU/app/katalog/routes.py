"""Blueprint katalog: kategori, daftar produk, detail produk, dan ulasan produk (baca). Prefix: /api."""
from ..blueprint_api import BlueprintApi, ok
from ..services.katalog import KatalogService

katalog_bp = BlueprintApi('katalog', __name__)


@katalog_bp.get('/kategori', tags=['Katalog'])
def kategori():
    return ok(KatalogService().kategori())


@katalog_bp.get('/produk', tags=['Katalog'])
def produk_list():
    return ok(KatalogService().daftar())


@katalog_bp.get('/produk/<int:pid>', tags=['Katalog'])
def produk_detail(pid):
    return ok(KatalogService().detail(pid))


@katalog_bp.get('/produk/<int:pid>/ulasan', tags=['Katalog'])
def produk_ulasan(pid):
    return ok(KatalogService().ulasan_produk(pid))
