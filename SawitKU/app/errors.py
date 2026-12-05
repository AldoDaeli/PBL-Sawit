"""Hierarki galat aplikasi. Pesan `ApiError` aman ditampilkan ke pengguna; `status` menjadi kode HTTP responsnya."""


class ApiError(Exception):
    """Galat umum (HTTP 400 bila tidak ditentukan). Subkelas menetapkan status bawaan masing-masing."""
    status_bawaan = 400

    def __init__(self, pesan, status=None):
        super().__init__(pesan)
        self.pesan, self.status = pesan, status or self.status_bawaan


class TidakTerautentikasi(ApiError): status_bawaan = 401
class Terlarang(ApiError): status_bawaan = 403
class TidakDitemukan(ApiError): status_bawaan = 404
class Konflik(ApiError): status_bawaan = 409
class TerlaluBanyak(ApiError): status_bawaan = 429
class GerbangBermasalah(ApiError): status_bawaan = 502
class LayananTakTersedia(ApiError): status_bawaan = 503
