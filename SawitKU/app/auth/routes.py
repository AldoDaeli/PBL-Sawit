"""Blueprint auth: masuk, keluar, pendaftaran (OTP), dan lupa password. Prefix: /api/auth."""
from ..blueprint_api import BlueprintApi, ok
from ..schemas import DaftarIn, EmailIn, KodeIn, LupaResetIn, MasukIn, badan
from ..services.akun import AuthService
from ..services.keamanan import wajib
from flask import request

auth_bp = BlueprintApi('auth', __name__)


@auth_bp.post('/masuk', tags=['Akun'], summary='Masuk, mengembalikan JWT')
def masuk():
    return ok(AuthService().masuk(badan(MasukIn)))


@auth_bp.post('/keluar', tags=['Akun'], summary='Keluar: mencabut JWT di server')
@wajib()
def keluar(u):
    AuthService().keluar(u, request)
    return ok()


@auth_bp.get('/saya', tags=['Akun'], summary='Data akun dari JWT')
@wajib()
def saya(u):
    return ok(u.ke_dict())


@auth_bp.post('/lupa', tags=['Akun'], summary='Lupa password: kirim kode OTP ke email')
def lupa_password():
    """Langkah 1 reset password. Respons SELALU sama (email terdaftar atau tidak)."""
    return ok(AuthService().lupa(badan(EmailIn)))


@auth_bp.post('/lupa/reset', tags=['Akun'], summary='Lupa password: kode OTP + password baru')
def lupa_reset():
    """Langkah 2: berhasil -> password diganti, semua sesi lama dikeluarkan, blokir login dibuka."""
    AuthService().reset_password(badan(LupaResetIn))
    return ok()


@auth_bp.post('/daftar', tags=['Akun'], summary='Daftar langkah 1: kirim kode OTP ke email')
def daftar():
    """Validasi data, simpan sebagai pendaftaran tertunda, kirim kode OTP ke email. Akun BELUM dibuat."""
    return ok(AuthService().daftar(badan(DaftarIn)))


@auth_bp.post('/daftar/verifikasi', status_code=201, tags=['Akun'], summary='Daftar langkah 2: cocokkan kode OTP, akun dibuat')
def daftar_verifikasi():
    AuthService().verifikasi_daftar(badan(KodeIn))
    return ok()


@auth_bp.post('/daftar/kirim-ulang', tags=['Akun'], summary='Kirim ulang kode OTP pendaftaran')
def daftar_kirim_ulang():
    """Kode lama tidak berlaku lagi. Dibatasi jeda antar kirim dan jumlah kirim per pendaftaran."""
    return ok(AuthService().kirim_ulang(badan(EmailIn)))
