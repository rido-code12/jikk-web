"""Data untuk dashboard. Setiap bagian hanya dihitung bila pengguna berhak melihatnya,
sehingga akun majelis tidak pernah menerima data pribadi jemaat."""
from datetime import timedelta

from sqlalchemy import exists, func, select
from sqlalchemy.orm import joinedload, selectinload

from app.aset.skor import BATAS_TINGGI, hitung
from app.extensions import db
from app.models import (
    Aset, ClusterRun, Ibadah, Jemaat, Keluarga, PertemuanSM, PresensiAnak, TugasGuruSM, TugasIbadah, Warta,
)
from app.ibadah.konflik import ambil_rentang, cari_bentrok
from app.sm.peserta import peserta
from app.util import hari_ini

NAMA_HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
NAMA_BULAN = ["", "Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
              "Agustus", "September", "Oktober", "November", "Desember"]


def tanggal_indonesia(d):
    return f"{NAMA_HARI[d.weekday()]}, {d.day} {NAMA_BULAN[d.month]} {d.year}"


def minggu_berikutnya(hari):
    """Tanggal Minggu terdekat (hari ini bila hari ini Minggu)."""
    return hari + timedelta(days=(6 - hari.weekday()) % 7)


def ulang_tahun(hari, jendela=7, maks=8):
    baris = db.session.execute(
        select(Jemaat.nama_lengkap, Jemaat.tanggal_lahir)
        .where(Jemaat.status == "aktif", Jemaat.tanggal_lahir.is_not(None))
    ).all()
    hasil = []
    for nama, lahir in baris:
        for tahun in (hari.year, hari.year + 1):
            try:
                ultah = lahir.replace(year=tahun)
            except ValueError:  # 29 Februari di tahun biasa dirayakan 28 Februari
                ultah = lahir.replace(year=tahun, day=28)
            if hari <= ultah <= hari + timedelta(days=jendela - 1):
                hasil.append((ultah, nama, tahun - lahir.year))
                break
    hasil.sort(key=lambda x: (x[0], x[1].lower()))
    return hasil[:maks], len(hasil)


def pertemuan_belum_presensi(user, hari):
    ada_presensi = exists().where(PresensiAnak.pertemuan_id == PertemuanSM.id)
    q = (select(PertemuanSM).where(PertemuanSM.tanggal <= hari, PertemuanSM.tanggal >= hari - timedelta(days=30),
                                   ~ada_presensi)
         .options(joinedload(PertemuanSM.kelas)).order_by(PertemuanSM.tanggal.desc(), PertemuanSM.id))
    if not user.has_permission("sm.manage"):  # guru hanya melihat pertemuan yang ditugaskan kepadanya
        q = q.where(exists().where(TugasGuruSM.pertemuan_id == PertemuanSM.id, TugasGuruSM.user_id == user.id))
    return db.session.scalars(q).unique().all()


def jadwal_sm(hari, hari_ke_depan=14, maks=6):
    return db.session.scalars(
        select(PertemuanSM)
        .where(PertemuanSM.tanggal >= hari, PertemuanSM.tanggal <= hari + timedelta(days=hari_ke_depan))
        .options(joinedload(PertemuanSM.kelas), selectinload(PertemuanSM.guru).joinedload(TugasGuruSM.user))
        .order_by(PertemuanSM.tanggal, PertemuanSM.kelas_id).limit(maks)
    ).unique().all()


