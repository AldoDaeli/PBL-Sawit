"""SawitKu: REST API Flask + frontend statis dalam satu aplikasi. `create_app()` menyusun semuanya (application factory).

Semua impor berat (Flask, SQLAlchemy, blueprint) ada DI DALAM create_app, sehingga modul murni seperti app.diskon, app.validator,
dan app.util bisa diimpor (dan diuji) tanpa memuat lapisan web maupun database."""
import logging


def create_app(overrides=None):
    from flask import Flask

    from . import config
    from .kontainer import Kontainer
    from .middleware import IpProxy, PenangananRequest

    cfg = config.muat(overrides)
    app = Flask('sawitku', static_folder=None)          # aset statis dilayani blueprint web, bukan rute /static bawaan Flask
    app.json.sort_keys = False                          # urutan kolom JSON sama dengan yang disusun serializer
    app.json.ensure_ascii = False
    app.url_map.strict_slashes = False
    app.config['MAX_CONTENT_LENGTH'] = cfg['MAKS_BODY_MB'] * 1048576
    app.wsgi_app = IpProxy(app.wsgi_app)                # IP klien asli di belakang proxy (PROXY_HOPS)
    app.extensions['sawitku'] = Kontainer(cfg)          # database, email, Midtrans, pembatas laju (per aplikasi)

    # Blueprint: dibuat di app/<modul>/routes.py, didaftarkan di sini beserta url_prefix-nya
    from .admin.routes import admin_bp
    from .auth.routes import auth_bp
    from .chat.routes import chat_bp
    from .favorit.routes import favorit_bp
    from .katalog.routes import katalog_bp
    from .keranjang.routes import keranjang_bp
    from .kontak.routes import kontak_bp
    from .pembayaran.routes import pembayaran_bp
    from .pesanan.routes import pesanan_bp
    from .profil.routes import profil_bp
    from .sistem.routes import sistem_bp
    from .ulasan.routes import ulasan_bp
    from .voucher.routes import voucher_bp
    from .web.routes import web_bp

    app.register_blueprint(sistem_bp, url_prefix='/api')
    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(profil_bp, url_prefix='/api/profil')
    app.register_blueprint(katalog_bp, url_prefix='/api')
    app.register_blueprint(kontak_bp, url_prefix='/api/kontak')
    app.register_blueprint(favorit_bp, url_prefix='/api/favorit')
    app.register_blueprint(keranjang_bp, url_prefix='/api/keranjang')
    app.register_blueprint(voucher_bp, url_prefix='/api/voucher')
    app.register_blueprint(ulasan_bp, url_prefix='/api/ulasan')
    app.register_blueprint(pesanan_bp, url_prefix='/api')
    app.register_blueprint(pembayaran_bp, url_prefix='/api')
    app.register_blueprint(chat_bp, url_prefix='/api/chat')
    app.register_blueprint(admin_bp, url_prefix='/api/admin')
    app.register_blueprint(web_bp)                      # terakhir: catch-all frontend tidak menelan /api

    PenangananRequest().pasang(app)                     # hook request, CORS, gzip, penangan galat JSON

    logging.basicConfig(level=logging.INFO)
    from .services.audit import JejakAudit
    from .web.aset import PelayanAset
    PelayanAset.periksa_build()                         # peringatan keras bila `npm run css` terlewat di produksi
    JejakAudit.siapkan(cfg)                             # berkas logs/aktivitas.log (masuk/keluar)
    return app
