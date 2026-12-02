from datetime import timedelta

from flask import abort, flash, redirect, render_template, request, url_for
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.auth.decorators import permission_required
from app.extensions import db
from app.ibadah import bp
from app.ibadah.bantu import JENIS, NAMA_HARI, daftar_sektor, periksa_tanggal, periksa_umum
from app.ibadah.konflik import ambil_rentang, cari_bentrok
from app.models import Ibadah, PolaIbadah
from app.models.ibadah import JENIS_IBADAH
from app.util import hari_ini

HORIZON_DEFAULT = 56  # hari


def tanggal_pola(pola, sampai, dari=None):
    """Tanggal-tanggal pelaksanaan pola dari `dari` (default hari ini) sampai `sampai`."""
    d = max(pola.mulai, dari or hari_ini())
    akhir = min(sampai, pola.sampai) if pola.sampai else sampai
    d += timedelta(days=(pola.hari - d.weekday()) % 7)
    while d <= akhir:
        yield d
        d += timedelta(days=7)


def buat_dari_pola(pola, sampai):
    """Buat baris Ibadah yang belum ada untuk pola ini. Baris yang sudah ada (termasuk yang sudah
    diubah atau dibatalkan) dibiarkan apa adanya. -> (jumlah dibuat, daftar tanggal baru)."""
    tanggal = list(tanggal_pola(pola, sampai))
    if not tanggal:
        return 0, []
    ada = set(db.session.scalars(
        select(Ibadah.tanggal).where(Ibadah.pola_id == pola.id, Ibadah.tanggal.in_(tanggal))))
    baru = [t for t in tanggal if t not in ada]
    for t in baru:
        db.session.add(Ibadah(
            tanggal=t, jam_mulai=pola.jam_mulai, jam_selesai=pola.jam_selesai, jenis=pola.jenis,
            judul=pola.judul, tempat=pola.tempat, sektor_id=pola.sektor_id, pola_id=pola.id))
    db.session.commit()
    return len(baru), baru


@bp.route("/pola")
@permission_required("jadwal.view")
def pola_list():
    polas = db.session.scalars(
        select(PolaIbadah).options(selectinload(PolaIbadah.sektor))
        .order_by(PolaIbadah.hari, PolaIbadah.jam_mulai, PolaIbadah.id)
    ).all()
    jumlah = dict(db.session.execute(
        select(Ibadah.pola_id, func.count(Ibadah.id)).where(Ibadah.pola_id.is_not(None))
        .group_by(Ibadah.pola_id)
    ).all())
    baris = [(p, jumlah.get(p.id, 0)) for p in polas]
    hari = hari_ini()
    return render_template("ibadah/pola_list.html", baris=baris, JENIS=JENIS, NAMA_HARI=NAMA_HARI,
                           hari=hari, usul=hari + timedelta(days=HORIZON_DEFAULT))


def _form_pola(data, pola=None):
    return render_template(
        "ibadah/pola_form.html", data=data, pola=pola, JENIS_IBADAH=JENIS_IBADAH,
        daftar_sektor=daftar_sektor(), NAMA_HARI=NAMA_HARI,
        judul="Ubah pola ibadah" if pola else "Pola ibadah baru",
    )


def _baca_pola(pola=None):
    sektor_ada = {s.id for s in daftar_sektor()}
    data, bersih, galat = periksa_umum(request.form, sektor_ada)
    data["hari"] = request.form.get("hari", "").strip()
    data["mulai"] = request.form.get("mulai", "").strip()
    data["sampai"] = request.form.get("sampai", "").strip()
    if data["hari"] in {str(n) for n in range(7)}:
        bersih["hari"] = int(data["hari"])
    else:
        galat.append("Pilih hari.")
    mulai, g = periksa_tanggal(data["mulai"], "Tanggal mulai")
    if g:
        galat.append(g)
    bersih["mulai"] = mulai
    if data["sampai"]:
        sampai, g = periksa_tanggal(data["sampai"], "Tanggal akhir")
        if g:
            galat.append(g)
        elif mulai and sampai < mulai:
            galat.append("Tanggal akhir tidak boleh sebelum tanggal mulai.")
        bersih["sampai"] = sampai
    else:
        bersih["sampai"] = None
    bersih.pop("catatan", None)  # pola tidak punya catatan
    return data, bersih, galat


