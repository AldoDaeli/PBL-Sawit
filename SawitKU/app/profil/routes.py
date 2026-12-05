"""Blueprint profil: ubah profil dan ganti email dengan OTP. Prefix: /api/profil."""
from ..blueprint_api import BlueprintApi, ok
from ..schemas import EmailMintaIn, KodeSajaIn, ProfilIn, badan
from ..services.akun import ProfilService
from ..services.keamanan import wajib

profil_bp = BlueprintApi('profil', __name__)


@profil_bp.put('', tags=['Akun'])
@wajib()
def profil(u):
    return ok(ProfilService().ubah(u, badan(ProfilIn)))


@profil_bp.post('/email/minta', tags=['Akun'], summary='Ganti email langkah 1: password + email baru, kode OTP dikirim')
@wajib()
def email_minta(u):
    """Email lama tetap berlaku sampai kode benar."""
    return ok(ProfilService().email_minta(u, badan(EmailMintaIn)))


@profil_bp.post('/email/verifikasi', tags=['Akun'], summary='Ganti email langkah 2: kode OTP')
@wajib()
def email_verifikasi(u):
    """Kode benar -> email akun diganti, email lama diberi pemberitahuan."""
    return ok(ProfilService().email_verifikasi(u, badan(KodeSajaIn)))
