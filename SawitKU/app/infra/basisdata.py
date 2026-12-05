"""Koneksi database lewat SQLAlchemy ORM (MariaDB/MySQL untuk produksi, SQLite untuk tes)."""
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import sessionmaker

from ..models import Base


class BasisData:
    """Membungkus `Engine` dan pabrik `Session`. Satu objek per aplikasi; setiap request memakai satu `Session` sendiri (lihat Konteks)."""

    def __init__(self, url, echo=False):
        self.sqlite = url.startswith('sqlite')
        opsi = {'echo': bool(echo)}
        if self.sqlite: opsi['connect_args'] = {'check_same_thread': False}
        else: opsi.update(pool_pre_ping=True, pool_recycle=1800)      # sambungan MariaDB yang basi dibuang otomatis
        self.engine = create_engine(url, **opsi)
        if self.sqlite: event.listen(self.engine, 'connect', self._aktifkan_fk)
        self.pabrik = sessionmaker(bind=self.engine, expire_on_commit=False)

    @staticmethod
    def _aktifkan_fk(koneksi, _rekaman):
        """SQLite tidak menegakkan foreign key (ON DELETE CASCADE/SET NULL) kecuali diminta."""
        kursor = koneksi.cursor()
        kursor.execute('PRAGMA foreign_keys=ON')
        kursor.close()

    def buka(self):
        """Sesi ORM baru. Penutupnya (commit/rollback/close) tanggung jawab pemanggil."""
        return self.pabrik()

    def buat_tabel(self):
        """Buat semua tabel yang belum ada, berdasarkan model (aman diulang)."""
        Base.metadata.create_all(self.engine)

    def lengkapi_kolom(self):
        """Migrasi ringan: tambahkan kolom model yang belum ada di tabel database lama. Kolom NOT NULL diberi DEFAULT dari model.
        Mengembalikan daftar 'tabel.kolom' yang ditambahkan."""
        ditambah, kutip = [], self.engine.dialect.identifier_preparer.quote
        ada = inspect(self.engine)
        for tabel in Base.metadata.sorted_tables:
            if not ada.has_table(tabel.name): continue
            punya = {k['name'] for k in ada.get_columns(tabel.name)}
            for kolom in tabel.columns:
                if kolom.name in punya: continue
                sql = f'ALTER TABLE {kutip(tabel.name)} ADD COLUMN {kutip(kolom.name)} {kolom.type.compile(self.engine.dialect)}'
                bawaan = getattr(kolom.default, 'arg', None)
                if not kolom.nullable and isinstance(bawaan, (bool, int, float, str)):
                    sql += f" NOT NULL DEFAULT {int(bawaan) if isinstance(bawaan, bool) else repr(bawaan)}"
                with self.engine.begin() as sambungan:
                    sambungan.exec_driver_sql(sql)
                ditambah.append(f'{tabel.name}.{kolom.name}')
        return ditambah

    def tutup(self):
        self.engine.dispose()
