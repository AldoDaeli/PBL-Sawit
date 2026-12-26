"""Blueprint web: halaman HTML (Jinja2), aset statis frontend, dan gambar unggahan (/media). Satu origin dengan API: tanpa CORS, CSP 'self' berlaku.

Blueprint ini memiliki folder `templates/` sendiri (`app/web/templates`); aset statis frontend dilayani `PelayanAset` karena butuh cache + gzip."""
import os, re, time

from flask import Blueprint, Response, abort, redirect, render_template, request

from ..konteks import konteks
from ..config import JENIS_KONTAK, KATEGORI, RENTANG_HARGA, cfg
from ..services.gambar import PenyimpanGambar
from ..util import UrlMedia
from .aset import PelayanAset

web_bp = Blueprint('web', __name__, template_folder='templates')

# folder halaman -> URL pendek
HALAMAN = {'landing': '/', 'login': '/masuk', 'register': '/daftar', 'lupa': '/lupa-password', 'customer': '/dashboard', 'admin': '/admin'}
FOLDER_MEDIA = ('produk', 'bukti', 'foto', 'terima')


def _img_host():
    """Sumber gambar eksternal yang diizinkan CSP: host gambar produk + Midtrans (QRIS). Selain itu hanya 'self', data:, blob:."""
    hosts = [*cfg['GAMBAR_HOST_BOLEH'], 'api.midtrans.com', 'api.sandbox.midtrans.com']
    return ' '.join('https://' + h for h in dict.fromkeys(hosts))


def halaman(nama):
    """Render templates/<nama>.html. Data server (kategori, filter harga, tahun, ...) disisipkan di sini; interaksi tetap di JS."""
    return Response(render_template(nama + '.html', kategori=KATEGORI, rentang_harga=RENTANG_HARGA, jenis_kontak=JENIS_KONTAK,
                                    tahun=time.localtime().tm_year, tailwind_cdn=PelayanAset.tailwind_cdn(), img_host=_img_host()),
                    mimetype='text/html', headers={'Cache-Control': 'no-cache'})


@web_bp.record_once
def _pasang_jinja(state):
    state.app.jinja_env.globals['aset'] = PelayanAset.url


@web_bp.get('/media/<folder>/<nama>')
def media(folder, nama):
    if folder not in FOLDER_MEDIA or not re.fullmatch(r'[0-9a-f]{32}\.jpg', nama): abort(404)
    if folder in UrlMedia.PRIVAT and not UrlMedia.tanda_sah(f'/media/{folder}/{nama}', request.args.get('e'), request.args.get('s')): abort(404)
    data = PenyimpanGambar(konteks()).baca(folder, nama)      # gambar ada di tabel media; sesi ditutup di teardown_request
    if data is None: abort(404)
    # Nama berkas = 128-bit acak dan tiap unggahan baru berganti nama -> isinya tidak pernah berubah: aman di-cache 1 tahun.
    # Bukti bayar & foto terima bersifat privat: jangan di-cache bersama.
    cache = 'private, no-store' if folder in UrlMedia.PRIVAT else 'public, max-age=31536000, immutable'
    r = Response(data, mimetype='image/jpeg', headers={'Cache-Control': cache, 'Content-Security-Policy': "default-src 'none'"})
    if folder not in UrlMedia.PRIVAT: r.set_etag(nama[:-4])
    return r.make_conditional(request, accept_ranges=False)


@web_bp.get('/favicon.ico')
def favicon(): return redirect('/shared/favicon.ico', 301)


def _halaman_statis(folder):
    return lambda: halaman(folder)


for _folder, _url in HALAMAN.items():
    # strict_slashes=False: '/masuk' dan '/masuk/' sama-sama dilayani (tanpa pengalihan)
    web_bp.add_url_rule(_url, 'halaman_' + _folder, _halaman_statis(_folder), methods=['GET'], strict_slashes=False)


@web_bp.get('/produk', strict_slashes=False)
def daftar_produk(): return redirect('/#katalog', 307)


@web_bp.get('/produk/<pid>')
def halaman_produk(pid):
    if pid == 'index.html':                                        # alamat lama: /produk/index.html?id=5
        i = request.args.get('id', '')
        return redirect(f'/produk/{i}' if i.isdigit() else '/produk', 301)
    if not pid.isdigit(): return frontend('produk/' + pid)         # /produk/script.js, style.css
    return halaman('produk')


@web_bp.get('/bayar/<oid>')
def halaman_bayar(oid):
    if not oid.isdigit(): return frontend('bayar/' + oid)          # /bayar/script.js, style.css
    return halaman('bayar')


@web_bp.get('/<path:p>')
def frontend(p):
    if p.split('/')[0] in ('api', 'media'): abort(404)
    # Alamat lama (/login/index.html, /landing/, ...) dialihkan permanen ke URL pendek
    bagian = [x for x in p.split('/') if x]
    if bagian and bagian[0] in HALAMAN and (len(bagian) == 1 or (len(bagian) == 2 and bagian[1] == 'index.html')):
        qs = request.query_string.decode('latin-1')
        return redirect(HALAMAN[bagian[0]] + ('?' + qs if qs else ''), 301)
    if not PelayanAset.ASET.search(p): abort(404)                  # HTML hanya lewat URL pendek di atas
    akar = os.path.realpath(cfg['FRONTEND_DIR'])
    aman = os.path.realpath(os.path.join(akar, p))                 # tolak path absolut / '..' / symlink keluar folder
    if os.path.commonpath([akar, aman]) != akar or not os.path.isfile(aman): abort(404)
    # URL berversi (?v=...) tidak pernah berubah isinya -> cache 1 tahun; tanpa versi -> selalu cek ulang
    return PelayanAset.kirim(aman, 'public, max-age=31536000, immutable' if request.args.get('v') else 'no-cache')
