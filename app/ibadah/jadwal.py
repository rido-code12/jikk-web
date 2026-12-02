from datetime import date, timedelta

from flask import abort, flash, redirect, render_template, request, url_for
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, selectinload

from app.auth.decorators import permission_required
from app.extensions import db
from app.ibadah import bp
from app.ibadah.bantu import (JENIS, NAMA_HARI, calon_majelis, daftar_sektor, periksa_tanggal,
                              periksa_umum)
from app.ibadah.konflik import ambil_rentang, cari_bentrok, peringatan, tandai
from app.models import Ibadah, TugasIbadah
from app.models.ibadah import JENIS_IBADAH, PERAN_TUGAS
from app.sm.jadwal import NAMA_BULAN, _bulan
from app.util import hari_ini

PERAN = dict(PERAN_TUGAS)


def _ambil(ibadah_id):
    i = db.session.scalar(
        select(Ibadah).where(Ibadah.id == ibadah_id)
        .options(selectinload(Ibadah.tugas).joinedload(TugasIbadah.user), joinedload(Ibadah.sektor))
    )
    if i is None:
        abort(404)
    return i


def _kabari(ibadah):
    for teks in peringatan(ibadah):
        flash(f"Bentrok: {ibadah.nama} {ibadah.tanggal:%d-%m-%Y} — {teks}", "warning")


@bp.route("/")
@permission_required("jadwal.view")
def jadwal_list():
    t, b = _bulan(request.args.get("bulan", ""))
    jenis = request.args.get("jenis", "")
    jenis = jenis if jenis in JENIS else ""
    awal = date(t, b, 1)
    akhir = date(t + (b == 12), b % 12 + 1, 1)
    # bentrok dihitung dari SEMUA jenis agar tetap terlihat saat daftar disaring
    semua = ambil_rentang(awal, akhir)
    info = tandai(semua)
    baris = [i for i in semua if not jenis or i.jenis == jenis]
    per_tanggal = {}
    for i in baris:
        per_tanggal.setdefault(i.tanggal, []).append(i)
    return render_template(
        "ibadah/jadwal.html", per_tanggal=per_tanggal, info=info, jenis=jenis, bulan=f"{t:04d}-{b:02d}",
        judul_bulan=f"{NAMA_BULAN[b]} {t}", sebelum=(awal - timedelta(days=1)).strftime("%Y-%m"),
        sesudah=akhir.strftime("%Y-%m"), JENIS_IBADAH=JENIS_IBADAH, NAMA_HARI=NAMA_HARI,
        jumlah_bentrok=len(info), hari=hari_ini(),
    )


@bp.route("/bentrok")
@permission_required("jadwal.view")
def bentrok():
    hari = hari_ini()
    akhir = hari + timedelta(days=90)
    daftar = ambil_rentang(hari, akhir)
    waktu, pelayan = cari_bentrok(daftar)
    return render_template("ibadah/bentrok.html", waktu=waktu, pelayan=pelayan, hari=hari, akhir=akhir,
                           NAMA_HARI=NAMA_HARI)


def _form_ibadah(data, ibadah=None):
    return render_template(
        "ibadah/form.html", data=data, ibadah=ibadah, JENIS_IBADAH=JENIS_IBADAH,
        daftar_sektor=daftar_sektor(), judul="Ubah ibadah" if ibadah else "Ibadah baru",
    )


@bp.route("/baru", methods=["GET", "POST"])
@permission_required("jadwal.manage")
def baru():
    data = {"jenis": request.args.get("jenis", ""), "judul": "", "tempat": "", "sektor_id": "",
            "jam_mulai": "08:00", "jam_selesai": "10:00", "catatan": "",
            "tanggal": request.args.get("tanggal", "")}
    if request.method == "POST":
        sektor_ada = {s.id for s in daftar_sektor()}
        data, bersih, galat = periksa_umum(request.form, sektor_ada)
        data["tanggal"] = request.form.get("tanggal", "").strip()
        tgl, g = periksa_tanggal(data["tanggal"])
        if g:
            galat.append(g)
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            i = Ibadah(tanggal=tgl, **bersih)
            db.session.add(i)
            db.session.commit()
            flash("Ibadah ditambahkan.", "success")
            _kabari(_ambil(i.id))
            return redirect(url_for("ibadah.detail", ibadah_id=i.id))
    return _form_ibadah(data)


