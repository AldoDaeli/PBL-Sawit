"""Pesanan: checkout, riwayat, batal, konfirmasi terima, pelacakan, sapu berkala, dan sisi admin (verifikasi, kirim, tandai tiba)."""
import re

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import selectinload

from ..errors import ApiError, Konflik, TidakDitemukan
from ..models import Keranjang, LogAudit, Pesanan, PesananItem, Produk, Sesi, StatusPesanan
from ..util import now_ms
from ..diskon import Baris
from ..validator import Alamat
from .dasar import Layanan
from .gambar import PenyimpanGambar
from .voucher import VoucherService


class PesananService(Layanan):
    _sapu_terakhir = 0          # waktu sapu terakhir di proses ini (pembatas frekuensi)

    # ---------------- Pencarian ----------------
    def _dasar(self):
        return select(Pesanan).options(selectinload(Pesanan.items))

    def milik(self, oid, uid):
        """Pesanan milik pengguna (dikunci untuk diubah) atau 404."""
        o = self.kunci_baris(Pesanan, Pesanan.id == oid, Pesanan.user_id == uid)
        if o is None: raise TidakDitemukan('Pesanan tidak ditemukan.')
        return o

    # ---------------- Sapu berkala ----------------
    def sapu(self, paksa=False):
        """Pekerjaan berkala: (1) batalkan pesanan yang lewat batas bayar, (2) selesaikan otomatis pesanan yang sudah ditandai tiba
        dan tidak dikonfirmasi pembeli dalam AUTO_TERIMA_JAM, (3) buang sesi kedaluwarsa. Dipanggil dari endpoint terkait (dibatasi
        frekuensinya); idempoten & aman dijalankan bersamaan berkat FOR UPDATE."""
        sekarang = now_ms()
        if not paksa and sekarang - PesananService._sapu_terakhir < self.cfg['SWEEP_INTERVAL_MS']: return
        PesananService._sapu_terakhir = sekarang
        # Pesanan yang menurut Midtrans SUDAH dibayar (pembeli belum sempat unggah bukti) tidak dibatalkan: uangnya sudah masuk,
        # admin yang memutuskan. Membatalkannya akan melepas stok padahal pembeli sudah membayar.
        belum_lunas = or_(Pesanan.midtrans_status.is_(None), Pesanan.midtrans_status.not_in(StatusPesanan.MIDTRANS_LUNAS))
        lewat = self.sesi.scalars(select(Pesanan).where(Pesanan.status == StatusPesanan.MENUNGGU_BAYAR, Pesanan.batas_bayar < sekarang, belum_lunas)
                                  .with_for_update()).all()
        for o in lewat:
            o.batalkan(self.sesi, 'Melewati batas waktu pembayaran.')
            self.audit.catat('pesanan.batal_otomatis', None, f'pesanan#{o.id}', {'alasan': 'melewati batas bayar', 'total': o.total}, peran='sistem')
        jeda = self.cfg['AUTO_TERIMA_JAM'] * 3600000
        syarat = (Pesanan.status == StatusPesanan.DIKIRIM, Pesanan.t_sampai.is_not(None), Pesanan.t_sampai < sekarang - jeda)
        otomatis = self.sesi.scalars(select(Pesanan.id).where(*syarat)).all()
        self.sesi.execute(update(Pesanan).where(*syarat).values(status=StatusPesanan.SELESAI, otomatis=True, t_selesai=Pesanan.t_sampai + jeda))
        for oid in otomatis:
            self.audit.catat('pesanan.selesai_otomatis', None, f'pesanan#{oid}', {'alasan': 'tidak dikonfirmasi pembeli'}, peran='sistem')
        self.sesi.execute(delete(Sesi).where(Sesi.kedaluwarsa < sekarang))
        if self.cfg['LOG_HARI'] > 0:
            self.sesi.execute(delete(LogAudit).where(LogAudit.waktu < sekarang - self.cfg['LOG_HARI'] * 86_400_000))
        self.k.simpan()   # simpan sekarang: pembatalan otomatis tidak boleh ikut ter-rollback bila request ini berakhir dengan galat

    # ---------------- Customer ----------------
    def checkout(self, u, b):
        """Buat pesanan dari keranjang; harga, stok, dan potongan voucher dihitung server."""
        tujuan = Alamat.dari_body(b.data())
        if not self.kontainer.midtrans.metode_dikenal(b.metode): raise ApiError('Pilih metode pembayaran.')
        self.sapu()
        baris = self.sesi.execute(select(Keranjang, Produk).join(Produk, Produk.id == Keranjang.produk_id)
                                  .where(Keranjang.user_id == u.id).order_by(Produk.id).with_for_update()).all()
        if not baris: raise ApiError('Keranjang kosong.')
        for k, p in baris:
            if k.qty > p.stok: raise Konflik(f'Stok {p.nama} tidak mencukupi.')
        # Stok langsung dipesan saat checkout; tanpa batas ini satu akun bisa menimbun seluruh stok tanpa membayar.
        tertunda = self.sesi.scalar(select(func.count()).select_from(Pesanan).where(Pesanan.user_id == u.id, Pesanan.status == StatusPesanan.MENUNGGU_BAYAR))
        if tertunda >= self.cfg['MAKS_PESANAN_TERTUNDA']:
            raise Konflik('Bayar atau batalkan pesananmu yang belum dibayar sebelum membuat pesanan baru.')
        sekarang, subtotal = now_ms(), sum(p.harga * k.qty for k, p in baris)
        voucher, diskon = None, 0
        if b.voucher: voucher, diskon = self.lain(VoucherService).pakai(u, b.voucher, [Baris(p.id, p.harga, k.qty) for k, p in baris])
        o = Pesanan(user_id=u.id, subtotal=subtotal, diskon=diskon, total=subtotal - diskon, voucher_id=voucher.id if voucher else None,
                    voucher_kode=voucher.kode if voucher else None, status=StatusPesanan.MENUNGGU_BAYAR, alasan='', metode=b.metode,
                    penerima=tujuan.penerima, telepon=tujuan.telepon, alamat=tujuan.alamat, kota=tujuan.kota, kode_pos=tujuan.kode_pos,
                    dibuat=sekarang, batas_bayar=sekarang + self.cfg['BATAS_BAYAR_JAM'] * 3600000)
        self.sesi.add(o)
        if b.simpan is True: u.simpan_alamat(*tujuan.kolom)
        for k, p in baris:
            o.items.append(PesananItem(produk_id=p.id, nama=p.nama, gambar=p.gambar, harga=p.harga, qty=k.qty))
            if not Produk.ambil_stok(self.sesi, p.id, k.qty): raise Konflik(f'Stok {p.nama} tidak mencukupi.')    # galat -> seluruh transaksi di-rollback
        self.sesi.execute(delete(Keranjang).where(Keranjang.user_id == u.id))
        self.sesi.flush()                                  # id pesanan terbit di sini
        self.audit.catat('pesanan.buat', u, f'pesanan#{o.id}', {
            'total': o.total, 'subtotal': subtotal, 'diskon': diskon, 'voucher': o.voucher_kode or '-', 'metode': b.metode, 'kota': tujuan.kota,
            'simpan_alamat': b.simpan is True,
            'item': [{'produk': p.nama, 'qty': k.qty, 'harga': p.harga} for k, p in baris]})
        return o.ke_dict()

    def daftar_saya(self, u):
        self.sapu()
        return [o.ke_dict() for o in self.sesi.scalars(self._dasar().where(Pesanan.user_id == u.id)
                                                       .order_by(Pesanan.dibuat.desc(), Pesanan.id.desc())).all()]

    def detail(self, u, oid):
        self.sapu()
        o = self.sesi.scalar(self._dasar().where(Pesanan.id == oid, Pesanan.user_id == u.id))
        if o is None: raise TidakDitemukan('Pesanan tidak ditemukan.')
        return o.ke_dict()

    def batal(self, u, oid):
        o = self.milik(oid, u.id)
        if not o.menunggu_bayar(): raise Konflik('Pesanan tidak dapat dibatalkan.')
        o.batalkan(self.sesi, 'Dibatalkan oleh pembeli.')
        self.audit.catat('pesanan.batal', u, f'pesanan#{oid}', {'total': o.total, 'tagihan_midtrans_dibatalkan': bool(o.midtrans_id)})
        self.k.simpan()
        midtrans = self.kontainer.midtrans
        if o.midtrans_id and midtrans.aktif: midtrans.batalkan(o.midtrans_id)      # tagihan di Midtrans ikut dibatalkan

    def terima(self, u, oid, b):
        """Pembeli boleh melampirkan foto barang yang tiba. Tanpa konfirmasi, pesanan selesai otomatis AUTO_TERIMA_JAM jam
        setelah admin menandai barang tiba."""
        o = self.milik(oid, u.id)
        if not o.dikirim(): raise Konflik('Pesanan belum dikirim.')
        foto = self.lain(PenyimpanGambar).simpan_data_url(b.foto, 'terima') if b is not None and b.foto else None
        o.selesaikan(foto)
        self.audit.catat('pesanan.terima', u, f'pesanan#{oid}', {'dengan_foto': bool(foto), 'total': o.total})

    # ---------------- Pelacakan ----------------
    @staticmethod
    def _nomor(kode):
        m = re.fullmatch(r'#?(?:SK-?)?0*(\d{1,9})', kode.strip().upper())
        return int(m.group(1)) if m else None

    def lacak(self, u, kode):
        """Customer hanya pesanannya sendiri; admin semua."""
        kode = str(kode or '').strip()[:40]
        if len(kode) < 1: raise ApiError('Isi nomor pesanan atau nomor resi.')

        def cari(syarat):
            q = self._dasar().where(syarat)
            return self.sesi.scalar(q if u.adalah_admin else q.where(Pesanan.user_id == u.id))
        nomor = self._nomor(kode)
        o = cari(Pesanan.id == nomor) if nomor else None
        if o is None: o = cari(Pesanan.resi == re.sub(r'\s', '', kode).upper())
        if o is None: raise TidakDitemukan('Pesanan atau resi tidak ditemukan.')
        p = o.ke_dict()
        w = p['waktu']
        if o.status == StatusPesanan.DIBATALKAN:
            langkah, selesai = [('Pesanan dibuat', p['dibuat']), ('Pesanan dibatalkan', None)], [True, True]
        else:
            langkah = [('Pesanan dibuat', p['dibuat']), ('Pembayaran diterima', w['bayar'] if w['proses'] else None), ('Pesanan dikemas', w['proses']),
                       ('Dalam pengiriman', w['kirim']), ('Tiba di tujuan', w['sampai'] or (w['selesai'] if w['kirim'] else None)),
                       ('Pesanan diterima', w['selesai'])]
            selesai = [t is not None for _, t in langkah]
        return {'pesanan': p, 'timeline': [{'label': l, 'waktu': t, 'selesai': s} for (l, t), s in zip(langkah, selesai)]}

    # ---------------- Admin ----------------
    def semua(self):
        self.sapu()
        rows = self.sesi.scalars(self._dasar().options(selectinload(Pesanan.pembeli)).order_by(Pesanan.dibuat.desc(), Pesanan.id.desc())).all()
        return [{**o.ke_dict(), 'pembeli': o.pembeli.username if o.pembeli else '-'} for o in rows]

    def verifikasi(self, adm, oid, b):
        o = self.kunci_baris(Pesanan, Pesanan.id == oid)
        if not o or not o.menunggu_verifikasi(): raise Konflik('Pesanan tidak menunggu verifikasi.')
        if b.setuju is True:
            midtrans = self.kontainer.midtrans
            if o.midtrans_id and midtrans.aktif:       # perbarui status Midtrans dulu agar pendapatan di grafik (hanya yang lunas) akurat
                try:
                    d = midtrans.status(o.midtrans_id)
                    if d.get('transaction_status') and int(float(d.get('gross_amount') or 0)) == int(o.total):
                        o.catat_status_midtrans(d['transaction_status'])
                except Exception: pass                  # gagal cek tidak menghalangi persetujuan; admin bisa klik "Cek status"
            o.tandai_lunas(self.sesi)
            self.audit.catat('pesanan.verifikasi_setuju', adm, f'pesanan#{oid}', {'total': o.total, 'pembeli_id': o.user_id,
                                                                                 'status_midtrans': o.midtrans_status or '-', 'metode': o.metode})
        else:
            # Ditolak: pesanan TIDAK dibatalkan. Kembali ke 'menunggu_bayar' dengan alasan, supaya pembeli bisa mengunggah ulang bukti.
            alasan = (str(b.alasan or '').strip()[:200]) or 'Bukti pembayaran tidak sesuai.'
            bukti_lama = o.bukti
            o.tolak_pembayaran(alasan)
            self.audit.catat('pesanan.verifikasi_tolak', adm, f'pesanan#{oid}', {'total': o.total, 'pembeli_id': o.user_id, 'alasan': alasan})
            self.k.simpan()
            self.lain(PenyimpanGambar).hapus(bukti_lama, aman=True)

    def kirim(self, adm, oid, b):
        kurir, resi = str(b.kurir or '').strip()[:30], re.sub(r'\s', '', str(b.resi or '')).upper()
        if not 2 <= len(kurir) <= 30: raise ApiError('Isi nama kurir (mis. JNE, J&T, SiCepat).')
        if not re.fullmatch(r'[A-Z0-9\-]{5,40}', resi): raise ApiError('Nomor resi 5–40 karakter (huruf, angka, strip).')
        o = self.kunci_baris(Pesanan, Pesanan.id == oid)
        if not o or not o.diproses(): raise Konflik('Pesanan belum siap dikirim.')
        if self.sesi.scalar(select(Pesanan.id).where(Pesanan.resi == resi, Pesanan.id != oid)) is not None:
            raise Konflik('Nomor resi itu sudah dipakai pesanan lain.')
        o.kirim(kurir, resi)
        self.audit.catat('pesanan.kirim', adm, f'pesanan#{oid}', {'kurir': kurir, 'resi': resi})

    def tandai_sampai(self, adm, oid):
        """Memulai hitung mundur AUTO_TERIMA_JAM: tanpa konfirmasi pembeli, pesanan selesai otomatis."""
        o = self.kunci_baris(Pesanan, Pesanan.id == oid)
        if not o or not o.dikirim(): raise Konflik('Pesanan belum dalam pengiriman.')
        if o.t_sampai: raise Konflik('Pesanan sudah ditandai tiba.')
        o.tandai_sampai()
        self.audit.catat('pesanan.sampai', adm, f'pesanan#{oid}', {'auto_selesai_jam': self.cfg['AUTO_TERIMA_JAM']})
