"""Deteksi bentrok jadwal ibadah. Hanya ibadah yang tidak dibatalkan yang dihitung.

Dua jenis bentrok:
  * waktu   : dua ibadah pada tanggal yang sama dengan jam yang saling tumpang tindih;
  * pelayan : satu majelis ditugaskan pada dua ibadah yang jamnya saling tumpang tindih.
Bentrok hanya berupa peringatan (data tetap tersimpan); sekretaris yang memutuskan.
"""
from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload

from app.extensions import db
from app.models import Ibadah, TugasIbadah


def tumpang(a, b):
    return a.jam_mulai < b.jam_selesai and b.jam_mulai < a.jam_selesai


def boleh_serentak(a, b):
    """Ibadah keluarga di dua sektor berbeda lazim berlangsung serentak, jadi bukan bentrok."""
    return (a.jenis == "keluarga" and b.jenis == "keluarga"
            and a.sektor_id is not None and b.sektor_id is not None
            and a.sektor_id != b.sektor_id)


def ambil_rentang(awal: date, akhir: date, jenis: str | None = None):
    """Ibadah dengan tanggal awal <= t < akhir, lengkap dengan petugasnya."""
    q = (select(Ibadah).where(Ibadah.tanggal >= awal, Ibadah.tanggal < akhir)
         .options(selectinload(Ibadah.tugas).joinedload(TugasIbadah.user), joinedload(Ibadah.sektor))
         .order_by(Ibadah.tanggal, Ibadah.jam_mulai, Ibadah.id))
    if jenis:
        q = q.where(Ibadah.jenis == jenis)
    return db.session.scalars(q).unique().all()


def cari_bentrok(daftar):
    """-> (waktu, pelayan). waktu = [(a, b)], pelayan = [(a, b, user)], a lebih awal dari b."""
    per_hari = defaultdict(list)
    for i in daftar:
        if not i.batal:
            per_hari[i.tanggal].append(i)
    waktu, pelayan = [], []
    for xs in per_hari.values():
        xs.sort(key=lambda i: (i.jam_mulai, i.id))
        for n, a in enumerate(xs):
            petugas_a = {t.user_id for t in a.tugas}
            for b in xs[n + 1:]:
                if b.jam_mulai >= a.jam_selesai:
                    break  # terurut menurut jam mulai: yang berikutnya pun tidak menumpuk dengan a
                if not boleh_serentak(a, b):
                    waktu.append((a, b))
                for t in b.tugas:
                    if t.user_id in petugas_a:
                        pelayan.append((a, b, t.user))
    return waktu, pelayan


def tandai(daftar):
    """-> {id ibadah: {"waktu": [ibadah lain], "pelayan": [(user, ibadah lain)]}} hanya yang bentrok."""
    waktu, pelayan = cari_bentrok(daftar)
    hasil = defaultdict(lambda: {"waktu": [], "pelayan": []})
    for a, b in waktu:
        hasil[a.id]["waktu"].append(b)
        hasil[b.id]["waktu"].append(a)
    for a, b, user in pelayan:
        hasil[a.id]["pelayan"].append((user, b))
        hasil[b.id]["pelayan"].append((user, a))
    return dict(hasil)


def _jam(i):
    return f"{i.jam_mulai:%H:%M}–{i.jam_selesai:%H:%M}"


def peringatan(ibadah):
    """Kalimat peringatan bagi satu ibadah (kosong bila tidak bentrok); membaca dari basis data."""
    if ibadah.batal:
        return []
    hari = ambil_rentang(ibadah.tanggal, date.fromordinal(ibadah.tanggal.toordinal() + 1))
    info = tandai(hari).get(ibadah.id)
    if not info:
        return []
    teks = []
    for lain in info["waktu"]:
        teks.append(f"Jamnya bertumpuk dengan {lain.nama} ({_jam(lain)}).")
    for user, lain in info["pelayan"]:
        teks.append(f"{user.nama_lengkap} juga bertugas di {lain.nama} ({_jam(lain)}).")
    return teks
