"""Kelas induk semua layanan."""
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..config import cfg
from ..errors import Konflik, TidakDitemukan
from ..kontainer import kontainer
from ..konteks import konteks
from .audit import JejakAudit


class Layanan:
    """Induk layanan: memegang konteks request (sesi DB, pengguna, IP) dan jalan pintas ke kontainer, konfigurasi, dan jejak audit."""

    def __init__(self, k=None):
        self.k = k or konteks()
        self._audit = None

    @property
    def sesi(self): return self.k.sesi

    @property
    def cfg(self): return cfg

    @property
    def kontainer(self): return kontainer()

    @property
    def ip(self): return self.k.ip[:60]

    @property
    def audit(self):
        if self._audit is None: self._audit = JejakAudit(self.k)
        return self._audit

    def lain(self, kelas):
        """Layanan lain yang berbagi konteks request yang sama."""
        return kelas(self.k)

    def batasi_laju(self, nama, maks, detik, siapa=None):
        """Batasi laju per IP (atau per `siapa`, mis. id akun). Lempar 429 bila terlampaui."""
        self.kontainer.laju.batasi(nama, maks, detik, siapa or self.ip)

    def ambil(self, model, kunci, pesan):
        """Entitas dengan primary key `kunci`, atau 404 dengan `pesan`."""
        entitas = self.sesi.get(model, kunci)
        if entitas is None: raise TidakDitemukan(pesan)
        return entitas

    def _flush_unik(self, pesan):
        """Flush; pelanggaran kunci unik (dua request bersamaan, mis. klik ganda) menjadi 409 berpesan jelas, bukan 500."""
        try: self.sesi.flush()
        except IntegrityError: raise Konflik(pesan) from None

    def kunci_baris(self, model, *syarat, pesan=None):
        """Baris pertama yang cocok, dikunci untuk diubah (SELECT ... FOR UPDATE). Tidak ada: 404 dengan `pesan`, atau None bila tanpa `pesan`."""
        entitas = self.sesi.scalar(select(model).where(*syarat).with_for_update().execution_options(populate_existing=True))     # isi terbaru, bukan salinan lama di sesi
        if entitas is None and pesan: raise TidakDitemukan(pesan)
        return entitas
