"""Kontainer layanan per-aplikasi (dependency injection sederhana). Satu `Kontainer` dibuat oleh `create_app` dan disimpan di
`app.extensions['sawitku']`; tes bisa mengganti komponennya (mis. `kontainer().email = EmailPalsu()`)."""
from flask import current_app

from .infra.basisdata import BasisData
from .infra.email import PengirimEmail
from .infra.laju import PembatasLaju
from .infra.midtrans import KlienMidtrans


class Kontainer:
    def __init__(self, cfg):
        self.cfg = cfg
        self.basis = BasisData(cfg.url_database, cfg['DB_ECHO'])
        self.email = PengirimEmail(cfg)
        self.midtrans = KlienMidtrans(cfg)
        self.laju = PembatasLaju()
        self.endpoint = []              # metadata semua endpoint API, dipakai halaman dokumentasi /api/docs


def kontainer():
    return current_app.extensions['sawitku']