@bp.route("/pola/baru", methods=["GET", "POST"])
@permission_required("jadwal.manage")
def pola_baru():
    data = {"jenis": "minggu", "judul": "", "tempat": "", "sektor_id": "", "jam_mulai": "08:00",
            "jam_selesai": "10:00", "hari": "6", "mulai": hari_ini().isoformat(), "sampai": ""}
    if request.method == "POST":
        data, bersih, galat = _baca_pola()
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            p = PolaIbadah(**bersih)
            db.session.add(p)
            db.session.commit()
            n, _ = buat_dari_pola(p, hari_ini() + timedelta(days=HORIZON_DEFAULT))
            flash(f"Pola disimpan dan {n} jadwal untuk {HORIZON_DEFAULT // 7} minggu ke depan dibuat.", "success")
            return redirect(url_for("ibadah.pola_list"))
    return _form_pola(data)


def _pola(pola_id):
    p = db.session.get(PolaIbadah, pola_id)
    if p is None:
        abort(404)
    return p


@bp.route("/pola/<int:pola_id>/ubah", methods=["GET", "POST"])
@permission_required("jadwal.manage")
def pola_ubah(pola_id):
    p = _pola(pola_id)
    data = {"jenis": p.jenis, "judul": p.judul, "tempat": p.tempat, "sektor_id": str(p.sektor_id or ""),
            "jam_mulai": f"{p.jam_mulai:%H:%M}", "jam_selesai": f"{p.jam_selesai:%H:%M}",
            "hari": str(p.hari), "mulai": p.mulai.isoformat(),
            "sampai": p.sampai.isoformat() if p.sampai else ""}
    if request.method == "POST":
        data, bersih, galat = _baca_pola(p)
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            for k, v in bersih.items():
                setattr(p, k, v)
            db.session.commit()
            flash("Pola disimpan. Perubahan berlaku untuk jadwal yang dibuat berikutnya; "
                  "jadwal yang sudah ada tidak diubah.", "success")
            return redirect(url_for("ibadah.pola_list"))
    return _form_pola(data, p)


@bp.route("/pola/<int:pola_id>/buat", methods=["POST"])
@permission_required("jadwal.manage")
def pola_buat(pola_id):
    p = _pola(pola_id)
    sampai, g = periksa_tanggal(request.form.get("sampai", "").strip(), "Tanggal")
    if g:
        flash(g, "danger")
    elif sampai < hari_ini():
        flash("Tanggal akhir sudah lewat.", "danger")
    elif sampai > hari_ini() + timedelta(days=366):
        flash("Jadwal hanya dapat dibuat sampai 1 tahun ke depan.", "danger")
    else:
        try:
            n, baru = buat_dari_pola(p, sampai)
        except IntegrityError:
            db.session.rollback()
            flash("Jadwal baru saja dibuat orang lain. Muat ulang halaman.", "danger")
        else:
            if n:
                flash(f"{n} jadwal dibuat sampai {sampai:%d-%m-%Y}.", "success")
                waktu, _ = cari_bentrok(ambil_rentang(min(baru), max(baru) + timedelta(days=1)))
                if waktu:
                    flash(f"{len(waktu)} pasangan ibadah bentrok pada tanggal yang baru dibuat. "
                          "Lihat menu Bentrok.", "warning")
            else:
                flash("Tidak ada jadwal baru: semua tanggal sampai batas itu sudah ada.", "info")
    return redirect(url_for("ibadah.pola_list"))


@bp.route("/pola/<int:pola_id>/hapus", methods=["POST"])
@permission_required("jadwal.manage")
def pola_hapus(pola_id):
    p = _pola(pola_id)
    db.session.delete(p)
    db.session.commit()
    flash("Pola dihapus. Jadwal yang sudah dibuat tetap ada.", "success")
    return redirect(url_for("ibadah.pola_list"))
