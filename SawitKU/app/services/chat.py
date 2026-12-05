"""Chat pelanggan <-> admin. Satu percakapan per pelanggan; pelanggan hanya bisa mengakses percakapannya sendiri
(id pemilik SELALU diambil dari sesi, tidak pernah dari input), admin bisa membaca dan membalas semua percakapan pelanggan."""
from sqlalchemy import func, select, update
from sqlalchemy.orm import aliased

from ..errors import Konflik, TerlaluBanyak, TidakDitemukan
from ..models import ChatPesan, Pengguna
from ..util import now_ms
from ..validator import Validator
from .dasar import Layanan


class ChatService(Layanan):
    HALAMAN = 50

    @staticmethod
    def _id_param(args, nama):
        v = args.get(nama)
        return int(v) if v and v.isdigit() and len(v) < 12 else 0

    def _ambil(self, uid, args, lawan):
        """Pesan satu percakapan. sejak=<id>: hanya yang lebih baru (polling ringan); sebelum=<id>: halaman lebih lama;
        tanpa keduanya: halaman terbaru. Pesan dari `lawan` ditandai dibaca. dibacaSampai = id pesan MILIK pembaca yang sudah dibaca lawan."""
        C = ChatPesan
        sejak, sebelum, ada_lagi = self._id_param(args, 'sejak'), self._id_param(args, 'sebelum'), False
        if sejak:
            rows = self.sesi.scalars(select(C).where(C.user_id == uid, C.id > sejak).order_by(C.id).limit(100)).all()
        else:
            q = select(C).where(C.user_id == uid)
            if sebelum: q = q.where(C.id < sebelum)
            rows = self.sesi.scalars(q.order_by(C.id.desc()).limit(self.HALAMAN + 1)).all()
            ada_lagi, rows = len(rows) > self.HALAMAN, rows[:self.HALAMAN][::-1]
        pesan = [r.ke_dict() for r in rows]               # disalin SEBELUM penanda dibaca diubah: respons ini masih menampilkan status lama
        if any(r.dari == lawan and not r.dibaca for r in rows):       # tulis ke DB hanya bila memang ada yang baru dibaca
            self.sesi.execute(update(C).where(C.user_id == uid, C.dari == lawan, C.dibaca.is_(False)).values(dibaca=True))
        milik = ChatPesan.DARI_ADMIN if lawan == ChatPesan.DARI_PELANGGAN else ChatPesan.DARI_PELANGGAN
        m = self.sesi.scalar(select(func.max(C.id)).where(C.user_id == uid, C.dari == milik, C.dibaca.is_(True)))
        return {'pesan': pesan, 'adaLagi': ada_lagi, 'dibacaSampai': m or 0}

    def _simpan(self, uid, dari, isi, admin_id=None):
        p = ChatPesan(user_id=uid, dari=dari, admin_id=admin_id, isi=isi, dibuat=now_ms(), dibaca=False)
        self.sesi.add(p)
        self.sesi.flush()
        return p.ke_dict()

    # ---------------- Pelanggan ----------------
    def saya(self, u, args): return self._ambil(u.id, args, ChatPesan.DARI_ADMIN)

    def belum_saya(self, u):
        n = self.sesi.scalar(select(func.count()).select_from(ChatPesan).where(
            ChatPesan.user_id == u.id, ChatPesan.dari == ChatPesan.DARI_ADMIN, ChatPesan.dibaca.is_(False)))
        return {'belum': n}

    def kirim(self, u, b):
        c = self.cfg
        self.batasi_laju('chat', c['LAJU_CHAT'], 60, siapa=f'u{u.id}')                  # per akun
        self.batasi_laju('chat-ip', c['LAJU_CHAT'] * 3, 60)                              # per IP (banyak akun dari satu tempat)
        isi = Validator.chat(b.isi)
        A = aliased(ChatPesan)
        admin_terakhir = select(func.coalesce(func.max(A.id), 0)).where(A.user_id == u.id, A.dari == ChatPesan.DARI_ADMIN).scalar_subquery()
        beruntun = self.sesi.scalar(select(func.count()).select_from(ChatPesan).where(
            ChatPesan.user_id == u.id, ChatPesan.dari == ChatPesan.DARI_PELANGGAN, ChatPesan.id > admin_terakhir))
        if beruntun >= c['CHAT_MAKS_BERUNTUN']: raise TerlaluBanyak('Admin belum membalas. Tunggu balasan sebelum mengirim pesan lagi.')
        pesan = self._simpan(u.id, ChatPesan.DARI_PELANGGAN, isi)
        self.audit.catat('chat.kirim_customer', u, f'pengguna#{u.id}', {'panjang': len(isi)})      # isi chat pelanggan tidak disalin ke log
        return pesan

    # ---------------- Admin ----------------
    def _pelanggan(self, uid):
        u = self.sesi.get(Pengguna, uid)
        if not u or u.peran != Pengguna.CUSTOMER: raise TidakDitemukan('Pelanggan tidak ditemukan.')
        return u

    def daftar_admin(self):
        terakhir = select(ChatPesan.user_id.label('user_id'), func.max(ChatPesan.id).label('mid')).group_by(ChatPesan.user_id).subquery()
        M, X = aliased(ChatPesan), aliased(ChatPesan)
        belum = (select(func.count(X.id)).where(X.user_id == Pengguna.id, X.dari == ChatPesan.DARI_PELANGGAN, X.dibaca.is_(False))
                 .correlate(Pengguna).scalar_subquery())
        rows = self.sesi.execute(
            select(Pengguna.id, Pengguna.username, Pengguna.aktif, M.dari, M.isi, M.dibuat, belum.label('belum'))
            .select_from(terakhir).join(M, M.id == terakhir.c.mid).join(Pengguna, Pengguna.id == terakhir.c.user_id)
            .order_by(M.id.desc()).limit(200)).all()
        return [{'userId': r.id, 'username': r.username, 'aktif': bool(r.aktif), 'dari': r.dari, 'terakhir': r.isi[:80],
                 'dibuat': r.dibuat, 'belum': r.belum} for r in rows]

    def belum_admin(self):
        n = self.sesi.scalar(select(func.count()).select_from(ChatPesan).where(ChatPesan.dari == ChatPesan.DARI_PELANGGAN, ChatPesan.dibaca.is_(False)))
        return {'belum': n}

    def baca_admin(self, uid, args):
        u = self._pelanggan(uid)
        d = self._ambil(uid, args, ChatPesan.DARI_PELANGGAN)
        if not args.get('sejak'): d['pelanggan'] = {'id': u.id, 'username': u.username, 'email': u.email, 'aktif': bool(u.aktif)}
        return d

    def balas_admin(self, adm, uid, b):
        self.batasi_laju('chat-admin', 60, 60, siapa=f'a{adm.id}')
        u = self._pelanggan(uid)
        if self.sesi.scalar(select(ChatPesan.id).where(ChatPesan.user_id == uid).limit(1)) is None:
            raise TidakDitemukan('Percakapan belum dimulai oleh pelanggan.')       # admin hanya membalas, tidak memulai chat
        if not u.aktif: raise Konflik('Akun pelanggan dinonaktifkan.')
        isi = Validator.chat(b.isi)
        pesan = self._simpan(uid, ChatPesan.DARI_ADMIN, isi, adm.id)
        self.audit.catat('chat.balas_admin', adm, f'pengguna#{uid}', {'pelanggan': u.username, 'isi': self.audit.ringkas(isi, 100), 'panjang': len(isi)})
        return pesan