def kumpulkan(user):
    hari = hari_ini()
    can = user.has_permission
    d = {"hari": hari, "tanggal": tanggal_indonesia(hari), "tindakan": [], "tile": [], "bagian": {}}

    # ---------------- jemaat
    if can("jemaat.view"):
        jemaat_aktif = db.session.scalar(select(func.count(Jemaat.id)).where(Jemaat.status == "aktif"))
        kk = db.session.scalar(select(func.count(Keluarga.id)))
        bertitik = db.session.scalar(select(func.count(Keluarga.id)).where(
            Keluarga.latitude.is_not(None), Keluarga.longitude.is_not(None)))
        d["tile"] += [
            {"judul": "Jemaat aktif", "nilai": jemaat_aktif, "url": ("jemaat.anggota_list", {})},
            {"judul": "Keluarga", "nilai": kk, "url": ("jemaat.keluarga_list", {}),
             "ket": f"{bertitik} sudah bertitik" if kk else ""},
        ]
        if can("jemaat.manage") and kk - bertitik > 0:
            d["tindakan"].append({"teks": "Keluarga belum memiliki titik koordinat", "jumlah": kk - bertitik,
                                  "url": ("jemaat.koordinat", {})})
        d["bagian"]["ultah"], d["ultah_total"] = ulang_tahun(hari)
    # ---------------- warta
    if can("warta.manage") or can("warta.publish"):
        ming = minggu_berikutnya(hari)
        w = db.session.scalar(select(Warta).where(Warta.tanggal_ibadah == ming).order_by(Warta.id.desc()))
        d["minggu"] = ming
        if w is None and can("warta.manage"):
            d["tindakan"].append({"teks": f"Warta ibadah {tanggal_indonesia(ming)} belum dibuat", "jumlah": None,
                                  "url": ("warta.kelola_baru", {})})
        elif w is not None and w.status == "draf":
            d["tindakan"].append({"teks": f"Warta ibadah {tanggal_indonesia(ming)} masih draf", "jumlah": None,
                                  "url": ("warta.kelola_ubah", {"warta_id": w.id})})
        d["bagian"]["warta"] = db.session.scalars(
            select(Warta).order_by(Warta.tanggal_ibadah.desc(), Warta.id.desc()).limit(3)).all()
    # ---------------- sekolah minggu
    if can("sm.view"):
        d["tile"].append({"judul": "Anak Sekolah Minggu", "nilai": len(peserta(hari)), "url": ("sm.anak_list", {})})
        d["bagian"]["jadwal_sm"] = jadwal_sm(hari)
        if can("sm.presensi") or can("sm.manage"):
            belum = pertemuan_belum_presensi(user, hari)
            if belum:
                d["tindakan"].append({"teks": "Pertemuan Sekolah Minggu belum diisi presensinya (30 hari terakhir)",
                                      "jumlah": len(belum),
                                      "url": ("sm.presensi_form", {"pertemuan_id": belum[0].id})})
            d["bagian"]["belum_presensi"] = belum[:5]
    # ---------------- jadwal ibadah dan majelis
    if can("jadwal.view") or can("jadwal.majelis"):
        ke_depan = ambil_rentang(hari, hari + timedelta(days=30))
        if can("jadwal.view"):
            d["bagian"]["ibadah"] = [i for i in ke_depan if not i.batal and i.tanggal <= hari + timedelta(days=14)][:6]
        if can("jadwal.majelis"):
            d["bagian"]["tugas_saya"] = [
                (i, t) for i in ke_depan if not i.batal for t in i.tugas if t.user_id == user.id][:5]
        if can("jadwal.manage"):
            waktu, pelayan = cari_bentrok(ke_depan)
            if waktu or pelayan:
                d["tindakan"].append({"teks": "Jadwal ibadah bentrok dalam 30 hari ke depan",
                                      "jumlah": len(waktu) + len(pelayan), "url": ("ibadah.bentrok", {})})
            tanpa_petugas = [i for i in ke_depan if not i.batal and not i.tugas and i.jenis == "minggu"
                             and i.tanggal <= hari + timedelta(days=14)]
            if tanpa_petugas:
                d["tindakan"].append({"teks": "Ibadah Minggu 14 hari ke depan belum ada petugasnya",
                                      "jumlah": len(tanpa_petugas),
                                      "url": ("ibadah.majelis", {"bulan": tanpa_petugas[0].tanggal.strftime("%Y-%m")})})
    # ---------------- aset
    if can("aset.view"):
        diajukan = db.session.scalar(select(func.count(Aset.id)).where(Aset.status == "diajukan"))
        disahkan = db.session.scalars(
            select(Aset).where(Aset.status == "disahkan").options(joinedload(Aset.kategori), selectinload(Aset.riwayat))
        ).all()
        skor = sorted(((a, hitung(a)) for a in disahkan), key=lambda x: (-x[1].total, x[0].kode_barang))
        tinggi = [(a, s) for a, s in skor if s.total >= BATAS_TINGGI]
        d["tile"] += [
            {"judul": "Aset disahkan", "nilai": len(disahkan), "url": ("aset.daftar", {})},
            {"judul": "Prioritas pemeliharaan tinggi", "nilai": len(tinggi), "url": ("aset.ringkasan", {}),
             "peringatan": bool(tinggi)},
        ]
        d["bagian"]["aset_tinggi"] = tinggi[:5]
        if can("aset.approve") and diajukan:
            d["tindakan"].append({"teks": "Aset menunggu pengesahan", "jumlah": diajukan,
                                  "url": ("aset.daftar", {"status": "diajukan"})})
    # ---------------- cluster
    if can("cluster.view"):
        d["bagian"]["cluster"] = db.session.scalar(select(ClusterRun).order_by(ClusterRun.id.desc()).limit(1))
    return d
