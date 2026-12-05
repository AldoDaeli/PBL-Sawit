"""Midtrans Core API: QRIS dan Virtual Account (BCA, BNI, BRI, Permata, Mandiri Bill). Tanpa pustaka tambahan: memakai urllib.

Kunci server hanya ada di .env (tidak pernah ke browser). Alur:
  1. checkout membuat pesanan, pembeli memilih metode;
  2. halaman bayar memanggil `charge` -> Midtrans mengembalikan gambar QR / nomor VA yang ditampilkan di halaman sendiri;
  3. pembeli membayar lalu MENGUNGGAH BUKTI; admin memeriksa bukti dan status Midtrans sebelum menyetujui.
Status dari Midtrans (webhook / cek manual) hanya dicatat sebagai bahan verifikasi admin: pesanan TIDAK otomatis disetujui."""
import base64, hashlib, hmac, json, logging, urllib.error, urllib.request
from abc import ABC, abstractmethod

from ..errors import ApiError, GerbangBermasalah

log = logging.getLogger('sawitku')
HOST_QR = ('https://api.sandbox.midtrans.com/', 'https://api.midtrans.com/')      # gambar QR hanya diterima dari Midtrans


class MetodeBayar(ABC):
    """Satu cara membayar. Tiap subkelas tahu bagian payload `charge` miliknya dan cara meringkas balasan Midtrans untuk ditampilkan."""
    jenis = ''

    def __init__(self, kode, label):
        self.kode, self.label = kode, label

    @abstractmethod
    def payload(self): """Bagian payload charge yang khusus metode ini."""

    @abstractmethod
    def _tambah_tampilan(self, ringkasan, balasan): """Isi `ringkasan` dengan data yang perlu ditampilkan (QR / nomor VA / kode bill)."""

    def ringkas(self, balasan):
        """Ambil hanya yang perlu ditampilkan di halaman bayar dari balasan charge."""
        out = {'metode': self.kode, 'label': self.label, 'jenis': self.jenis, 'transaksiId': str(balasan.get('transaction_id') or '')}
        self._tambah_tampilan(out, balasan)
        return out

    def ke_dict(self): return {'kode': self.kode, 'label': self.label, 'jenis': self.jenis}


class Qris(MetodeBayar):
    jenis = 'qris'

    def __init__(self): super().__init__('qris', 'QRIS (semua e-wallet & m-banking)')
    def payload(self): return {'payment_type': 'qris', 'qris': {'acquirer': 'gopay'}}

    def _tambah_tampilan(self, ringkasan, balasan):
        url = next((a.get('url') for a in balasan.get('actions') or [] if a.get('name') == 'generate-qr-code'), '')
        ringkasan['qrUrl'] = url if str(url).startswith(HOST_QR) else ''
        ringkasan['qrString'] = str(balasan.get('qr_string') or '')


class VirtualAccount(MetodeBayar):
    jenis = 'va'

    def __init__(self, bank, label):
        super().__init__(bank, label)
        self.bank = bank

    def payload(self): return {'payment_type': 'bank_transfer', 'bank_transfer': {'bank': self.bank}}

    def _tambah_tampilan(self, ringkasan, balasan):
        va = (balasan.get('va_numbers') or [{}])[0]
        ringkasan['bank'] = str(va.get('bank') or self.kode)
        ringkasan['va'] = str(va.get('va_number') or balasan.get('permata_va_number') or '')


class MandiriBill(MetodeBayar):
    jenis = 'bill'

    def __init__(self): super().__init__('mandiri', 'Mandiri Bill Payment')
    def payload(self): return {'payment_type': 'echannel', 'echannel': {'bill_info1': 'Pembayaran:', 'bill_info2': 'SawitKu'}}

    def _tambah_tampilan(self, ringkasan, balasan):
        ringkasan['kodePerusahaan'], ringkasan['kodeBayar'] = str(balasan.get('biller_code') or ''), str(balasan.get('bill_key') or '')


