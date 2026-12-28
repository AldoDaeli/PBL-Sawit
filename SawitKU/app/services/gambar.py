"""Validasi & penyimpanan gambar. Semua gambar digambar ulang lewat Pillow: metadata dan muatan tersembunyi terbuang.
Folder: produk (foto produk), bukti (bukti bayar), foto (foto profil), terima (foto barang yang diterima)."""
import base64, io, os, secrets

from PIL import Image, ImageOps
from sqlalchemy import delete, select

from ..errors import ApiError
from ..models import Media, Pengguna, Pesanan, PesananItem, Produk
from ..util import UrlMedia, now_ms
from .dasar import Layanan


MAKS_PIKSEL = 25_000_000
Image.MAX_IMAGE_PIXELS = MAKS_PIKSEL           # tolak "decompression bomb" (diatur sekali saat modul dimuat, bukan tiap objek dibuat)


class PenyimpanGambar(Layanan):
    HEADER = {'data:image/jpeg;base64', 'data:image/png;base64', 'data:image/webp;base64'}

    def simpan_data_url(self, data_url, folder, sisi=1200):
        """Simpan data-URL gambar -> '/media/<folder>/<acak>.jpg' (path relatif yang disimpan di DB)."""
        if not isinstance(data_url, str) or ',' not in data_url: raise ApiError('Gambar tidak valid.')
        head, _, b64 = data_url.partition(',')
        if head.lower() not in self.HEADER: raise ApiError('Hanya file JPG, PNG, atau WEBP.')
        maks = self.cfg['MAKS_MB'] * 1048576
        if len(b64) > maks * 4 // 3 + 8: raise ApiError(f"Ukuran maksimal {self.cfg['MAKS_MB']} MB.")
        try: raw = base64.b64decode(b64, validate=True)
        except ValueError: raise ApiError('Gambar tidak valid.') from None
        if len(raw) > maks: raise ApiError(f"Ukuran maksimal {self.cfg['MAKS_MB']} MB.")
        try:
            im = Image.open(io.BytesIO(raw), formats=('JPEG', 'PNG', 'WEBP'))
            if im.width * im.height > MAKS_PIKSEL: raise ApiError('Dimensi gambar terlalu besar.')
            im.load()
            im = ImageOps.exif_transpose(im)             # hormati orientasi EXIF (foto HP) sebelum metadata dibuang
        except ApiError: raise
        except Exception: raise ApiError('Isi file bukan gambar yang valid.') from None
        if im.mode in ('RGBA', 'LA', 'P'):
            im = im.convert('RGBA')
            bg = Image.new('RGB', im.size, 'white')
            bg.paste(im, mask=im.split()[3])
            im = bg
        else: im = im.convert('RGB')
        im.thumbnail((sisi, sisi))
        nama = secrets.token_hex(16) + '.jpg'
        buf = io.BytesIO()
        im.save(buf, 'JPEG', quality=85, optimize=True)
        # Disimpan di database (bukan disk): tetap ada walau server di-restart/redeploy atau berjalan lebih dari satu instance.
        self.sesi.add(Media(folder=folder, nama=nama, data=buf.getvalue(), dibuat=now_ms()))
        return f'/media/{folder}/{nama}'

    def baca(self, folder, nama):
        """Isi gambar (bytes) dari database; berkas lama di disk (sebelum pindah ke database) tetap terbaca."""
        m = self.sesi.get(Media, (folder, nama))
        if m: return bytes(m.data)
        p = os.path.join(self.cfg['UPLOAD_DIR'], folder, nama)
        if os.path.isfile(p):
            with open(p, 'rb') as f: return f.read()
        return None

    def masih_dipakai(self, path):
        """True bila path masih dirujuk tabel lain (salinan gambar di riwayat pesanan, foto, bukti)."""
        for kolom in (Produk.gambar, PesananItem.gambar, Pengguna.foto, Pesanan.bukti, Pesanan.foto_terima):
            if self.sesi.scalar(select(kolom).where(kolom == path).limit(1)) is not None: return True
        return False

    def hapus(self, path, aman=False):
        """Hapus gambar unggahan. Dengan aman=True, gambar yang masih dirujuk (mis. riwayat pesanan) dibiarkan."""
        if not UrlMedia.sah(path) or (aman and self.masih_dipakai(path)): return
        folder, nama = path[len('/media/'):].split('/')
        self.sesi.execute(delete(Media).where(Media.folder == folder, Media.nama == nama))
        try: os.remove(os.path.join(self.cfg['UPLOAD_DIR'], folder, nama))     # sisa berkas lama di disk (bila ada)
        except OSError: pass

    def selesaikan(self, nilai, folder, saat_ini=None):
        """Untuk foto produk/profil: unggahan baru (data-URL) disimpan; selain itu nilainya harus sama dengan yang sedang tersimpan (`saat_ini`).
        Tanpa aturan ini pengguna bisa menunjuk berkas milik orang lain (foto produk, bukti bayar) lalu memicu penghapusannya lewat hapus()."""
        if not isinstance(nilai, str) or not nilai: raise ApiError('Gambar wajib diisi.')
        if nilai.startswith('data:'): return self.simpan_data_url(nilai, folder)
        base = self.cfg['PUBLIC_BASE_URL']
        rel = nilai[len(base):] if base and nilai.startswith(base + '/media/') else nilai
        if rel == saat_ini: return rel
        raise ApiError('Gambar tidak valid (unggah file JPG, PNG, atau WEBP).')
