"""Blueprint sistem: cek kesehatan dan dokumentasi API. Prefix: /api."""
from flask import Response, abort, jsonify
from sqlalchemy import select

from ..blueprint_api import BlueprintApi, ok
from ..config import cfg
from ..kontainer import kontainer
from ..konteks import konteks
from .dokumentasi import DokumentasiApi

sistem_bp = BlueprintApi('sistem', __name__)


def _dokumentasi():
    if not cfg['API_DOCS']: abort(404)           # daftar endpoint (termasuk admin) tidak dibuka di produksi
    return DokumentasiApi(kontainer().endpoint)


@sistem_bp.get('/kesehatan', tags=['Sistem'])
def kesehatan():
    konteks().sesi.execute(select(1))
    return ok({'status': 'ok'})


@sistem_bp.get('/docs', tags=['Sistem'], summary='Dokumentasi API (HTML)')
def docs():
    return Response(_dokumentasi().halaman(), mimetype='text/html')


@sistem_bp.get('/openapi.json', tags=['Sistem'], summary='Skema OpenAPI 3')
def openapi():
    return jsonify(_dokumentasi().openapi())
