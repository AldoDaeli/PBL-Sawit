"""Blueprint kontak: formulir kontak untuk tamu. Prefix: /api/kontak."""
from ..blueprint_api import BlueprintApi, ok
from ..schemas import badan
from ..services.katalog import KontakService

kontak_bp = BlueprintApi('kontak', __name__)


@kontak_bp.post('', status_code=201, tags=['Akun'], summary='Formulir kontak (tamu)')
def kontak():
    KontakService().kirim(badan())
    return ok()
