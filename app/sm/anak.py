from datetime import date, timedelta

from flask import render_template, request
from sqlalchemy import func, select

from app.auth.decorators import permission_required
from app.extensions import db
from app.models import PertemuanSM
from app.sm import bp
from app.sm.peserta import peserta, semua_kelas
from app.sm.rekap import hitung_rekap
from app.util import hari_ini

PER_HALAMAN = 30


@bp.route("/")
@permission_required("sm.view")
def ringkasan():
    hari = hari_ini()
    semua = peserta(hari)
    kelas = semua_kelas()
    jumlah = {k.id: 0 for k in kelas}
    tanpa = []
    for j, umur, k in semua:
        if k:
            jumlah[k.id] += 1
        else:
            tanpa.append((j, umur))
    depan = db.session.scalar(
        select(func.count(PertemuanSM.id)).where(
            PertemuanSM.tanggal >= hari, PertemuanSM.tanggal <= hari + timedelta(days=30)
        )
    )
    rendah = hitung_rekap(hari.year, hari.month, hari=hari)["ringkas"]["rendah"]
    return render_template("sm/ringkasan.html", kelas=kelas, jumlah=jumlah, tanpa=tanpa,
                           total=len(semua), depan=depan, rendah=rendah)


@bp.route("/anak")
@permission_required("sm.view")
def anak_list():
    q = request.args.get("q", "").strip().lower()
    kf = request.args.get("kelas", "").strip()
    halaman = request.args.get("page", 1, type=int)
    semua = peserta()
    if q:
        semua = [r for r in semua if q in r[0].nama_lengkap.lower() or q in r[0].keluarga.nama_kepala.lower()]
    if kf == "0":
        semua = [r for r in semua if r[2] is None]
    elif kf.isascii() and kf.isdigit():
        semua = [r for r in semua if r[2] and r[2].id == int(kf)]
    total = len(semua)
    total_halaman = max(1, -(-total // PER_HALAMAN))
    halaman = max(1, min(halaman, total_halaman))
    baris = semua[(halaman - 1) * PER_HALAMAN: halaman * PER_HALAMAN]
    return render_template("sm/anak_list.html", baris=baris, q=request.args.get("q", "").strip(),
                           kf=kf, kelas=semua_kelas(), total=total, halaman=halaman,
                           total_halaman=total_halaman)
