import io
import ipaddress
from itertools import zip_longest
from datetime import date, datetime, timedelta
from urllib.parse import urlparse

import segno
from flask import (Response, abort, current_app, flash, jsonify, redirect,
                   render_template, request, url_for)
from flask_login import current_user
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.auth.decorators import any_permission_required, permission_required
from app.extensions import db
from app.models import Jemaat, Warta, WartaBagian
from app.warta import bp, tabel
from app.warta.publik import BULAN
from app.util import hari_ini, utcnow

PER_HALAMAN = 20
MAKS_BAGIAN = 20
MAKS_ISI = 5000
MAKS_RENTANG_ULTAH = 93  # hari
BAGIAN_AWAL = ["Tata ibadah", "Pengumuman", "Jadwal kegiatan"]


def _boleh_terbit():
    return current_user.has_permission("warta.publish")


def _baca_form():
    """Kembalikan (data, baris tampil, bagian valid, galat)."""
    data = {k: request.form.get(k, "").strip() for k in ("judul", "tema", "tanggal_ibadah")}
    galat = []

    if not data["judul"]:
        galat.append("Judul wajib diisi.")
    elif len(data["judul"]) > 150:
        galat.append("Judul maksimal 150 karakter.")
    if len(data["tema"]) > 150:
        galat.append("Tema maksimal 150 karakter.")

    tanggal = None
    if not data["tanggal_ibadah"]:
        galat.append("Tanggal ibadah wajib diisi.")
    else:
        try:
            tanggal = date.fromisoformat(data["tanggal_ibadah"])
        except ValueError:
            galat.append("Tanggal ibadah tidak valid.")
        else:
            hari = hari_ini()
            if tanggal > hari + timedelta(days=60):
                galat.append("Tanggal ibadah terlalu jauh di masa depan (maksimal 60 hari).")
            elif tanggal < hari - timedelta(days=365 * 5):
                galat.append("Tanggal ibadah terlalu lama di masa lalu (maksimal 5 tahun).")

    daftar = zip_longest(
        request.form.getlist("bagian_judul"), request.form.getlist("bagian_tipe"),
        request.form.getlist("bagian_isi"), request.form.getlist("bagian_tabel"),
        fillvalue="",
    )
    tampil, bagian = [], []
    for no, (j, tipe, i, tb) in enumerate(daftar, start=1):
        j = j.strip()
        tipe = tipe if tipe in ("teks", "tabel") else "teks"
        if tipe == "tabel":
            mentah = tabel.baca_mentah(tb)
            tampil.append({"judul": j, "tipe": "tabel", "isi": "", "tabel": mentah})
            if len(j) > 120:
                galat.append(f"Judul bagian '{j[:20]}…' maksimal 120 karakter.")
            data_tabel, g = tabel.validasi(mentah, j or f"bagian {no}")
            galat.extend(g)
            if data_tabel is not None:
                bagian.append({"judul": j, "tipe": "tabel", "isi": "", "tabel": data_tabel})
            continue
        i = i.replace("\r\n", "\n").strip()
        tampil.append({"judul": j, "tipe": "teks", "isi": i, "tabel": None})
        if not i:
            continue  # bagian tanpa isi diabaikan (judul bawaan yang tidak dipakai)
        if len(j) > 120:
            galat.append(f"Judul bagian '{j[:20]}…' maksimal 120 karakter.")
        if len(i) > MAKS_ISI:
            galat.append(f"Isi bagian '{j or 'tanpa judul'}' maksimal {MAKS_ISI} karakter.")
        bagian.append({"judul": j, "tipe": "teks", "isi": i, "tabel": None})
    if len(bagian) > MAKS_BAGIAN:
        galat.append(f"Maksimal {MAKS_BAGIAN} bagian per warta.")

    data["tanggal"] = tanggal
    return data, tampil, bagian, galat


def _simpan(warta, data, bagian):
    warta.judul = data["judul"]
    warta.tema = data["tema"]
    warta.tanggal_ibadah = data["tanggal"]
    warta.bagian.clear()
    for urutan, b in enumerate(bagian, start=1):
        warta.bagian.append(WartaBagian(
            urutan=urutan, judul=b["judul"], tipe=b["tipe"], isi=b["isi"],
            data_tabel=tabel.simpan_json(b["tabel"]) if b["tipe"] == "tabel" else None,
        ))
    db.session.add(warta)


def _muat(warta_id):
    warta = db.session.scalar(
        select(Warta).where(Warta.id == warta_id).options(selectinload(Warta.bagian))
    )
    if warta is None:
        abort(404)
    return warta


