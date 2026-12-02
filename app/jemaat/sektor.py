from flask import flash, redirect, render_template, request, url_for
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.auth.decorators import permission_required
from app.extensions import db
from app.jemaat import bp
from app.models import Keluarga, Lokasi, Sektor


def _baca_form():
    nama = request.form.get("nama", "").strip()
    keterangan = request.form.get("keterangan", "").strip()
    galat = []
    if not nama:
        galat.append("Nama sektor wajib diisi.")
    elif len(nama) > 80:
        galat.append("Nama sektor maksimal 80 karakter.")
    if len(keterangan) > 200:
        galat.append("Keterangan maksimal 200 karakter.")
    return nama, keterangan, galat


@bp.route("/sektor")
@permission_required("jemaat.view")
def sektor_list():
    jumlah = (
        select(func.count(Keluarga.id))
        .where(Keluarga.sektor_id == Sektor.id)
        .correlate(Sektor)
        .scalar_subquery()
    )
    baris = db.session.execute(select(Sektor, jumlah).order_by(Sektor.nama)).all()
    jml_lokasi = (
        select(func.count(Keluarga.id))
        .where(Keluarga.lokasi_id == Lokasi.id)
        .correlate(Lokasi)
        .scalar_subquery()
    )
    lokasi = db.session.execute(
        select(Lokasi, jml_lokasi).options(joinedload(Lokasi.sektor))
        .join(Lokasi.sektor).order_by(Sektor.nama, Lokasi.nama)
    ).all()
    return render_template(
        "jemaat/sektor_list.html", baris=baris, lokasi=lokasi,
        daftar_sektor=[s for s, _j in baris],
    )


@bp.route("/sektor/tambah", methods=["POST"])
@permission_required("jemaat.manage")
def sektor_tambah():
    nama, keterangan, galat = _baca_form()
    if not galat and db.session.scalar(select(Sektor).where(Sektor.nama == nama)):
        galat.append(f"Sektor '{nama}' sudah ada.")
    if galat:
        for g in galat:
            flash(g, "danger")
        return redirect(url_for("jemaat.sektor_list"))
    try:
        db.session.add(Sektor(nama=nama, keterangan=keterangan))
        db.session.commit()
        flash(f"Sektor '{nama}' ditambahkan.", "success")
    except IntegrityError:
        db.session.rollback()
        flash(f"Sektor '{nama}' sudah ada.", "danger")
    return redirect(url_for("jemaat.sektor_list"))


@bp.route("/sektor/<int:sektor_id>/ubah", methods=["GET", "POST"])
@permission_required("jemaat.manage")
def sektor_ubah(sektor_id):
    sektor = db.get_or_404(Sektor, sektor_id)
    nama, keterangan = sektor.nama, sektor.keterangan
    if request.method == "POST":
        nama, keterangan, galat = _baca_form()
        if not galat and db.session.scalar(
            select(Sektor).where(Sektor.nama == nama, Sektor.id != sektor.id)
        ):
            galat.append(f"Sektor '{nama}' sudah ada.")
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            try:
                sektor.nama = nama
                sektor.keterangan = keterangan
                db.session.commit()
                flash("Perubahan disimpan.", "success")
                return redirect(url_for("jemaat.sektor_list"))
            except IntegrityError:
                db.session.rollback()
                flash(f"Sektor '{nama}' sudah ada.", "danger")
    return render_template(
        "jemaat/sektor_ubah.html", sektor=sektor, nama=nama, keterangan=keterangan
    )


@bp.route("/sektor/<int:sektor_id>/hapus", methods=["POST"])
@permission_required("jemaat.manage")
def sektor_hapus(sektor_id):
    sektor = db.get_or_404(Sektor, sektor_id)
    jumlah = db.session.scalar(
        select(func.count(Keluarga.id)).where(Keluarga.sektor_id == sektor.id)
    )
    if db.session.scalar(select(func.count(Lokasi.id)).where(Lokasi.sektor_id == sektor.id)):
        flash(f"Sektor '{sektor.nama}' masih memiliki lokasi. Pindahkan atau hapus lokasinya dulu.",
              "danger")
    elif jumlah:
        flash(
            f"Sektor '{sektor.nama}' masih dipakai {jumlah} keluarga. "
            "Pindahkan keluarga tersebut dulu.",
            "danger",
        )
    else:
        db.session.delete(sektor)
        db.session.commit()
        flash(f"Sektor '{sektor.nama}' dihapus.", "success")
    return redirect(url_for("jemaat.sektor_list"))