@bp.route("/<int:ibadah_id>")
@permission_required("jadwal.view")
def detail(ibadah_id):
    i = _ambil(ibadah_id)
    hari = ambil_rentang(i.tanggal, i.tanggal + timedelta(days=1))
    info = tandai(hari).get(i.id, {"waktu": [], "pelayan": []})
    dipakai = {t.user_id for t in i.tugas}
    return render_template(
        "ibadah/detail.html", i=i, info=info, PERAN_TUGAS=PERAN_TUGAS, PERAN=PERAN, JENIS=JENIS,
        NAMA_HARI=NAMA_HARI, calon=[u for u in calon_majelis() if u.id not in dipakai],
    )


@bp.route("/<int:ibadah_id>/ubah", methods=["GET", "POST"])
@permission_required("jadwal.manage")
def ubah(ibadah_id):
    i = _ambil(ibadah_id)
    data = {"jenis": i.jenis, "judul": i.judul, "tempat": i.tempat,
            "sektor_id": str(i.sektor_id or ""), "jam_mulai": f"{i.jam_mulai:%H:%M}",
            "jam_selesai": f"{i.jam_selesai:%H:%M}", "catatan": i.catatan,
            "tanggal": i.tanggal.isoformat()}
    if request.method == "POST":
        sektor_ada = {s.id for s in daftar_sektor()}
        data, bersih, galat = periksa_umum(request.form, sektor_ada)
        data["tanggal"] = request.form.get("tanggal", "").strip()
        tgl, g = periksa_tanggal(data["tanggal"])
        if g:
            galat.append(g)
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            for k, v in bersih.items():
                setattr(i, k, v)
            i.tanggal = tgl
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                flash("Ibadah dari pola yang sama sudah ada pada tanggal itu.", "danger")
                return _form_ibadah(data, i)
            flash("Perubahan disimpan.", "success")
            _kabari(_ambil(i.id))
            return redirect(url_for("ibadah.detail", ibadah_id=i.id))
    return _form_ibadah(data, i)


@bp.route("/<int:ibadah_id>/batal", methods=["POST"])
@permission_required("jadwal.manage")
def batal(ibadah_id):
    i = _ambil(ibadah_id)
    i.batal = not i.batal
    db.session.commit()
    if i.batal:
        flash("Ibadah dibatalkan. Jadwal tetap tercatat dan tidak dihitung sebagai bentrok.", "success")
    else:
        flash("Ibadah diaktifkan kembali.", "success")
        _kabari(_ambil(i.id))
    return redirect(url_for("ibadah.detail", ibadah_id=i.id))


@bp.route("/<int:ibadah_id>/hapus", methods=["POST"])
@permission_required("jadwal.manage")
def hapus(ibadah_id):
    i = _ambil(ibadah_id)
    bulan = i.tanggal.strftime("%Y-%m")
    db.session.delete(i)
    db.session.commit()
    flash("Ibadah dihapus.", "success")
    return redirect(url_for("ibadah.jadwal_list", bulan=bulan))


@bp.route("/<int:ibadah_id>/tugas", methods=["POST"])
@permission_required("jadwal.manage")
def tugas_tambah(ibadah_id):
    i = _ambil(ibadah_id)
    uid = request.form.get("user_id", "")
    peran = request.form.get("peran", "")
    calon = {str(u.id): u for u in calon_majelis()}
    if i.batal:
        flash("Ibadah ini dibatalkan. Aktifkan dulu sebelum menugaskan majelis.", "danger")
    elif uid not in calon:
        flash("Pilih majelis yang valid.", "danger")
    elif peran not in PERAN:
        flash("Pilih peran tugas.", "danger")
    else:
        try:
            db.session.add(TugasIbadah(ibadah_id=i.id, user_id=int(uid), peran=peran))
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("Majelis itu sudah bertugas di ibadah ini.", "warning")
        else:
            flash(f"{calon[uid].nama_lengkap} ditugaskan sebagai {PERAN[peran]}.", "success")
            for teks in peringatan(_ambil(i.id)):
                if "juga bertugas" in teks:
                    flash(f"Bentrok petugas: {teks}", "warning")
    return redirect(url_for("ibadah.detail", ibadah_id=i.id))


@bp.route("/<int:ibadah_id>/tugas/<int:tugas_id>/hapus", methods=["POST"])
@permission_required("jadwal.manage")
def tugas_hapus(ibadah_id, tugas_id):
    t = db.session.get(TugasIbadah, tugas_id)
    if t is None or t.ibadah_id != ibadah_id:
        abort(404)
    db.session.delete(t)
    db.session.commit()
    flash("Penugasan dihapus.", "success")
    return redirect(url_for("ibadah.detail", ibadah_id=ibadah_id))
