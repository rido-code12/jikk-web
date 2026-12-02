"""Peserta Sekolah Minggu = jemaat aktif yang tercatat sebagai ANGGOTA OIG SMGT.
Kelas ditentukan otomatis dari usia pada tanggal tertentu (tidak disimpan)."""
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import Jemaat, KategoriJemaat, KeanggotaanOIG, KelasSM
from app.util import hari_ini


def umur_pada(lahir, hari):
    return hari.year - lahir.year - ((hari.month, hari.day) < (lahir.month, lahir.day))


def semua_kelas():
    return db.session.scalars(select(KelasSM).order_by(KelasSM.usia_min, KelasSM.id)).all()


def kelas_untuk(umur, daftar_kelas):
    if umur is None or umur < 0:
        return None
    for k in daftar_kelas:
        if k.usia_min <= umur <= k.usia_max:
            return k
    return None


def peserta(hari=None):
    """[(Jemaat, umur|None, KelasSM|None)] urut nama, hanya anggota SMGT yang aktif."""
    hari = hari or hari_ini()
    kelas = semua_kelas()
    baris = db.session.scalars(
        select(Jemaat)
        .join(KeanggotaanOIG, KeanggotaanOIG.jemaat_id == Jemaat.id)
        .join(KategoriJemaat, KategoriJemaat.id == KeanggotaanOIG.kategori_id)
        .where(KategoriJemaat.kode == "SMGT", KeanggotaanOIG.peran == "anggota",
               Jemaat.status == "aktif")
        .options(joinedload(Jemaat.keluarga))
        .order_by(Jemaat.nama_lengkap, Jemaat.id)
    ).unique().all()
    hasil = []
    for j in baris:
        u = umur_pada(j.tanggal_lahir, hari) if j.tanggal_lahir else None
        hasil.append((j, u, kelas_untuk(u, kelas)))
    return hasil
