"""Konteks per-request: sesi database (satu per request, dibuat saat pertama dipakai), token JWT baru bila sesi diperpanjang, IP klien,
pengguna yang sedang masuk, dan penanda bahwa request ini sudah masuk log aktivitas. Disimpan di `flask.g`, jadi otomatis terpisah
antar request dan antar thread. Commit dilakukan saat request sukses, rollback bila ada galat."""
from flask import g

from .kontainer import kontainer


class Konteks:
    def __init__(self, basis):
        self._basis, self._sesi = basis, None
        self.token_baru, self.ip, self.pengguna, self.tercatat = None, '?', None, False

    @property
    def sesi(self):
        if self._sesi is None: self._sesi = self._basis.buka()
        return self._sesi

    def simpan(self):
        """Commit transaksi request ini (bila sesi pernah dibuka)."""
        if self._sesi is not None: self._sesi.commit()

    def batal(self):
        if self._sesi is not None: self._sesi.rollback()

    def tutup(self):
        """Akhir request: transaksi yang menggantung dibatalkan, sesi ditutup."""
        if self._sesi is None: return
        try: self._sesi.rollback()
        finally:
            self._sesi.close()
            self._sesi = None


def mulai_konteks():
    """Dipanggil di awal request (before_request): siapkan konteks baru di `g`."""
    k = g._sk = Konteks(kontainer().basis)
    return k


def konteks():
    """Konteks request aktif (dibuat bila belum ada, mis. di CLI atau skrip yang berjalan dalam `app.app_context()`)."""
    k = g.get('_sk')
    if k is None: k = g._sk = Konteks(kontainer().basis)
    return k

