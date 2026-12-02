from flask import abort, make_response, render_template, request
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import Warta
from app.warta import bp, tabel

HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
         "September", "Oktober", "November", "Desember"]
PER_HALAMAN = 20


@bp.app_template_filter("tgl_id")
def tgl_id(tanggal, dengan_hari=True):
    """Format tanggal Indonesia tanpa bergantung pada locale server."""
    if tanggal is None:
        return ""
    teks = f"{tanggal.day} {BULAN[tanggal.month - 1]} {tanggal.year}"
    return f"{HARI[tanggal.weekday()]}, {teks}" if dengan_hari else teks

@bp.app_template_filter("tabel_tampil")
def tabel_tampil(bagian):
    """Siapkan bagian bertipe tabel untuk ditampilkan (None jika datanya rusak)."""
    return tabel.tampil(bagian.data_tabel)

def _respon(html, status=200):
    resp = make_response(html, status)
    # Warta memuat nama jemaat (ulang tahun, sakit, dll): jangan diindeks mesin pencari.
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@bp.route("/warta")
def terkini():
    """Alamat permanen yang dipasang di kode QR: selalu menampilkan warta terbit terbaru."""
    warta = db.session.scalar(
        select(Warta)
        .where(Warta.status == "terbit")
        .options(selectinload(Warta.bagian))
        .order_by(Warta.tanggal_ibadah.desc(), Warta.published_at.desc(), Warta.id.desc())
        .limit(1)
    )
    return _respon(render_template("warta/publik.html", warta=warta, pratinjau=False))


@bp.route("/warta/arsip")
def arsip():
    halaman = request.args.get("page", 1, type=int)
    total = db.session.scalar(select(func.count(Warta.id)).where(Warta.status == "terbit"))
    total_halaman = max(1, -(-total // PER_HALAMAN))
    halaman = max(1, min(halaman, total_halaman))
    daftar = db.session.scalars(
        select(Warta)
        .where(Warta.status == "terbit")
        .order_by(Warta.tanggal_ibadah.desc(), Warta.id.desc())
        .limit(PER_HALAMAN)
        .offset((halaman - 1) * PER_HALAMAN)
    ).all()
    return _respon(
        render_template(
            "warta/arsip.html", daftar=daftar, total=total,
            halaman=halaman, total_halaman=total_halaman,
        )
    )


@bp.route("/warta/<int:warta_id>")
def lihat(warta_id):
    warta = db.session.scalar(
        select(Warta).where(Warta.id == warta_id, Warta.status == "terbit")
        .options(selectinload(Warta.bagian))
    )
    if warta is None:
        abort(404)
    return _respon(render_template("warta/publik.html", warta=warta, pratinjau=False))