"""Kelas dasar semua model ORM."""
from sqlalchemy.orm import DeclarativeBase

# Opsi tabel untuk MariaDB/MySQL (diabaikan oleh SQLite): InnoDB + utf8mb4.
MYSQL = {'mysql_engine': 'InnoDB', 'mysql_charset': 'utf8mb4', 'mysql_collate': 'utf8mb4_unicode_ci'}


def tabel(*aturan):
    """Isi `__table_args__`: constraint/index tabel, lalu opsi MariaDB."""
    return (*aturan, MYSQL)


class Base(DeclarativeBase):
    """Induk deklaratif; `Base.metadata` berisi seluruh tabel (dipakai `create_all`)."""


class ModelDasar(Base):
    """Induk abstrak entitas. Subkelas wajib bisa mengubah dirinya menjadi dict JSON lewat `ke_dict()`."""
    __abstract__ = True

    def ke_dict(self):
        raise NotImplementedError(f'{type(self).__name__}.ke_dict belum dibuat')

    def __repr__(self):
        kunci = ', '.join(f'{k.key}={getattr(self, k.key)!r}' for k in self.__mapper__.primary_key)
        return f'<{type(self).__name__} {kunci}>'
