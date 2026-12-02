from flask import render_template, request
from flask_login import current_user
from sqlalchemy import func, or_, select
from sqlalchemy.orm import contains_eager, selectinload

from app.auth.decorators import permission_required
from app.extensions import db
from app.jemaat import bp
from app.models import Jemaat, KategoriJemaat, KeanggotaanOIG, Keluarga, Sektor
from app.models.jemaat import JENIS_KELAMIN, STATUS, STATUS_NIKAH

PER_HALAMAN = 25


def _angka(teks):
    return int(teks) if teks.isascii() and teks.isdigit() else None


@bp.route("/anggota")
@permission_required("jemaat.view")
def anggota_list():
    q = request.args.get("q", "").strip()
    sektor = request.args.get("sektor", "").strip()
    oig = request.args.get("oig", "").strip()
    # Tanpa parameter status -> tampilkan yang aktif. Pilihan "Semua" mengirim status="".
    status = request.args.get("status", "aktif").strip()
    baptis = request.args.get("baptis", "").strip()
    sidi = request.args.get("sidi", "").strip()
    jk = request.args.get("jk", "").strip()
    nikah = request.args.get("nikah", "").strip()
    halaman = request.args.get("page", 1, type=int)

    kondisi = []
    if q:
        pola = [Jemaat.nama_lengkap.contains(q, autoescape=True)]
        # NIK hanya boleh dicari oleh yang berhak melihatnya (kalau tidak, pencarian
        # NIK bisa dipakai untuk menebak apakah suatu NIK terdaftar).
        if current_user.has_permission("jemaat.sensitive"):
            pola.append(Jemaat.nik.contains(q, autoescape=True))
        kondisi.append(or_(*pola))

    if sektor == "0":
        kondisi.append(Keluarga.sektor_id.is_(None))
    elif _angka(sektor) is not None:
        kondisi.append(Keluarga.sektor_id == _angka(sektor))

    if oig == "0":
        kondisi.append(~Jemaat.keanggotaan.any())
    elif _angka(oig) is not None:
        kondisi.append(Jemaat.keanggotaan.any(KeanggotaanOIG.kategori_id == _angka(oig)))

    if status in dict(STATUS):
        kondisi.append(Jemaat.status == status)
    else:
        status = ""
    if baptis in ("ya", "tidak"):
        kondisi.append(Jemaat.sudah_baptis.is_(baptis == "ya"))
    else:
        baptis = ""
    if sidi in ("ya", "tidak"):
        kondisi.append(Jemaat.sudah_sidi.is_(sidi == "ya"))
    else:
        sidi = ""
    if jk in dict(JENIS_KELAMIN):
        kondisi.append(Jemaat.jenis_kelamin == jk)
    else:
        jk = ""

    if nikah == "kosong":
        kondisi.append(Jemaat.status_pernikahan.is_(None))
    elif nikah in dict(STATUS_NIKAH):
        kondisi.append(Jemaat.status_pernikahan == nikah)
    else:
        nikah = ""

    total = db.session.scalar(
        select(func.count(Jemaat.id)).join(Jemaat.keluarga).where(*kondisi)
    )
    total_halaman = max(1, -(-total // PER_HALAMAN))
    halaman = max(1, min(halaman, total_halaman))

    daftar = db.session.scalars(
        select(Jemaat)
        .join(Jemaat.keluarga)
        .outerjoin(Keluarga.sektor)
        .where(*kondisi)
        .options(
            contains_eager(Jemaat.keluarga).contains_eager(Keluarga.sektor),
            contains_eager(Jemaat.keluarga).joinedload(Keluarga.lokasi),
            selectinload(Jemaat.keanggotaan).joinedload(KeanggotaanOIG.kategori),
        )
        .order_by(Jemaat.nama_lengkap, Jemaat.id)
        .limit(PER_HALAMAN)
        .offset((halaman - 1) * PER_HALAMAN)
    ).all()

    params = {"q": q, "sektor": sektor, "oig": oig, "status": status,
              "baptis": baptis, "sidi": sidi, "jk": jk, "nikah": nikah}
    return render_template(
        "jemaat/anggota_list.html",
        daftar=daftar, total=total, halaman=halaman, total_halaman=total_halaman,
        params=params,
        daftar_sektor=db.session.scalars(select(Sektor).order_by(Sektor.nama)).all(),
        daftar_oig=db.session.scalars(select(KategoriJemaat).order_by(KategoriJemaat.id)).all(),
        STATUS=STATUS, JENIS_KELAMIN=JENIS_KELAMIN, STATUS_NIKAH=STATUS_NIKAH,
    )