@bp.route("/warta/kelola")
@any_permission_required("warta.manage", "warta.publish")
def kelola_list():
    halaman = request.args.get("page", 1, type=int)
    total = db.session.scalar(select(func.count(Warta.id)))
    total_halaman = max(1, -(-total // PER_HALAMAN))
    halaman = max(1, min(halaman, total_halaman))
    daftar = db.session.scalars(
        select(Warta)
        .order_by(Warta.tanggal_ibadah.desc(), Warta.id.desc())
        .limit(PER_HALAMAN)
        .offset((halaman - 1) * PER_HALAMAN)
    ).all()
    return render_template(
        "warta/kelola_list.html", daftar=daftar, total=total,
        halaman=halaman, total_halaman=total_halaman,
    )


@bp.route("/warta/kelola/baru", methods=["GET", "POST"])
@permission_required("warta.manage")
def kelola_baru():
    data = {"judul": "", "tema": "", "tanggal_ibadah": ""}
    tampil = [{"judul": j, "tipe": "teks", "isi": "", "tabel": None} for j in BAGIAN_AWAL]
    if request.method == "POST":
        data, tampil, bagian, galat = _baca_form()
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            warta = Warta(created_by_id=current_user.id)
            _simpan(warta, data, bagian)
            db.session.commit()
            flash("Draf warta disimpan. Periksa pratinjau, lalu terbitkan.", "success")
            return redirect(url_for("warta.kelola_pratinjau", warta_id=warta.id))
    return render_template("warta/kelola_form.html", judul_halaman="Warta baru",
                           data=data, tampil=tampil, warta=None)


@bp.route("/warta/kelola/<int:warta_id>")
@any_permission_required("warta.manage", "warta.publish")
def kelola_pratinjau(warta_id):
    warta = _muat(warta_id)
    return render_template("warta/publik.html", warta=warta, pratinjau=True)


@bp.route("/warta/kelola/<int:warta_id>/ubah", methods=["GET", "POST"])
@permission_required("warta.manage")
def kelola_ubah(warta_id):
    warta = _muat(warta_id)
    # Warta yang sudah terbit tampil ke jemaat: mengubahnya sama dengan menerbitkan.
    if warta.status == "terbit" and not _boleh_terbit():
        abort(403)
    data = {
        "judul": warta.judul, "tema": warta.tema,
        "tanggal_ibadah": warta.tanggal_ibadah.isoformat(),
    }
    tampil = [
        {"judul": b.judul, "tipe": b.tipe, "isi": b.isi,
         "tabel": tabel.untuk_form(tabel.muat(b.data_tabel)) if b.tipe == "tabel" else None}
        for b in warta.bagian
    ]
    if request.method == "POST":
        data, tampil, bagian, galat = _baca_form()
        if warta.status == "terbit" and not bagian:
            galat.append("Warta yang sudah terbit harus punya minimal satu bagian berisi.")
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            _simpan(warta, data, bagian)
            db.session.commit()
            flash("Perubahan disimpan.", "success")
            return redirect(url_for("warta.kelola_pratinjau", warta_id=warta.id))
    return render_template("warta/kelola_form.html", judul_halaman="Ubah warta",
                           data=data, tampil=tampil + [{"judul": "", "tipe": "teks", "isi": "", "tabel": None}],
                           warta=warta)


@bp.route("/warta/kelola/<int:warta_id>/terbit", methods=["POST"])
@permission_required("warta.publish")
def kelola_terbit(warta_id):
    warta = _muat(warta_id)
    if warta.status == "terbit":
        flash("Warta ini sudah terbit.", "info")
    elif not warta.bagian:
        flash("Warta belum punya isi. Tambahkan minimal satu bagian sebelum diterbitkan.", "danger")
    else:
        warta.status = "terbit"
        warta.published_at = utcnow()
        warta.published_by_id = current_user.id
        db.session.commit()
        flash("Warta diterbitkan. Kode QR kini menampilkan warta ini jika ini yang terbaru.", "success")
    return redirect(url_for("warta.kelola_pratinjau", warta_id=warta.id))


@bp.route("/warta/kelola/<int:warta_id>/tarik", methods=["POST"])
@permission_required("warta.publish")
def kelola_tarik(warta_id):
    warta = _muat(warta_id)
    if warta.status == "terbit":
        warta.status = "draf"
        warta.published_at = None
        warta.published_by_id = None
        db.session.commit()
        flash("Warta ditarik kembali menjadi draf dan tidak tampil lagi ke jemaat.", "success")
    return redirect(url_for("warta.kelola_pratinjau", warta_id=warta.id))


@bp.route("/warta/kelola/<int:warta_id>/hapus", methods=["POST"])
@permission_required("warta.manage")
def kelola_hapus(warta_id):
    warta = _muat(warta_id)
    if warta.status == "terbit":
        flash("Warta yang sudah terbit tidak bisa dihapus. Tarik dulu menjadi draf.", "danger")
        return redirect(url_for("warta.kelola_pratinjau", warta_id=warta.id))
    db.session.delete(warta)
    db.session.commit()
    flash("Draf warta dihapus.", "success")
    return redirect(url_for("warta.kelola_list"))


# ---- Isi otomatis: ulang tahun ---------------------------------------------

def _tanggal_param(nama):
    try:
        return date.fromisoformat(request.args.get(nama, ""))
    except ValueError:
        return None


@bp.route("/warta/kelola/ulang-tahun.json")
@permission_required("warta.manage", "jemaat.view")
def ulang_tahun():
    """Daftar jemaat AKTIF yang berulang tahun pada rentang tanggal (nama + tahun lahir)."""
    dari, sampai = _tanggal_param("dari"), _tanggal_param("sampai")
    if dari is None or sampai is None:
        return jsonify(galat="Isi tanggal mulai dan tanggal akhir."), 400
    if sampai < dari:
        return jsonify(galat="Tanggal akhir tidak boleh sebelum tanggal mulai."), 400
    if (sampai - dari).days > MAKS_RENTANG_ULTAH:
        return jsonify(galat=f"Rentang maksimal {MAKS_RENTANG_ULTAH} hari."), 400

    baris = []
    rows = db.session.execute(
        select(Jemaat.nama_lengkap, Jemaat.tanggal_lahir)
        .where(Jemaat.status == "aktif", Jemaat.tanggal_lahir.is_not(None))
    ).all()
    for nama, lahir in rows:
        for tahun in range(dari.year, sampai.year + 1):
            try:
                ultah = date(tahun, lahir.month, lahir.day)
            except ValueError:  # 29 Februari di tahun biasa dirayakan 28 Februari
                ultah = date(tahun, 2, 28)
            if dari <= ultah <= sampai:
                baris.append((ultah, nama, lahir.year))
    baris.sort(key=lambda x: (x[0], x[1].lower()))
    return jsonify(
        jumlah=len(baris),
        baris=[
            {"tanggal": f"{u.day} {BULAN[u.month - 1]}", "nama": n, "tahun": str(th)}
            for u, n, th in baris
        ],
    )


# ---- Kode QR ---------------------------------------------------------------

def _url_warta():
    dasar = current_app.config["PUBLIC_BASE_URL"] or request.url_root.rstrip("/")
    return dasar + url_for("warta.beranda")


def _peringatan_alamat(url):
    host = urlparse(url).hostname or ""
    if host == "localhost" or host.endswith(".local"):
        return "Alamat ini hanya berlaku di komputer ini. QR tidak akan bisa dipindai dari ponsel."
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return ""
    if ip.is_loopback:
        return "Alamat ini hanya berlaku di komputer ini. QR tidak akan bisa dipindai dari ponsel."
    if ip.is_private:
        return ("Ini alamat jaringan lokal. QR hanya bisa dipindai dari ponsel yang terhubung "
                "ke Wi-Fi yang sama. Untuk QR yang dicetak, pakai alamat domain publik.")
    return ""


@bp.route("/warta/kelola/qr")
@any_permission_required("warta.manage", "warta.publish")
def kelola_qr():
    url = _url_warta()
    return render_template(
        "warta/kelola_qr.html", url=url, peringatan=_peringatan_alamat(url),
        dari_config=bool(current_app.config["PUBLIC_BASE_URL"]),
    )


@bp.route("/warta/kelola/qr.<any(svg,png):fmt>")
@any_permission_required("warta.manage", "warta.publish")
def kelola_qr_gambar(fmt):
    # Level koreksi galat Q: tetap terbaca meski cetakan agak kotor atau lecet.
    qr = segno.make(_url_warta(), error="q")
    buf = io.BytesIO()
    if fmt == "svg":
        qr.save(buf, kind="svg", scale=10, border=4)
        mimetype = "image/svg+xml"
    else:
        qr.save(buf, kind="png", scale=16, border=4)
        mimetype = "image/png"
    resp = Response(buf.getvalue(), mimetype=mimetype)
    if request.args.get("unduh"):
        resp.headers["Content-Disposition"] = f'attachment; filename="qr-warta-jikk.{fmt}"'
    resp.headers["Cache-Control"] = "no-store"
    return resp