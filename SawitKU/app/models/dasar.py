"""Kelas dasar semua model ORM."""
from sqlalchemy.orm import DeclarativeBase

# Opsi tabel untuk MariaDB/MySQL (diabaikan oleh SQLite): InnoDB + utf8mb4.
MYSQL = {'mysql_engine': 'InnoDB', 'mysql_charset': 'utf8mb4', 'mysql_collate': 'utf8mb4_unicode_ci'}


def tabel(*aturan):
    """Isi `__table_args__`: constraint/index tabel, lalu opsi MariaDB."""
    return (*aturan, MYSQL)


class Base(DeclarativeBase):
    """Induk deklaratif; `Base.metadata` berisi seluruh tabel (dipakai `create_all`)."""

