"""Kelas dasar blueprint REST SawitKu.

`BlueprintApi` adalah `flask.Blueprint` biasa dengan dua tambahan:
  1. tiap endpoint otomatis dibungkus transaksi database (commit bila sukses, rollback bila galat);
  2. opsi tambahan pada dekorator rute (`@bp.post('/x', status_code=201, tags=['Akun'], summary='...')`) dibaca di sini lalu dipakai untuk
     status respons dan halaman dokumentasi `/api/docs`; Flask sendiri tidak melihatnya.
Prefix URL diberikan saat blueprint didaftarkan: `app.register_blueprint(auth_bp, url_prefix='/api/auth')`."""
from functools import wraps

from flask import Blueprint, request

from .konteks import konteks
from .services.audit import JejakAudit


def transaksi(fn):
    """Satu endpoint = satu transaksi: commit bila sukses, rollback bila ada galat (ApiError atau lainnya).
    Commit terjadi SEBELUM respons dikirim, jadi permintaan berikutnya dari klien selalu melihat hasilnya."""
    @wraps(fn)
    def bungkus(*a, **k):
        kk = konteks()
        try: hasil = fn(*a, **k)
        except BaseException:
            kk.batal()
            raise
        if request.method != 'GET' and not kk.tercatat:       # jaring pengaman log aktivitas
            JejakAudit(kk).catat_umum()
        kk.simpan()
        return hasil
    return bungkus


def ok(data=None):
    return {'data': data}


class BlueprintApi(Blueprint):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._metadata = []

    def add_url_rule(self, rule, endpoint=None, view_func=None, **opsi):
        if view_func is not None:
            status, ringkas, tags = opsi.pop('status_code', 200), opsi.pop('summary', None), opsi.pop('tags', None)
            self._metadata.append({'rule': rule, 'metode': sorted(m for m in opsi.get('methods', ['GET']) if m not in ('HEAD', 'OPTIONS')),
                                   'ringkas': ringkas or (view_func.__doc__ or '').strip().split('\n')[0], 'tag': (tags or ['Lainnya'])[0],
                                   'akses': getattr(view_func, 'peran', None) or 'publik', 'status': status})
            asli = view_func

            @wraps(asli)
            def beri_status(*a, **k):
                hasil = asli(*a, **k)
                return (hasil, status) if status != 200 else hasil
            view_func = transaksi(beri_status)
        return super().add_url_rule(rule, endpoint, view_func, **opsi)

    def register(self, app, options):
        """Saat didaftarkan: catat metadata endpoint (dengan prefix sebenarnya) ke kontainer aplikasi untuk /api/docs."""
        prefix = options.get('url_prefix') or self.url_prefix or ''
        for m in self._metadata:
            app.extensions['sawitku'].endpoint.append({**m, 'path': (prefix + m['rule']).rstrip('/') or '/'})
        super().register(app, options)
