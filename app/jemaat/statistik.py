from datetime import date

from flask import render_template
from sqlalchemy import and_, case, func, select

from app.auth.decorators import permission_required
from app.extensions import db
from app.jemaat import bp
from app.models import Jemaat, KategoriJemaat, KeanggotaanOIG, Keluarga, Lokasi, Sektor
from app.models.jemaat import STATUS_NIKAH
from app.util import hari_ini

# Kelompok umur umum untuk gambaran demografi (bukan aturan batas umur OIG).
KELOMPOK_UMUR = [
    ("0–5 tahun", 0, 5), ("6–12 tahun", 6, 12), ("13–17 tahun", 13, 17),
    ("18–35 tahun", 18, 35), ("36–59 tahun", 36, 59), ("60 tahun ke atas", 60, 200),
]


def _umur(lahir, hari):
    return hari.year - lahir.year - ((hari.month, hari.day) < (lahir.month, lahir.day))


@bp.route("/statistik")
@permission_required("statistik.view")
def statistik():
    aktif = Jemaat.status == "aktif"

    def hitung(*kondisi):
        return db.session.scalar(select(func.count(Jemaat.id)).where(aktif, *kondisi))

    total_aktif = hitung()
    per_status = dict(
        db.session.execute(select(Jemaat.status, func.count(Jemaat.id)).group_by(Jemaat.status)).all()
    )
    per_jk = dict(
        db.session.execute(
            select(Jemaat.jenis_kelamin, func.count(Jemaat.id)).where(aktif).group_by(Jemaat.jenis_kelamin)
        ).all()
    )

    per_nikah = dict(
        db.session.execute(
            select(Jemaat.status_pernikahan, func.count(Jemaat.id)).where(aktif)
            .group_by(Jemaat.status_pernikahan)
        ).all()
    )
    baris_nikah = [(nama, per_nikah.get(kode, 0)) for kode, nama in STATUS_NIKAH]
    baris_nikah.append(("Belum diisi", per_nikah.get(None, 0)))

    # Kelompok umur dihitung di Python agar tidak bergantung pada fungsi tanggal MySQL.
    hari = hari_ini()
    kelompok = {nama: 0 for nama, _, _ in KELOMPOK_UMUR}
    tanpa_tgl = 0
    for (lahir,) in db.session.execute(select(Jemaat.tanggal_lahir).where(aktif)):
        if lahir is None:
            tanpa_tgl += 1
            continue
        umur = _umur(lahir, hari)
        for nama, lo, hi in KELOMPOK_UMUR:
            if lo <= umur <= hi:
                kelompok[nama] += 1
                break

    # Per OIG: satu orang bisa di beberapa OIG, jadi jumlahnya tidak dijumlahkan ke total.
    baris_oig = db.session.execute(
        select(
            KategoriJemaat.id,
            KategoriJemaat.nama,
            func.count(Jemaat.id),
            func.coalesce(
                func.sum(case((and_(Jemaat.id.is_not(None), KeanggotaanOIG.peran == "pengurus"), 1), else_=0)),
                0,
            ),
        )
        .select_from(KategoriJemaat)
        .outerjoin(KeanggotaanOIG, KeanggotaanOIG.kategori_id == KategoriJemaat.id)
        .outerjoin(Jemaat, and_(Jemaat.id == KeanggotaanOIG.jemaat_id, aktif))
        .group_by(KategoriJemaat.id, KategoriJemaat.kode, KategoriJemaat.nama)
        .order_by(KategoriJemaat.id)
    ).all()
    oig = [(oid, nama, int(jml), int(pengurus)) for oid, nama, jml, pengurus in baris_oig]
    tanpa_oig = hitung(~Jemaat.keanggotaan.any())

    # Per sektor (termasuk keluarga/jemaat yang belum punya sektor).
    per_sektor = db.session.execute(
        select(
            Sektor.nama,
            func.count(func.distinct(Keluarga.id)),
            func.count(Jemaat.id),
        )
        .select_from(Keluarga)
        .outerjoin(Sektor, Sektor.id == Keluarga.sektor_id)
        .outerjoin(Jemaat, and_(Jemaat.keluarga_id == Keluarga.id, aktif))
        .group_by(Sektor.id, Sektor.nama)
        .order_by(Sektor.nama)
    ).all()

    per_lokasi = db.session.execute(
        select(
            Sektor.nama, Lokasi.nama,
            func.count(func.distinct(Keluarga.id)),
            func.count(Jemaat.id),
        )
        .select_from(Keluarga)
        .join(Lokasi, Lokasi.id == Keluarga.lokasi_id)
        .join(Sektor, Sektor.id == Lokasi.sektor_id)
        .outerjoin(Jemaat, and_(Jemaat.keluarga_id == Keluarga.id, aktif))
        .group_by(Sektor.id, Sektor.nama, Lokasi.id, Lokasi.nama)
        .order_by(Sektor.nama, Lokasi.nama)
    ).all()

    return render_template(
        "jemaat/statistik.html",
        total_aktif=total_aktif,
        total_keluarga=db.session.scalar(select(func.count(Keluarga.id))),
        per_status=per_status,
        laki=per_jk.get("L", 0), perempuan=per_jk.get("P", 0),
        baptis=hitung(Jemaat.sudah_baptis.is_(True)),
        sidi=hitung(Jemaat.sudah_sidi.is_(True)),
        kelompok=kelompok, tanpa_tgl=tanpa_tgl, baris_nikah=baris_nikah,
        oig=oig, tanpa_oig=tanpa_oig,
        per_sektor=per_sektor, per_lokasi=per_lokasi,
    )
