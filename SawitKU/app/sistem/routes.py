"""Blueprint sistem: cek kesehatan dan dokumentasi API. Prefix: /api."""
from flask import Response, jsonify
from sqlalchemy import select

from ..blueprint_api import BlueprintApi, ok
from ..kontainer import kontainer
from ..konteks import konteks
from .dokumentasi import DokumentasiApi

sistem_bp = BlueprintApi('sistem', __name__)


@sistem_bp.get('/kesehatan', tags=['Sistem'])
def kesehatan():
    konteks().sesi.execute(select(1))
    return ok({'status': 'ok'})


@sistem_bp.get('/docs', tags=['Sistem'], summary='Dokumentasi API (HTML)')
def docs():
    return Response(DokumentasiApi(kontainer().endpoint).halaman(), mimetype='text/html')


@sistem_bp.get('/openapi.json', tags=['Sistem'], summary='Skema OpenAPI 3')
def openapi():
    return jsonify(DokumentasiApi(kontainer().endpoint).openapi())
