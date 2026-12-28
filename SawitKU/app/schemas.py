"""Bentuk body request. Flask tidak memvalidasi body otomatis, jadi `badan()` membaca JSON, memastikannya objek, lalu membungkusnya
dalam kelas `Isi` agar kolom bisa diakses sebagai atribut (`b.username`). Kolom yang tidak dikirim bernilai None,
kolom tambahan dari klien diterima lalu diabaikan. Validasi isi dan pesan galat berbahasa Indonesia dikerjakan oleh
app/validator.py dan layanan, sehingga pesan ke pengguna tetap seragam."""
from flask import request

from .config import cfg
from .errors import ApiError

PESAN_BODY = 'Format data tidak valid.'


class Isi:
    def __init__(self, d): self._d = d

    def __getattr__(self, nama):
        if nama.startswith('_'): raise AttributeError(nama)
        return self._d.get(nama)

    def data(self):
        """Salinan isi body sebagai dict biasa (kolom tambahan ikut)."""
        return dict(self._d)

    def ada(self, kunci):
        """Apakah klien mengirim kolom ini (walau nilainya kosong)."""
        return kunci in self._d


def badan(wajib=True):
    """Baca body JSON request sebagai `Isi`. Body kosong / bukan JSON / bukan objek -> 400 (bila `wajib`); body kosong atau `null` -> None bila tidak wajib."""
    mentah = request.get_data(cache=True)              # Content-Length melewati MAX_CONTENT_LENGTH -> 413 oleh Werkzeug
    batas = cfg['MAKS_BODY_MB'] * 1048576
    # Body chunked (tanpa Content-Length) dipotong DIAM-DIAM oleh Werkzeug tepat di batas, bukan ditolak: panjang >= batas berarti terpotong.
    if len(mentah) > batas or (request.content_length is None and len(mentah) >= (request.max_content_length or batas + 1)):
        raise ApiError('Ukuran data terlalu besar.', 413)
    mentah = mentah.strip()
    if not mentah or mentah == b'null':
        if wajib: raise ApiError(PESAN_BODY)
        return None
    d = request.get_json(force=True, silent=True)
    if not isinstance(d, dict): raise ApiError(PESAN_BODY)
    return Isi(d)