# ---------------------------------------------------------------- lokasi
def _baca_lokasi():
    nama = request.form.get("nama", "").strip()
    teks = request.form.get("sektor_id", "").strip()
    galat, sektor = [], None
    if not nama:
        galat.append("Nama lokasi wajib diisi.")
    elif len(nama) > 80:
        galat.append("Nama lokasi maksimal 80 karakter.")
    if teks.isascii() and teks.isdigit():
        sektor = db.session.get(Sektor, int(teks))
    if sektor is None:
        galat.append("Pilih sektor untuk lokasi ini.")
    return nama, sektor, galat


@bp.route("/lokasi/tambah", methods=["POST"])
@permission_required("jemaat.manage")
def lokasi_tambah():
    nama, sektor, galat = _baca_lokasi()
    if not galat and db.session.scalar(select(Lokasi).where(Lokasi.nama == nama)):
        galat.append(f"Lokasi '{nama}' sudah ada.")
    if galat:
        for g in galat:
            flash(g, "danger")
        return redirect(url_for("jemaat.sektor_list"))
    try:
        db.session.add(Lokasi(nama=nama, sektor_id=sektor.id))
        db.session.commit()
        flash(f"Lokasi '{nama}' ditambahkan ke {sektor.nama}.", "success")
    except IntegrityError:
        db.session.rollback()
        flash(f"Lokasi '{nama}' sudah ada.", "danger")
    return redirect(url_for("jemaat.sektor_list"))


@bp.route("/lokasi/<int:lokasi_id>/ubah", methods=["GET", "POST"])
@permission_required("jemaat.manage")
def lokasi_ubah(lokasi_id):
    lokasi = db.get_or_404(Lokasi, lokasi_id)
    nama, sektor_id = lokasi.nama, str(lokasi.sektor_id)
    if request.method == "POST":
        nama, sektor, galat = _baca_lokasi()
        sektor_id = request.form.get("sektor_id", "")
        if not galat and db.session.scalar(
            select(Lokasi).where(Lokasi.nama == nama, Lokasi.id != lokasi.id)
        ):
            galat.append(f"Lokasi '{nama}' sudah ada.")
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            try:
                lokasi.nama = nama
                lokasi.sektor_id = sektor.id
                # keluarga di lokasi ini ikut pindah sektor agar tetap searah
                db.session.execute(
                    update(Keluarga).where(Keluarga.lokasi_id == lokasi.id).values(sektor_id=sektor.id)
                )
                db.session.commit()
                flash("Perubahan disimpan.", "success")
                return redirect(url_for("jemaat.sektor_list"))
            except IntegrityError:
                db.session.rollback()
                flash(f"Lokasi '{nama}' sudah ada.", "danger")
    return render_template(
        "jemaat/lokasi_ubah.html", lokasi=lokasi, nama=nama, sektor_id=sektor_id,
        daftar_sektor=db.session.scalars(select(Sektor).order_by(Sektor.nama)).all(),
    )


@bp.route("/lokasi/<int:lokasi_id>/hapus", methods=["POST"])
@permission_required("jemaat.manage")
def lokasi_hapus(lokasi_id):
    lokasi = db.get_or_404(Lokasi, lokasi_id)
    jumlah = db.session.scalar(
        select(func.count(Keluarga.id)).where(Keluarga.lokasi_id == lokasi.id)
    )
    if jumlah:
        flash(f"Lokasi '{lokasi.nama}' masih dipakai {jumlah} keluarga. Pindahkan keluarga tersebut dulu.",
              "danger")
    else:
        nama = lokasi.nama
        db.session.delete(lokasi)
        db.session.commit()
        flash(f"Lokasi '{nama}' dihapus.", "success")
    return redirect(url_for("jemaat.sektor_list"))