class KlienMidtrans:
    """Klien HTTP Midtrans. `_panggil` adalah satu-satunya titik yang menyentuh jaringan, jadi tes cukup menggantinya."""

    def __init__(self, cfg):
        self.cfg = cfg
        daftar = (Qris(), VirtualAccount('bca', 'BCA Virtual Account'), VirtualAccount('bni', 'BNI Virtual Account'),
                  VirtualAccount('bri', 'BRI Virtual Account'), VirtualAccount('permata', 'Permata Virtual Account'), MandiriBill())
        self.metode = {m.kode: m for m in daftar}

    @property
    def aktif(self): return bool(self.cfg['MIDTRANS_SERVER_KEY'])

    def metode_dikenal(self, kode): return kode in self.metode
    def daftar_metode(self): return [m.ke_dict() for m in self.metode.values()]

    @property
    def _api(self): return 'https://api.midtrans.com' if self.cfg['MIDTRANS_PRODUKSI'] else 'https://api.sandbox.midtrans.com'

    def _panggil(self, url, payload=None):
        """GET (payload None) atau POST JSON ke Midtrans dengan Basic Auth kunci server."""
        kunci = self.cfg['MIDTRANS_SERVER_KEY']
        h = {'Accept': 'application/json', 'Content-Type': 'application/json',
             'Authorization': 'Basic ' + base64.b64encode((kunci + ':').encode()).decode()}
        req = urllib.request.Request(url, data=None if payload is None else json.dumps(payload).encode(), headers=h,
                                     method='GET' if payload is None else 'POST')
        try:
            with urllib.request.urlopen(req, timeout=15) as r: return json.loads(r.read().decode() or '{}')  # nosec B310 - URL selalu https ke Midtrans
        except urllib.error.HTTPError as e:
            log.warning('MIDTRANS HTTP %s %s', e.code, url)
            raise GerbangBermasalah('Midtrans menolak permintaan. Periksa kunci server dan mode (sandbox/produksi).') from None
        except Exception:
            log.exception('MIDTRANS tidak terjangkau')
            raise GerbangBermasalah('Tidak dapat terhubung ke Midtrans. Coba lagi sebentar.') from None

    @staticmethod
    def rincian(items, potongan=None):
        """item_details Midtrans. `potongan` = (kode voucher, nominal) menjadi satu baris berharga negatif, sebab Midtrans menolak
        tagihan yang jumlah item_details-nya tidak sama dengan gross_amount."""
        rinci = [{'id': str(i.produk_id or 0), 'price': int(i.harga), 'quantity': int(i.qty), 'name': i.nama[:50]} for i in items]
        if potongan and potongan[1]:
            rinci.append({'id': 'VOUCHER', 'price': -int(potongan[1]), 'quantity': 1, 'name': f'Voucher {potongan[0]}'[:50]})
        return rinci

    def charge(self, order_id, total, pembeli, items, menit, kode_metode, potongan=None):
        """Buat tagihan di Midtrans. Kembalikan (data_tampil, status_awal). Midtrans membalas HTTP 200 dengan `status_code` di badan."""
        metode = self.metode.get(kode_metode)
        if metode is None: raise ApiError('Metode pembayaran tidak dikenal.')
        rinci = self.rincian(items, potongan)
        if sum(r['price'] * r['quantity'] for r in rinci) != int(total):         # data pesanan rusak: jangan kirim tagihan yang salah
            log.error('MIDTRANS rincian tidak sama dengan total order_id=%s', order_id)
            raise ApiError('Rincian tagihan tidak cocok dengan total pesanan. Hubungi admin.', 500)
        payload = {
            **metode.payload(),
            'transaction_details': {'order_id': order_id, 'gross_amount': int(total)},
            'item_details': rinci,
            'customer_details': {'first_name': pembeli['penerima'][:50], 'email': pembeli['email'], 'phone': pembeli['telepon']},
            'custom_expiry': {'expiry_duration': max(1, int(menit)), 'unit': 'minute'},
        }
        d = self._panggil(self._api + '/v2/charge', payload)
        if str(d.get('status_code')) not in ('200', '201'):
            log.warning('MIDTRANS charge ditolak: %s %s', d.get('status_code'), d.get('status_message'))
            raise GerbangBermasalah('Midtrans menolak pembuatan tagihan. Coba metode lain atau ulangi sebentar lagi.')
        return metode.ringkas(d), str(d.get('transaction_status') or 'pending')

    def status(self, order_id): return self._panggil(self._api + f'/v2/{order_id}/status')

    def batalkan(self, order_id):
        """Batalkan tagihan lama (upaya terbaik): dipakai saat pembeli mengganti metode atau membatalkan pesanan."""
        try: self._panggil(self._api + f'/v2/{order_id}/cancel', {})
        except ApiError: pass

    def signature_sah(self, d):
        """signature_key = SHA512(order_id + status_code + gross_amount + ServerKey)."""
        try:
            isi = str(d['order_id']) + str(d['status_code']) + str(d['gross_amount']) + self.cfg['MIDTRANS_SERVER_KEY']
            return hmac.compare_digest(hashlib.sha512(isi.encode()).hexdigest(), str(d.get('signature_key', '')))
        except (KeyError, TypeError):
            return False
