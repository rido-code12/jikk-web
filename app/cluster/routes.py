import csv
import io
from collections import Counter

import numpy as np
from flask import Response, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.auth.decorators import permission_required
from app.cluster import analisis as an
from app.cluster.peta import buat_peta, warna
from app.extensions import db
from app.models import ClusterAnggota, ClusterPusat, ClusterRun, Jemaat, Keluarga
from app.cluster import bp

LIMIT_RIWAYAT = 20


def muat_titik():
    """Keluarga bertitik yang masih punya anggota aktif. Kembalikan (daftar, ringkasan hitungan)."""
    aktif = (
        select(func.count(Jemaat.id))
        .where(Jemaat.keluarga_id == Keluarga.id, Jemaat.status == "aktif")
        .correlate(Keluarga).scalar_subquery()
    )
    baris = db.session.execute(
        select(Keluarga, aktif)
        .where(Keluarga.latitude.is_not(None), Keluarga.longitude.is_not(None))
        .options(joinedload(Keluarga.sektor), joinedload(Keluarga.lokasi))
        .order_by(Keluarga.id)
    ).all()
    titik = [(k, int(n)) for k, n in baris if n > 0]
    total = db.session.scalar(select(func.count(Keluarga.id)))
    return titik, {"total": total, "bertitik": len(baris), "dipakai": len(titik),
                   "tanpa_anggota_aktif": len(baris) - len(titik)}


def _matriks(titik):
    return an.ke_km([float(k.latitude) for k, _n in titik], [float(k.longitude) for k, _n in titik])


def _grafik(baris, kunci, lebar=520, tinggi=220, kiri=52, bawah=34, atas=14, kanan=14):
    """Titik-titik untuk grafik garis SVG. Nilai None dilewati."""
    ada = [(b["k"], b[kunci]) for b in baris if b[kunci] is not None]
    if len(ada) < 2:
        return None
    ks = [a for a, _ in ada]; vs = [v for _, v in ada]
    lo, hi = min(vs), max(vs)
    if kunci == "wcss":
        lo = 0.0
    if hi - lo < 1e-12:
        hi = lo + 1.0
    def px(k): return kiri + (k - ks[0]) / (ks[-1] - ks[0]) * (lebar - kiri - kanan)
    def py(v): return atas + (1 - (v - lo) / (hi - lo)) * (tinggi - atas - bawah)
    titik = [{"k": k, "v": v, "x": round(px(k), 1), "y": round(py(v), 1)} for k, v in ada]
    return {"lebar": lebar, "tinggi": tinggi, "kiri": kiri, "bawah": tinggi - bawah, "kanan": lebar - kanan,
            "atas": atas, "titik": titik, "lo": lo, "hi": hi,
            "garis": " ".join(f"{p['x']},{p['y']}" for p in titik)}


@bp.route("/")
@permission_required("cluster.view")
def ringkasan():
    titik, hitung = muat_titik()
    elbow = grafik_w = grafik_s = None
    saran_s = saran_e = None
    cukup = len({(float(k.latitude), float(k.longitude)) for k, _ in titik}) >= an.MIN_TITIK
    if len(titik) >= an.MIN_TITIK and cukup:
        X = _matriks(titik)
        if an.jumlah_titik_berbeda(X) >= an.MIN_TITIK:
            elbow, saran_s, saran_e = an.analisis_elbow(X)
            grafik_w, grafik_s = _grafik(elbow, "wcss"), _grafik(elbow, "silhouette")
    k_maks = an.k_maksimal(_matriks(titik)) if elbow else 0
    riwayat = db.session.scalars(
        select(ClusterRun).options(joinedload(ClusterRun.dibuat_oleh))
        .order_by(ClusterRun.id.desc()).limit(LIMIT_RIWAYAT)
    ).all()
    return render_template(
        "cluster/ringkasan.html", hitung=hitung, elbow=elbow, saran_s=saran_s, saran_e=saran_e,
        grafik_w=grafik_w, grafik_s=grafik_s, k_maks=k_maks, riwayat=riwayat, MIN_TITIK=an.MIN_TITIK,
        K_MAKS=an.K_MAKS,
    )


@bp.post("/jalankan")
@permission_required("cluster.run")
def jalankan():
    teks = request.form.get("k", "").strip()
    catatan = request.form.get("catatan", "").strip()
    if not (teks.isascii() and teks.isdigit()):
        flash("Jumlah cluster (k) harus berupa bilangan bulat.", "danger")
        return redirect(url_for("cluster.ringkasan"))
    if len(catatan) > 200:
        flash("Catatan maksimal 200 karakter.", "danger")
        return redirect(url_for("cluster.ringkasan"))
    k = int(teks)
    titik, _hitung = muat_titik()
    if len(titik) < an.MIN_TITIK:
        flash(f"Minimal {an.MIN_TITIK} keluarga bertitik (dengan anggota aktif) diperlukan.", "danger")
        return redirect(url_for("cluster.ringkasan"))
    X = _matriks(titik)
    kmax = an.k_maksimal(X)
    if not 2 <= k <= kmax:
        flash(f"Jumlah cluster harus antara 2 dan {kmax} (jumlah titik berbeda dibatasi {an.K_MAKS}).", "danger")
        return redirect(url_for("cluster.ringkasan"))

    label, wcss, sil, jarak = an.kelompokkan(X, k)
    run = ClusterRun(k=k, jumlah_kk=len(titik), jumlah_jemaat=sum(n for _k, n in titik), wcss=wcss,
                     silhouette=sil, n_init=an.N_INIT, seed=an.SEED, catatan=catatan,
                     dibuat_oleh_id=current_user.id)
    for nomor in range(1, k + 1):
        idx = [i for i in range(len(titik)) if label[i] == nomor]
        run.pusat.append(ClusterPusat(
            nomor=nomor,
            lat=float(np.mean([float(titik[i][0].latitude) for i in idx])),
            lng=float(np.mean([float(titik[i][0].longitude) for i in idx])),
            jumlah_kk=len(idx), jumlah_jemaat=sum(titik[i][1] for i in idx),
        ))
    for i, (kk, _n) in enumerate(titik):
        run.anggota.append(ClusterAnggota(keluarga_id=kk.id, nomor=int(label[i]), jarak_km=float(jarak[i])))
    db.session.add(run)
    db.session.commit()
    flash(f"Analisis selesai: {len(titik)} keluarga dikelompokkan menjadi {k} cluster.", "success")
    return redirect(url_for("cluster.hasil", run_id=run.id))


