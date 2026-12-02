"""Kelengkapan titik koordinat keluarga dan impor massal lewat CSV.
Titik ini yang nanti dipakai pengelompokan (clustering) jemaat."""
import csv
import io

from flask import Response, flash, redirect, render_template, request, url_for
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.auth.decorators import permission_required
from app.extensions import db
from app.jemaat import bp
from app.jemaat.keluarga import LAT_MAX, LAT_MIN, LNG_MAX, LNG_MIN, _baca_koordinat
from app.models import Keluarga, Lokasi, Sektor

MAKS_BYTE = 2 * 1024 * 1024
MAKS_BARIS = 5000
BELUM = Keluarga.latitude.is_(None) | Keluarga.longitude.is_(None)


def _aman_csv(teks):
    """Cegah rumus Excel pada teks bebas (nama): awalan = + - @ diberi tanda kutip."""
    teks = teks or ""
    return "'" + teks if teks[:1] in ("=", "+", "-", "@", "\t", "\r") else teks


@bp.route("/koordinat")
@permission_required("jemaat.view")
def koordinat():
    total = db.session.scalar(select(func.count(Keluarga.id)))
    belum = db.session.scalar(select(func.count(Keluarga.id)).where(BELUM))
    per_lokasi = db.session.execute(
        select(
            Sektor.nama, Lokasi.nama,
            func.count(Keluarga.id),
            func.coalesce(func.sum(db.case((BELUM, 0), else_=1)), 0),
        )
        .select_from(Lokasi)
        .join(Sektor, Sektor.id == Lokasi.sektor_id)
        .outerjoin(Keluarga, Keluarga.lokasi_id == Lokasi.id)
        .group_by(Sektor.id, Sektor.nama, Lokasi.id, Lokasi.nama)
        .order_by(Sektor.nama, Lokasi.nama)
    ).all()
    tanpa_lokasi = db.session.execute(
        select(func.count(Keluarga.id), func.coalesce(func.sum(db.case((BELUM, 0), else_=1)), 0))
        .where(Keluarga.lokasi_id.is_(None))
    ).one()
    daftar_belum = db.session.scalars(
        select(Keluarga).where(BELUM).options(joinedload(Keluarga.lokasi))
        .order_by(Keluarga.nama_kepala, Keluarga.id).limit(100)
    ).all()
    return render_template(
        "jemaat/koordinat.html", total=total, belum=belum, per_lokasi=per_lokasi,
        tanpa_lokasi=tanpa_lokasi, daftar_belum=daftar_belum,
    )


@bp.route("/koordinat/templat.csv")
@permission_required("jemaat.manage")
def koordinat_templat():
    """Daftar semua keluarga + kolom koordinat untuk diisi lalu diunggah kembali."""
    keluarga = db.session.scalars(
        select(Keluarga).options(joinedload(Keluarga.sektor), joinedload(Keluarga.lokasi))
        .order_by(Keluarga.nama_kepala, Keluarga.id)
    ).all()
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(["no_kk", "nama_kepala", "sektor", "lokasi", "latitude", "longitude"])
    for k in keluarga:
        w.writerow([
            k.no_kk, _aman_csv(k.nama_kepala), k.sektor.nama if k.sektor else "",
            k.lokasi.nama if k.lokasi else "",
            "" if k.latitude is None else k.latitude, "" if k.longitude is None else k.longitude,
        ])
    return Response(
        "﻿" + out.getvalue(), mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="koordinat_keluarga.csv"'},
    )


