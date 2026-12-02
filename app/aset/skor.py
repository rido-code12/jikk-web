"""Skor prioritas pemeliharaan aset (0-100), jumlah berbobot dari 4 variabel
pada proposal: kondisi (riwayat kondisi), frekuensi kerusakan, usia aset,
dan nilai perolehan. Semakin tinggi skor, semakin mendesak dipelihara.

Ubah angka di bagian PENGATURAN bila majelis menginginkan bobot lain."""
from dataclasses import dataclass
from datetime import date, timedelta
from app.util import hari_ini

# ---- PENGATURAN -------------------------------------------------------------
BOBOT = {"kondisi": 0.40, "frekuensi": 0.25, "usia": 0.20, "nilai": 0.15}  # jumlah = 1

KEPARAHAN = {"baik": 0, "perlu_perbaikan": 60, "rusak_berat": 100}   # skor kondisi
SISA_RIWAYAT = 0.3        # aset kini baik tapi pernah rusak <= 1 tahun: 30% dari keparahan terburuk
JENDELA_RIWAYAT = 365     # hari
JENDELA_FREKUENSI = 1826  # hari (+/- 5 tahun) untuk menghitung kejadian kerusakan
KEJADIAN_MAKS = 3         # >= 3 kejadian = skor frekuensi 100

# umur ekonomis (tahun) per kategori; None = tidak menyusut (skor usia 0)
UMUR_EKONOMIS = {
    "Tanah": None, "Bangunan": 40, "Kendaraan": 10, "Alat musik": 15,
    "Sound system dan elektronik": 8, "Perlengkapan ibadah": 15,
    "Mebel dan perabot": 10, "Lainnya": 10,
}
UMUR_DEFAULT = 10
NILAI_ACUAN = 100_000_000  # nilai perolehan >= ini = skor nilai 100

BATAS_TINGGI = 60
BATAS_SEDANG = 30
# -----------------------------------------------------------------------------


@dataclass
class Skor:
    kondisi: float
    frekuensi: float
    usia: float
    nilai: float
    total: float
    tingkat: str          # 'tinggi' | 'sedang' | 'rendah'
    kejadian: int         # jumlah kejadian kerusakan dalam jendela
    usia_tahun: float


def _tingkat(total):
    if total >= BATAS_TINGGI:
        return "tinggi"
    return "sedang" if total >= BATAS_SEDANG else "rendah"


def hitung(aset, hari=None):
    """`aset` perlu atribut: kondisi, nilai_perolehan, tanggal_perolehan,
    kategori.nama, riwayat (urut tanggal; tiap item punya kondisi & tanggal)."""
    hari = hari or hari_ini()
    riwayat = list(aset.riwayat)

    # 1. kondisi (+ jejak riwayat setahun terakhir)
    k = KEPARAHAN.get(aset.kondisi, 0)
    if k == 0:
        batas = hari - timedelta(days=JENDELA_RIWAYAT)
        terburuk = max((KEPARAHAN.get(r.kondisi, 0) for r in riwayat if r.tanggal >= batas), default=0)
        k = SISA_RIWAYAT * terburuk

    # 2. frekuensi: catatan (selain yang pertama) yang lebih buruk dari catatan sebelumnya
    batas_f = hari - timedelta(days=JENDELA_FREKUENSI)
    kejadian = sum(
        1 for a, b in zip(riwayat, riwayat[1:])
        if KEPARAHAN.get(b.kondisi, 0) > KEPARAHAN.get(a.kondisi, 0) and b.tanggal >= batas_f
    )
    f = min(kejadian / KEJADIAN_MAKS, 1) * 100

    # 3. usia terhadap umur ekonomis kategori
    usia_thn = max((hari - aset.tanggal_perolehan).days, 0) / 365.25
    umur = UMUR_EKONOMIS.get(aset.kategori.nama, UMUR_DEFAULT)
    u = 0.0 if umur is None else min(usia_thn / umur, 1) * 100

    # 4. nilai perolehan (aset mahal = dampak kerusakan lebih besar)
    n = min(aset.nilai_perolehan / NILAI_ACUAN, 1) * 100

    total = (BOBOT["kondisi"] * k + BOBOT["frekuensi"] * f
             + BOBOT["usia"] * u + BOBOT["nilai"] * n)
    total = round(total, 1)
    return Skor(round(k, 1), round(f, 1), round(u, 1), round(n, 1), total,
                _tingkat(total), kejadian, round(usia_thn, 1))