def _ambil_run(run_id):
    run = db.session.scalar(
        select(ClusterRun).where(ClusterRun.id == run_id)
        .options(joinedload(ClusterRun.dibuat_oleh))
    )
    if run is None:
        abort(404)
    return run


def _anggota(run):
    return db.session.execute(
        select(ClusterAnggota, Keluarga)
        .join(Keluarga, Keluarga.id == ClusterAnggota.keluarga_id)
        .where(ClusterAnggota.run_id == run.id)
        .options(joinedload(ClusterAnggota.keluarga).joinedload(Keluarga.sektor),
                 joinedload(ClusterAnggota.keluarga).joinedload(Keluarga.lokasi))
        .order_by(ClusterAnggota.nomor, ClusterAnggota.jarak_km.desc(), Keluarga.id)
    ).all()


@bp.route("/<int:run_id>")
@permission_required("cluster.view")
def hasil(run_id):
    run = _ambil_run(run_id)
    anggota = _anggota(run)
    label = [a.nomor for a, _k in anggota]
    sektor = [k.sektor_id for _a, k in anggota]
    nama_sektor = {k.sektor_id: k.sektor.nama for _a, k in anggota if k.sektor}
    bd = an.banding(label, sektor)
    # sektor dominan per cluster dan keluarga yang tidak searah
    dominan = {}
    for nomor, cn in bd["tabel"].items():
        if cn:
            sid, jml = cn.most_common(1)[0]
            dominan[nomor] = (sid, jml, sum(cn.values()))
    tidak_searah = [
        (a, k) for a, k in anggota
        if k.sektor_id is not None and a.nomor in dominan and k.sektor_id != dominan[a.nomor][0]
    ]
    kolom_sektor = sorted(nama_sektor, key=lambda s: nama_sektor[s])
    boleh_nama = current_user.has_permission("jemaat.view")
    return render_template(
        "cluster/hasil.html", run=run, bd=bd, dominan=dominan, nama_sektor=nama_sektor,
        kolom_sektor=kolom_sektor, tidak_searah=tidak_searah[:100], jumlah_tidak_searah=len(tidak_searah),
        tanpa_sektor=sum(1 for s in sektor if s is None), boleh_nama=boleh_nama, warna=warna,
    )


@bp.route("/<int:run_id>/peta")
@permission_required("cluster.view")
def peta(run_id):
    run = _ambil_run(run_id)
    anggota = _anggota(run)
    pusat = [{"nomor": p.nomor, "lat": p.lat, "lng": p.lng, "kk": p.jumlah_kk, "jemaat": p.jumlah_jemaat}
             for p in run.pusat]
    titik = [{"lat": float(k.latitude), "lng": float(k.longitude), "nomor": a.nomor, "nama": k.nama_kepala,
              "no_kk": k.no_kk, "lokasi": k.lokasi.nama if k.lokasi else "",
              "sektor": k.sektor.nama if k.sektor else "", "jarak": a.jarak_km}
             for a, k in anggota if k.latitude is not None and k.longitude is not None]
    if not titik:
        abort(404)
    isi = buat_peta(titik, pusat, current_user.has_permission("jemaat.view"),
                    current_app.config["PETA_TILE_URL"], current_app.config["PETA_TILE_ATTR"])
    return Response(isi, mimetype="text/html")


@bp.route("/<int:run_id>/csv")
@permission_required("cluster.view", "jemaat.view")
def csv_hasil(run_id):
    run = _ambil_run(run_id)
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(["cluster", "no_kk", "nama_kepala", "sektor", "lokasi", "latitude", "longitude", "jarak_ke_pusat_km"])
    def aman(t):
        t = t or ""
        return "'" + t if t[:1] in ("=", "+", "-", "@", "\t", "\r") else t
    for a, k in _anggota(run):
        w.writerow([a.nomor, k.no_kk, aman(k.nama_kepala), k.sektor.nama if k.sektor else "",
                    k.lokasi.nama if k.lokasi else "", k.latitude, k.longitude, f"{a.jarak_km:.3f}"])
    return Response("﻿" + out.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="cluster_{run.id}.csv"'})


@bp.post("/<int:run_id>/hapus")
@permission_required("cluster.run")
def hapus(run_id):
    run = _ambil_run(run_id)
    db.session.delete(run)
    db.session.commit()
    flash("Hasil analisis dihapus.", "success")
    return redirect(url_for("cluster.ringkasan"))
