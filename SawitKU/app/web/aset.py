"""Pelayan berkas statis frontend: cache di memori + gzip, ETag/Last-Modified, dan URL berversi."""
import gzip, logging, os, re

from flask import Response, request

from ..config import cfg


class PelayanAset:
    ASET = re.compile(r'\.(js|css|svg|png|jpe?g|webp|ico|woff2?|ttf|otf)$', re.I)
    # Tipe berkas ditetapkan sendiri (bukan dari registri OS, yang di Windows kadang salah untuk .js)
    TIPE = {'.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
            '.webp': 'image/webp', '.ico': 'image/x-icon', '.woff2': 'font/woff2', '.woff': 'font/woff', '.ttf': 'font/ttf', '.otf': 'font/otf'}
    KOMPRES = {'.js', '.css', '.svg', '.ttf', '.otf'}
    _cache = {}      # jalur -> ((mtime_ns, ukuran), isi, isi gzip | None)

    @staticmethod
    def mtime(rel):
        try: return int(os.stat(os.path.join(cfg['FRONTEND_DIR'], rel)).st_mtime)
        except OSError: return 0

    @classmethod
    def url(cls, jalur):
        """Fungsi Jinja `aset()`: URL aset lokal diberi ?v=<waktu ubah> agar bisa di-cache browser selamanya tapi langsung segar saat berkas berubah."""
        return f'{jalur}?v={cls.mtime(jalur.lstrip("/"))}'

    @staticmethod
    def sudah_dibuild():
        return os.path.isfile(os.path.join(cfg['FRONTEND_DIR'], 'shared', 'app.css'))

    @classmethod
    def tailwind_cdn(cls):
        """Tailwind CDN + 'unsafe-eval' HANYA saat DEBUG=1 dan app.css (hasil `npm run css`) belum ada. Di produksi tanpa build, CSP tetap ketat
        (halaman tampil tanpa gaya dan peringatan keras dicatat saat start): gagal aman, bukan diam-diam memakai CSP lemah + skrip pihak ketiga."""
        return bool(cfg['DEBUG']) and not cls.sudah_dibuild()

    @classmethod
    def periksa_build(cls):
        if not cfg['DEBUG'] and not cls.sudah_dibuild():
            logging.getLogger('sawitku').critical('frontend/shared/app.css TIDAK ADA: jalankan `npm run css` (Dockerfile sudah melakukannya). '
                                                  'Tanpa itu halaman tampil tanpa gaya karena CDN Tailwind dimatikan di produksi.')

    @classmethod
    def kirim(cls, jalur, cache_control):
        """Kirim berkas statis: ETag + Last-Modified (balasan 304 otomatis) dan gzip yang di-cache di memori."""
        st = os.stat(jalur)
        kunci, ext = (st.st_mtime_ns, st.st_size), os.path.splitext(jalur)[1].lower()
        c = cls._cache.get(jalur)
        if not c or c[0] != kunci:
            with open(jalur, 'rb') as f: isi = f.read()
            c = cls._cache[jalur] = (kunci, isi, gzip.compress(isi, compresslevel=5, mtime=0) if ext in cls.KOMPRES and len(isi) >= 700 else None)
        pakai_gzip = c[2] is not None and 'gzip' in request.headers.get('Accept-Encoding', '').lower()
        r = Response(c[2] if pakai_gzip else c[1], mimetype=cls.TIPE.get(ext, 'application/octet-stream'))
        r.headers['Cache-Control'] = cache_control
        if c[2] is not None: r.headers['Vary'] = 'Accept-Encoding'
        if pakai_gzip: r.headers['Content-Encoding'] = 'gzip'
        r.set_etag(f'{kunci[0]:x}-{kunci[1]:x}' + ('-gz' if pakai_gzip else ''))
        r.last_modified = st.st_mtime
        return r.make_conditional(request, accept_ranges=False)
