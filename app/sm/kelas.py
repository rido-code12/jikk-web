from flask import flash, redirect, render_template, request, url_for
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.auth.decorators import permission_required
from app.extensions import db
from app.models import KelasSM, PertemuanSM
from app.sm import bp
from app.sm.peserta import peserta

USIA_MAKS = 25


def _angka(teks):
    return int(teks) if teks.isascii() and teks.isdigit() and len(teks) <= 3 else None


def _baca(kelas_id=None):
    data = {k: request.form.get(k, "").strip() for k in ("nama", "usia_min", "usia_max")}
    galat = []
    if not data["nama"]:
        galat.append("Nama kelas wajib diisi.")
    elif len(data["nama"]) > 40:
        galat.append("Nama kelas maksimal 40 karakter.")
    else:
        q = select(KelasSM.id).where(KelasSM.nama == data["nama"])
        if kelas_id:
            q = q.where(KelasSM.id != kelas_id)
        if db.session.scalar(q):
            galat.append(f"Nama kelas '{data['nama']}' sudah dipakai.")
    lo, hi = _angka(data["usia_min"]), _angka(data["usia_max"])
    if lo is None or hi is None:
        galat.append("Usia minimum dan maksimum harus berupa bilangan bulat 0 atau lebih.")
    elif hi < lo:
        galat.append("Usia maksimum tidak boleh lebih kecil dari usia minimum.")
    elif hi > USIA_MAKS:
        galat.append(f"Usia maksimum tidak boleh lebih dari {USIA_MAKS} tahun.")
    else:
        q = select(KelasSM).where(KelasSM.usia_min <= hi, KelasSM.usia_max >= lo)
        if kelas_id:
            q = q.where(KelasSM.id != kelas_id)
        bentrok = db.session.scalars(q).first()
        if bentrok:
            galat.append(f"Rentang usia bertumpang tindih dengan kelas '{bentrok.nama}' "
                         f"({bentrok.usia_min}–{bentrok.usia_max} tahun).")
    return data, (data["nama"], lo, hi), galat


@bp.route("/kelas")
@permission_required("sm.view")
def kelas_list():
    jumlah = {}
    for _, _, k in peserta():
        if k:
            jumlah[k.id] = jumlah.get(k.id, 0) + 1
    daftar = db.session.scalars(select(KelasSM).order_by(KelasSM.usia_min)).all()
    return render_template("sm/kelas_list.html", daftar=daftar, jumlah=jumlah)


@bp.route("/kelas/tambah", methods=["GET", "POST"])
@permission_required("sm.manage")
def kelas_tambah():
    data = {"nama": "", "usia_min": "", "usia_max": ""}
    if request.method == "POST":
        data, (nama, lo, hi), galat = _baca()
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            try:
                db.session.add(KelasSM(nama=nama, usia_min=lo, usia_max=hi))
                db.session.commit()
                flash("Kelas ditambahkan.", "success")
                return redirect(url_for("sm.kelas_list"))
            except IntegrityError:
                db.session.rollback()
                flash(f"Nama kelas '{nama}' sudah dipakai.", "danger")
    return render_template("sm/kelas_form.html", judul="Tambah kelas", data=data)


@bp.route("/kelas/<int:kelas_id>/ubah", methods=["GET", "POST"])
@permission_required("sm.manage")
def kelas_ubah(kelas_id):
    kelas = db.get_or_404(KelasSM, kelas_id)
    data = {"nama": kelas.nama, "usia_min": str(kelas.usia_min), "usia_max": str(kelas.usia_max)}
    if request.method == "POST":
        data, (nama, lo, hi), galat = _baca(kelas.id)
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            try:
                kelas.nama, kelas.usia_min, kelas.usia_max = nama, lo, hi
                db.session.commit()
                flash("Kelas diperbarui.", "success")
                return redirect(url_for("sm.kelas_list"))
            except IntegrityError:
                db.session.rollback()
                flash(f"Nama kelas '{nama}' sudah dipakai.", "danger")
    return render_template("sm/kelas_form.html", judul="Ubah kelas", data=data)


@bp.post("/kelas/<int:kelas_id>/hapus")
@permission_required("sm.manage")
def kelas_hapus(kelas_id):
    kelas = db.get_or_404(KelasSM, kelas_id)
    pakai = db.session.scalar(select(func.count(PertemuanSM.id)).where(PertemuanSM.kelas_id == kelas.id))
    if pakai:
        flash(f"Kelas '{kelas.nama}' sudah punya {pakai} pertemuan dan tidak dapat dihapus. "
              "Ubah rentang usianya bila perlu.", "danger")
    else:
        db.session.delete(kelas)
        db.session.commit()
        flash("Kelas dihapus.", "success")
    return redirect(url_for("sm.kelas_list"))
