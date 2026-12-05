"""Entitas pendukung: pesan kontak, log audit, chat pelanggan-admin, dan penyimpanan gambar unggahan."""
import json
from typing import Optional

from sqlalchemy import BigInteger, Boolean, ForeignKey, Index, Integer, LargeBinary, String, Text
from sqlalchemy.dialects.mysql import LONGBLOB
from sqlalchemy.orm import Mapped, mapped_column

from ..util import now_ms
from .dasar import ModelDasar, tabel


class PesanKontak(ModelDasar):
    """Pesan dari formulir kontak di landing page (tamu)."""
    __tablename__ = 'pesan_kontak'
    __table_args__ = tabel()

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nama: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(100))
    jenis: Mapped[str] = mapped_column(String(20))
    isi: Mapped[str] = mapped_column(String(500))
    dibuat: Mapped[int] = mapped_column(BigInteger, default=now_ms)

    def ke_dict(self):
        return {'id': self.id, 'nama': self.nama, 'email': self.email, 'jenis': self.jenis, 'isi': self.isi, 'dibuat': self.dibuat}


class LogAudit(ModelDasar):
    """Jejak audit: siapa mengerjakan apa, kapan, dari mana. Satu baris = satu kejadian."""
    __tablename__ = 'log_audit'
    __table_args__ = tabel(Index('idx_audit_waktu', 'waktu'), Index('idx_audit_user', 'user_id', 'waktu'),
                           Index('idx_audit_kategori', 'kategori', 'waktu'))

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer)
    username: Mapped[str] = mapped_column(String(30), default='')
    peran: Mapped[str] = mapped_column(String(10), default='')
    aksi: Mapped[str] = mapped_column(String(40))
    kategori: Mapped[str] = mapped_column(String(20), default='')
    target: Mapped[str] = mapped_column(String(80), default='')
    detail: Mapped[Optional[str]] = mapped_column(Text)
    ip: Mapped[str] = mapped_column(String(60), default='')
    perangkat: Mapped[str] = mapped_column(String(200), default='')
    waktu: Mapped[int] = mapped_column(BigInteger, default=now_ms)

    @property
    def detail_dict(self):
        try: return json.loads(self.detail) if self.detail else {}
        except ValueError: return {'mentah': self.detail}

    def ke_dict(self):
        return {'id': self.id, 'userId': self.user_id, 'username': self.username, 'peran': self.peran, 'aksi': self.aksi,
                'kategori': self.kategori, 'target': self.target, 'detail': self.detail_dict, 'ip': self.ip,
                'perangkat': self.perangkat, 'waktu': self.waktu}


class ChatPesan(ModelDasar):
    """Satu pesan dalam percakapan pelanggan <-> admin. Satu percakapan per pelanggan (`user_id`)."""
    __tablename__ = 'chat_pesan'
    __table_args__ = tabel(Index('idx_chat_user', 'user_id', 'id'), Index('idx_chat_belum', 'dari', 'dibaca', 'user_id'))
    DARI_PELANGGAN, DARI_ADMIN = 'customer', 'admin'

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('pengguna.id', ondelete='CASCADE'))
    dari: Mapped[str] = mapped_column(String(8))
    admin_id: Mapped[Optional[int]] = mapped_column(ForeignKey('pengguna.id', ondelete='SET NULL'))
    isi: Mapped[str] = mapped_column(String(1000))
    dibuat: Mapped[int] = mapped_column(BigInteger, default=now_ms)
    dibaca: Mapped[bool] = mapped_column(Boolean, default=False)

    def ke_dict(self):
        return {'id': self.id, 'dari': self.dari, 'isi': self.isi, 'dibuat': self.dibuat, 'dibaca': bool(self.dibaca)}


class Media(ModelDasar):
    """Gambar unggahan (sudah digambar ulang jadi JPEG). Disimpan di database agar tetap ada saat server di-redeploy."""
    __tablename__ = 'media'
    __table_args__ = tabel()

    folder: Mapped[str] = mapped_column(String(10), primary_key=True)
    nama: Mapped[str] = mapped_column(String(40), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary().with_variant(LONGBLOB(), 'mysql'))
    dibuat: Mapped[int] = mapped_column(BigInteger, default=now_ms)

    @property
    def path(self): return f'/media/{self.folder}/{self.nama}'
