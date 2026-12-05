"""Pembayaran lewat Midtrans (QRIS / Virtual Account) + unggah bukti bayar.

Alur aman: pembeli membayar ke QR/VA Midtrans, lalu WAJIB mengunggah bukti; admin memeriksa bukti dan status Midtrans
sebelum menyetujui. Webhook/cek status Midtrans hanya mencatat status (bahan verifikasi), tidak pernah menyetujui pesanan."""
import json, logging, secrets

from ..errors import ApiError, Konflik, LayananTakTersedia, Terlarang, TidakDitemukan
from ..models import Pesanan
from ..util import now_ms
from .dasar import Layanan
from .gambar import PenyimpanGambar
from .pesanan import PesananService

log = logging.getLogger('sawitku')


class PembayaranService(Layanan):
    @property
    def midtrans(self): return self.kontainer.midtrans

    def metode(self): return {'aktif': self.midtrans.aktif, 'metode': self.midtrans.daftar_metode()}

    def _tagihan(self, u, o, metode):
        """Buat tagihan Midtrans untuk pesanan `o` dengan `metode` dan catat hasilnya."""
        menit = max(1, int((o.batas_bayar - now_ms()) / 60000))
        order_id = f'SK{o.id}-{secrets.token_hex(3)}'
        data, status = self.midtrans.charge(order_id, o.total, {'penerima': o.penerima or u.username, 'email': u.email, 'telepon': o.telepon},
                                            o.items, menit, metode, potongan=(o.voucher_kode, o.diskon) if o.diskon else None)
        o.metode, o.midtrans_id, o.midtrans_status, o.midtrans_data = metode, order_id, status, json.dumps(data)

    def buat(self, u, oid, b):
        """Tanpa `metode`: memakai pilihan saat checkout. Metode sama dengan tagihan aktif -> tagihan yang sama dikembalikan.
        Metode berbeda -> tagihan lama dibatalkan dan dibuat yang baru (hanya sebelum bukti diunggah)."""
        pesanan = self.lain(PesananService)
        pesanan.sapu()
        if not self.midtrans.aktif: raise LayananTakTersedia('Pembayaran Midtrans belum diaktifkan oleh admin.')
        o = pesanan.milik(oid, u.id)
        if not o.menunggu_bayar(): raise Konflik('Pesanan tidak dapat dibayar.')
        metode = b.metode or o.metode
        if not self.midtrans.metode_dikenal(metode): raise ApiError('Metode pembayaran tidak dikenal.')
        if not (o.midtrans_id and o.data_midtrans.get('metode') == metode and o.midtrans_status in ('pending', 'authorize')):
            ada_lama, id_lama = bool(o.midtrans_id), o.midtrans_id
            self.k.simpan()
            if id_lama: self.midtrans.batalkan(id_lama)
            self._tagihan(u, o, metode)
            self.audit.catat('pembayaran.tagihan', u, f'pesanan#{oid}', {'metode': metode, 'total': o.total, 'mengganti_tagihan_lama': ada_lama})
        return o.ke_dict()

    def cek(self, u, oid):
        o = self.lain(PesananService).milik(oid, u.id)
        self._sinkron(o)
        self.audit.catat('pembayaran.cek', u, f'pesanan#{oid}', {'status_midtrans': o.midtrans_status or '-'})
        return o.ke_dict()

    def _sinkron(self, o):
        """Ambil status terbaru dari Midtrans dan catat (tanpa mengubah status pesanan)."""
        if not (self.midtrans.aktif and o.midtrans_id): return
        d = self.midtrans.status(o.midtrans_id)
        if d.get('transaction_status'): self._catat(o, d)

    @staticmethod
    def _catat(o, d):
        if int(float(d.get('gross_amount') or 0)) != int(o.total):
            log.warning('MIDTRANS jumlah tidak cocok pesanan=%s', o.id)
            return
        o.catat_status_midtrans(d['transaction_status'])

    def unggah_bukti(self, u, oid, b):
        """Juga dipakai unggah ULANG setelah bukti ditolak (status kembali 'menunggu_bayar')."""
        pesanan = self.lain(PesananService)
        pesanan.sapu()
        o = pesanan.milik(oid, u.id)
        if not o.menunggu_bayar(): raise Konflik('Pesanan tidak dapat dibayar.')
        if not o.midtrans_id: raise Konflik('Buat tagihan pembayaran dulu sebelum mengunggah bukti.')
        path, bukti_lama, ulang = self.lain(PenyimpanGambar).simpan_data_url(b.bukti, 'bukti'), o.bukti, bool(o.ditolak)
        o.terima_bukti(path)
        self.audit.catat('pembayaran.bukti', u, f'pesanan#{oid}', {'total': o.total, 'unggah_ulang': ulang, 'metode': o.metode})
        self.k.simpan()
        self.lain(PenyimpanGambar).hapus(bukti_lama, aman=True)

    def notifikasi(self, d):
        """Webhook Midtrans (wajib tanda tangan sah)."""
        if not self.midtrans.aktif or not self.midtrans.signature_sah(d):
            log.warning('MIDTRANS notifikasi ditolak (tanda tangan)')
            raise Terlarang('Tanda tangan tidak sah.')
        o = self.kunci_baris(Pesanan, Pesanan.midtrans_id == str(d.get('order_id')))
        if o:
            self._catat(o, d)
            self.audit.catat('pembayaran.webhook', None, f'pesanan#{o.id}',
                             {'order_id': str(d.get('order_id')), 'status': str(d.get('transaction_status')), 'total': o.total}, peran='sistem')

    def admin_cek(self, adm, oid):
        o = self.kunci_baris(Pesanan, Pesanan.id == oid)
        if not o: raise TidakDitemukan('Pesanan tidak ditemukan.')
        if not o.midtrans_id: raise Konflik('Pesanan ini belum punya tagihan Midtrans.')
        self._sinkron(o)
        self.audit.catat('pembayaran.cek_admin', adm, f'pesanan#{oid}', {'status_midtrans': o.midtrans_status or '-'})
        return o.ke_dict()