def _baca_csv(berkas):
    """Kembalikan (daftar baris dict, galat). Baris = (nomor, no_kk, lat_teks, lng_teks)."""
    mentah = berkas.stream.read(MAKS_BYTE + 1)
    if len(mentah) > MAKS_BYTE:
        return None, ["Berkas terlalu besar (maksimal 2 MB)."]
    try:
        teks = mentah.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None, ["Berkas harus berformat UTF-8. Simpan ulang sebagai 'CSV UTF-8'."]
    baris_pertama = teks.split("\n", 1)[0]
    pemisah = max((";", ",", "\t"), key=baris_pertama.count)
    if baris_pertama.count(pemisah) == 0:
        return None, ["Judul kolom tidak terbaca. Gunakan templat dari tombol 'Unduh templat'."]
    try:
        baca = csv.DictReader(io.StringIO(teks, newline=""), delimiter=pemisah)
        kolom = {(n or "").strip().lower(): n for n in (baca.fieldnames or [])}
        kurang = [n for n in ("no_kk", "latitude", "longitude") if n not in kolom]
        if kurang:
            return None, [f"Kolom wajib tidak ada: {', '.join(kurang)}."]
        hasil = []
        for i, r in enumerate(baca, start=2):
            if len(hasil) >= MAKS_BARIS:
                return None, [f"Terlalu banyak baris (maksimal {MAKS_BARIS})."]
            def ambil(n):
                v = r.get(kolom[n])
                return (v or "").strip() if isinstance(v, str) or v is None else ""
            hasil.append((i, ambil("no_kk"), ambil("latitude"), ambil("longitude")))
    except csv.Error:
        return None, ["Berkas CSV rusak dan tidak dapat dibaca."]
    return hasil, []


@bp.post("/koordinat/impor")
@permission_required("jemaat.manage")
def koordinat_impor():
    berkas = request.files.get("berkas")
    if berkas is None or not berkas.filename:
        flash("Pilih berkas CSV terlebih dahulu.", "danger")
        return redirect(url_for("jemaat.koordinat"))
    baris, galat = _baca_csv(berkas)
    if galat:
        for g in galat:
            flash(g, "danger")
        return redirect(url_for("jemaat.koordinat"))

    peta_kk = {k.no_kk: k for k in db.session.scalars(select(Keluarga))}
    terapkan, dilewati, kembar = {}, 0, {}
    for nomor, no_kk, lat_t, lng_t in baris:
        if not no_kk and not lat_t and not lng_t:
            continue  # baris kosong
        if no_kk not in peta_kk:
            galat.append(f"Baris {nomor}: No. KK '{no_kk[:30]}' tidak ditemukan. "
                         "(Pastikan kolom No. KK berformat Teks, bukan angka ilmiah.)")
            continue
        if no_kk in kembar:
            galat.append(f"Baris {nomor}: No. KK '{no_kk}' muncul lagi (sebelumnya baris {kembar[no_kk]}).")
            continue
        kembar[no_kk] = nomor
        if not lat_t and not lng_t:
            dilewati += 1
            continue
        if not lat_t or not lng_t:
            galat.append(f"Baris {nomor}: latitude dan longitude harus terisi keduanya.")
            continue
        g_baris = []
        lat = _baca_koordinat(lat_t, "Latitude", LAT_MIN, LAT_MAX, g_baris)
        lng = _baca_koordinat(lng_t, "Longitude", LNG_MIN, LNG_MAX, g_baris)
        if g_baris:
            galat.extend(f"Baris {nomor}: {g}" for g in g_baris)
            continue
        terapkan[no_kk] = (lat, lng)

    if galat:  # semua-atau-tidak-sama-sekali
        for g in galat[:15]:
            flash(g, "danger")
        if len(galat) > 15:
            flash(f"… dan {len(galat) - 15} kesalahan lain. Tidak ada data yang diubah.", "danger")
        else:
            flash("Tidak ada data yang diubah. Perbaiki berkas lalu unggah lagi.", "danger")
        return redirect(url_for("jemaat.koordinat"))

    berubah = 0
    for no_kk, (lat, lng) in terapkan.items():
        k = peta_kk[no_kk]
        if k.latitude is None or k.longitude is None or \
                (round(float(k.latitude), 6), round(float(k.longitude), 6)) != (float(lat), float(lng)):
            k.latitude, k.longitude = lat, lng
            berubah += 1
    db.session.commit()
    flash(f"Impor selesai: {berubah} keluarga diperbarui, {len(terapkan) - berubah} tidak berubah, "
          f"{dilewati} dilewati (koordinat kosong).", "success")
    return redirect(url_for("jemaat.koordinat"))
