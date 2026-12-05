"""Pembatas laju (jendela geser) di memori proses."""
import threading, time
from collections import deque

from ..errors import TerlaluBanyak

PESAN = 'Terlalu banyak permintaan. Coba lagi beberapa menit lagi.'


class PembatasLaju:
    """Dipakai untuk endpoint publik (daftar, kontak, OTP, chat). Disimpan di memori proses: dengan N worker batas efektifnya N kali lipat,
    tetap cukup untuk menahan spam sederhana. Untuk batas global yang ketat, tambahkan limit_req di Nginx."""
    MAKS_CATATAN = 10_000

    def __init__(self):
        self._catatan, self._kunci = {}, threading.Lock()

    def reset(self):
        with self._kunci: self._catatan.clear()

    def _jendela(self, nama, siapa, detik, sekarang):
        """Deque waktu permintaan `siapa` untuk `nama`, sudah dibersihkan dari catatan di luar jendela. Panggil dengan kunci terpegang."""
        if len(self._catatan) > self.MAKS_CATATAN:       # cegah memori membengkak: buang catatan di luar jendela
            for k in [k for k, d in self._catatan.items() if not d or sekarang - d[-1] > detik]: del self._catatan[k]
        d = self._catatan.setdefault((nama, siapa), deque())
        while d and sekarang - d[0] > detik: d.popleft()
        return d

    def penuh(self, nama, maks, detik, siapa):
        """True bila `siapa` sudah mencapai `maks` dalam `detik` terakhir (tanpa mencatat permintaan baru)."""
        with self._kunci: return len(self._jendela(nama, siapa, detik, time.monotonic())) >= maks

    def catat(self, nama, detik, siapa):
        """Catat satu kejadian tanpa memeriksa batas (mis. hanya percobaan yang GAGAL yang dihitung)."""
        sekarang = time.monotonic()
        with self._kunci: self._jendela(nama, siapa, detik, sekarang).append(sekarang)

    def batasi(self, nama, maks, detik, siapa):
        """Catat satu permintaan `siapa` (IP atau id akun) untuk kategori `nama`; lempar 429 bila melewati `maks` per `detik`."""
        sekarang = time.monotonic()
        with self._kunci:
            d = self._jendela(nama, siapa, detik, sekarang)
            if len(d) >= maks: raise TerlaluBanyak(PESAN)
            d.append(sekarang)
