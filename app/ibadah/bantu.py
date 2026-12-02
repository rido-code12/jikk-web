import re
from datetime import date, time, timedelta

from sqlalchemy import select

from app.extensions import db
from app.models import Permission, Role, Sektor, User
from app.models.ibadah import JENIS_IBADAH
from app.util import baca_tanggal, hari_ini

JENIS = dict(JENIS_IBADAH)
TGL_MIN = date(2020, 1, 1)
NAMA_HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
_POLA_JAM = re.compile(r"([01]\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?")


def baca_jam(teks):
    """'HH:MM' (atau 'HH:MM:SS') -> time; selain itu None."""
    m = _POLA_JAM.fullmatch(teks.strip()) if isinstance(teks, str) and teks.isascii() else None
    return time(int(m.group(1)), int(m.group(2))) if m else None


def daftar_sektor():
    return db.session.scalars(select(Sektor).order_by(Sektor.nama)).all()


def calon_majelis():
    """Akun aktif pemilik permission jadwal.majelis (peran majelis, sekretaris, admin)."""
    return db.session.scalars(
        select(User).where(
            User.aktif.is_(True),
            User.roles.any(Role.permissions.any(Permission.kode == "jadwal.majelis")),
        ).order_by(User.nama_lengkap)
    ).all()


def batas_atas():
    return hari_ini() + timedelta(days=366 * 2)


def periksa_umum(form, sektor_ada):
    """Kolom yang sama untuk ibadah tunggal dan pola. -> (data, bersih, galat)."""
    data = {k: form.get(k, "").strip() for k in
            ("jenis", "judul", "tempat", "sektor_id", "jam_mulai", "jam_selesai", "catatan")}
    galat, bersih = [], {}
    if data["jenis"] not in JENIS:
        galat.append("Pilih jenis ibadah.")
    bersih["jenis"] = data["jenis"]
    if len(data["judul"]) > 120:
        galat.append("Judul maksimal 120 karakter.")
    if len(data["tempat"]) > 120:
        galat.append("Tempat maksimal 120 karakter.")
    if len(data["catatan"]) > 255:
        galat.append("Catatan maksimal 255 karakter.")
    bersih.update(judul=data["judul"], tempat=data["tempat"], catatan=data["catatan"])
    if data["sektor_id"]:
        if data["sektor_id"].isascii() and data["sektor_id"].isdigit() and int(data["sektor_id"]) in sektor_ada:
            bersih["sektor_id"] = int(data["sektor_id"])
        else:
            galat.append("Sektor tidak valid.")
    else:
        bersih["sektor_id"] = None
    mulai, selesai = baca_jam(data["jam_mulai"]), baca_jam(data["jam_selesai"])
    if mulai is None or selesai is None:
        galat.append("Jam mulai dan jam selesai harus diisi dengan format JJ:MM.")
    elif selesai <= mulai:
        galat.append("Jam selesai harus lebih akhir dari jam mulai.")
    bersih.update(jam_mulai=mulai, jam_selesai=selesai)
    return data, bersih, galat


def periksa_tanggal(teks, nama="Tanggal"):
    tgl = baca_tanggal(teks)
    if tgl is None:
        return None, f"{nama} tidak valid."
    if tgl < TGL_MIN:
        return None, f"{nama} terlalu lama."
    if tgl > batas_atas():
        return None, f"{nama} terlalu jauh ke depan (maksimal 2 tahun)."
    return tgl, None
