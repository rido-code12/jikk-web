from datetime import date, timedelta

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import select

from app.auth.decorators import any_permission_required, permission_required
from app.extensions import db
from app.models import Pengumuman
from app.util import hari_ini
from app.warta import bp, foto
from app.warta.beranda import status_tayang

MAKS_JUDUL, MAKS_ISI, MAKS_WAKTU, MAKS_TEMPAT = 120, 1000, 40, 120


def _boleh_terbit():
    return current_user.has_permission("warta.publish")


def _boleh_ubah(p):
    """Yang sudah tayang hanya boleh diubah atau dihapus oleh penerbit (sama seperti warta)."""
    return current_user.has_permission("warta.manage") and (not p.terbit or _boleh_terbit())


def _muat(pengumuman_id):
    p = db.session.get(Pengumuman, pengumuman_id)
    if p is None:
        abort(404)
    return p


def _baca_form():
    """Kembalikan (data, tanggal, foto_baru, galat). foto_baru = (bytes, lebar, tinggi) atau None."""
    data = {k: request.form.get(k, "").strip() for k in ("judul", "isi", "tanggal_acara", "waktu", "tempat", "alt_foto")}
    data["isi"] = data["isi"].replace("\r\n", "\n").replace("\r", "\n")
    data["terbit"] = request.form.get("terbit") == "1"
    data["hapus_foto"] = request.form.get("hapus_foto") == "1"
    galat = []
    foto_baru = None
    if len(data["alt_foto"]) > foto.MAKS_ALT:
        galat.append(f"Keterangan foto maksimal {foto.MAKS_ALT} karakter.")
    try:
        foto_baru = foto.siapkan(request.files.get("foto"), "acara")
    except foto.FotoGalat as e:
        galat.append(str(e))

    if not data["judul"]:
        galat.append("Judul wajib diisi.")
    elif len(data["judul"]) > MAKS_JUDUL:
        galat.append(f"Judul maksimal {MAKS_JUDUL} karakter.")
    if len(data["isi"]) > MAKS_ISI:
        galat.append(f"Isi maksimal {MAKS_ISI} karakter.")
    if len(data["waktu"]) > MAKS_WAKTU:
        galat.append(f"Waktu maksimal {MAKS_WAKTU} karakter.")
    if len(data["tempat"]) > MAKS_TEMPAT:
        galat.append(f"Tempat maksimal {MAKS_TEMPAT} karakter.")

    tanggal = None
    if data["tanggal_acara"]:
        try:
            tanggal = date.fromisoformat(data["tanggal_acara"])
        except ValueError:
            galat.append("Tanggal acara tidak valid.")
        else:
            hari = hari_ini()
            if tanggal > hari + timedelta(days=730):
                galat.append("Tanggal acara terlalu jauh di masa depan (maksimal 2 tahun).")
            elif tanggal < hari - timedelta(days=365):
                galat.append("Tanggal acara terlalu lama di masa lalu (maksimal 1 tahun).")
    return data, tanggal, foto_baru, galat


def _isi(p, data, tanggal):
    p.judul, p.isi, p.waktu, p.tempat = data["judul"], data["isi"], data["waktu"], data["tempat"]
    p.tanggal_acara = tanggal
    if _boleh_terbit():
        p.terbit = data["terbit"]


def _simpan(p, foto_baru, data):
    """Terapkan foto sampul lalu commit. Berkas lama dihapus hanya setelah commit berhasil."""
    nama_baru, usang = foto.terapkan_sampul(p, foto_baru, data["hapus_foto"], data["alt_foto"], current_user.id)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        foto.hapus_berkas(nama_baru)
        raise
    for u in usang:
        foto.hapus_berkas(u)


@bp.route("/warta/kelola/pengumuman")
@any_permission_required("warta.manage", "warta.publish")
def pengumuman_list():
    daftar = db.session.scalars(
        select(Pengumuman).order_by(Pengumuman.updated_at.desc(), Pengumuman.id.desc()).limit(200)
    ).all()
    hari = hari_ini()
    return render_template(
        "warta/pengumuman_list.html",
        baris=[(p, status_tayang(p, hari), _boleh_ubah(p)) for p in daftar],
        hero=foto.hero_aktif(),
    )


@bp.route("/warta/kelola/pengumuman/baru", methods=["GET", "POST"])
@permission_required("warta.manage")
def pengumuman_baru():
    data = {"judul": "", "isi": "", "tanggal_acara": "", "waktu": "", "tempat": "", "terbit": False,
            "alt_foto": "", "hapus_foto": False}
    if request.method == "POST":
        data, tanggal, foto_baru, galat = _baca_form()
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            p = Pengumuman(created_by_id=current_user.id)
            _isi(p, data, tanggal)
            db.session.add(p)
            _simpan(p, foto_baru, data)
            if data["terbit"] and not p.terbit:
                flash("Disimpan sebagai draf. Hanya penerbit yang dapat menayangkannya di beranda.", "info")
            else:
                flash("Pengumuman disimpan.", "success")
            return redirect(url_for("warta.pengumuman_list"))
    return render_template("warta/pengumuman_form.html", judul_halaman="Pengumuman baru",
                           data=data, p=None)


@bp.route("/warta/kelola/pengumuman/<int:pengumuman_id>/ubah", methods=["GET", "POST"])
@permission_required("warta.manage")
def pengumuman_ubah(pengumuman_id):
    p = _muat(pengumuman_id)
    if not _boleh_ubah(p):
        abort(403)
    data = {"judul": p.judul, "isi": p.isi, "tanggal_acara": p.tanggal_acara.isoformat() if p.tanggal_acara else "",
            "waktu": p.waktu, "tempat": p.tempat, "terbit": p.terbit,
            "alt_foto": p.foto.alt if p.foto else "", "hapus_foto": False}
    if request.method == "POST":
        data, tanggal, foto_baru, galat = _baca_form()
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            _isi(p, data, tanggal)
            _simpan(p, foto_baru, data)
            flash("Pengumuman disimpan.", "success")
            return redirect(url_for("warta.pengumuman_list"))
    return render_template("warta/pengumuman_form.html", judul_halaman="Ubah pengumuman",
                           data=data, p=p)


@bp.route("/warta/kelola/pengumuman/<int:pengumuman_id>/hapus", methods=["POST"])
@permission_required("warta.manage")
def pengumuman_hapus(pengumuman_id):
    p = _muat(pengumuman_id)
    if not _boleh_ubah(p):
        abort(403)
    usang = [p.foto.berkas] if p.foto else []
    db.session.delete(p)
    db.session.commit()
    for u in usang:
        foto.hapus_berkas(u)
    flash("Pengumuman dihapus.", "success")
    return redirect(url_for("warta.pengumuman_list"))
