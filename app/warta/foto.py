"""Foto beranda publik: foto latar (hero) dan foto sampul pengumuman.

Unggahan tidak pernah disimpan apa adanya. Setiap berkas diperiksa isinya (bukan hanya nama berkas),
diputar sesuai orientasi, dibersihkan dari metadata (termasuk lokasi GPS), diperkecil, lalu ditulis
ulang sebagai JPEG dengan nama acak di folder instance/foto_beranda/.
"""
import os
import re
import uuid
from io import BytesIO

from flask import abort, current_app, flash, redirect, request, send_from_directory, url_for
from flask_login import current_user
from sqlalchemy import select

from app.auth.decorators import permission_required
from app.extensions import db
from app.models import FotoBeranda
from app.warta import bp

MAKS_BYTE = 8 * 1024 * 1024          # ukuran berkas unggahan
MAKS_PIKSEL = 40_000_000             # tolak gambar raksasa (bom dekompresi)
FORMAT_BOLEH = {"JPEG", "PNG", "WEBP"}
MAKS_ALT = 160
# jenis -> (kotak maksimum setelah diperkecil, lebar minimum yang diterima)
UKURAN = {"hero": ((1920, 1280), 1000), "acara": ((1200, 1200), 400)}
NAMA_BERKAS = re.compile(r"[0-9a-f]{32}\.jpg")


class FotoGalat(Exception):
    """Pesan galat yang aman ditampilkan kepada pengguna."""


def folder():
    return os.path.join(current_app.instance_path, "foto_beranda")


def siapkan(berkas, jenis):
    """Periksa dan olah satu unggahan. Kembalikan (bytes_jpeg, lebar, tinggi), atau None bila tidak ada berkas."""
    if berkas is None or not berkas.filename:
        return None
    mentah = berkas.stream.read(MAKS_BYTE + 1)
    if not mentah:
        raise FotoGalat("Berkas foto kosong.")
    if len(mentah) > MAKS_BYTE:
        raise FotoGalat(f"Foto terlalu besar (maksimal {MAKS_BYTE // (1024 * 1024)} MB).")
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise FotoGalat("Fitur foto memerlukan paket Pillow. Jalankan 'pip install pillow', lalu mulai ulang server.")

    kotak, lebar_min = UKURAN[jenis]
    try:
        gambar = Image.open(BytesIO(mentah))
        if gambar.format not in FORMAT_BOLEH:
            raise FotoGalat("Format foto harus JPG, PNG, atau WebP.")
        if gambar.width * gambar.height > MAKS_PIKSEL:
            raise FotoGalat("Dimensi foto terlalu besar. Perkecil dulu fotonya.")
        gambar.load()
        gambar = ImageOps.exif_transpose(gambar)  # terapkan orientasi, lalu metadata dibuang saat ditulis ulang
        if gambar.width < lebar_min:
            raise FotoGalat(f"Foto terlalu kecil (lebar minimal {lebar_min} piksel).")
        if gambar.mode in ("RGBA", "LA") or (gambar.mode == "P" and "transparency" in gambar.info):
            gambar = gambar.convert("RGBA")
            alas = Image.new("RGB", gambar.size, (255, 255, 255))
            alas.paste(gambar, mask=gambar.getchannel("A"))
            gambar = alas
        else:
            gambar = gambar.convert("RGB")
        gambar.thumbnail(kotak, Image.Resampling.LANCZOS)
        keluar = BytesIO()
        gambar.save(keluar, "JPEG", quality=82, optimize=True, progressive=True)
    except FotoGalat:
        raise
    except Exception:  # noqa: BLE001 - berkas rusak atau bukan gambar; jangan bocorkan detail teknis
        raise FotoGalat("Berkas bukan foto yang valid. Pilih berkas JPG, PNG, atau WebP.")
    return keluar.getvalue(), gambar.width, gambar.height


def tulis(data):
    """Simpan bytes JPEG dengan nama acak; kembalikan nama berkas."""
    os.makedirs(folder(), exist_ok=True)
    nama = uuid.uuid4().hex + ".jpg"
    with open(os.path.join(folder(), nama), "wb") as f:
        f.write(data)
    return nama


def hapus_berkas(nama):
    if nama and NAMA_BERKAS.fullmatch(nama):
        try:
            os.remove(os.path.join(folder(), nama))
        except OSError:
            pass


def terapkan_sampul(p, baru, hapus, alt, user_id):
    """Pasang, ganti, atau hapus foto sampul pengumuman `p` (belum di-commit).
    Kembalikan (nama_berkas_baru, daftar_berkas_lama): hapus yang lama SETELAH commit berhasil,
    dan hapus yang baru bila commit gagal."""
    lama = p.foto
    usang, nama_baru = [], None
    if baru:
        nama_baru = tulis(baru[0])
        if lama is not None:
            usang.append(lama.berkas)
            lama.berkas, lama.lebar, lama.tinggi, lama.alt = nama_baru, baru[1], baru[2], alt
        else:
            p.foto = FotoBeranda(jenis="acara", berkas=nama_baru, lebar=baru[1], tinggi=baru[2],
                                 alt=alt, created_by_id=user_id)
    elif lama is not None and hapus:
        usang.append(lama.berkas)
        p.foto = None
    elif lama is not None:
        lama.alt = alt
    return nama_baru, usang


def hero_aktif():
    return db.session.scalar(
        select(FotoBeranda).where(FotoBeranda.jenis == "hero").order_by(FotoBeranda.id.desc()).limit(1)
    )


@bp.route("/beranda/foto/<berkas>")
def foto_berkas(berkas):
    """Sajikan foto beranda. Foto pengumuman yang belum tayang hanya terlihat oleh pengurus."""
    if not NAMA_BERKAS.fullmatch(berkas):
        abort(404)
    f = db.session.scalar(select(FotoBeranda).where(FotoBeranda.berkas == berkas))
    if f is None:
        abort(404)
    umum = f.jenis == "hero" or (f.pengumuman is not None and f.pengumuman.terbit)
    if not umum and not (current_user.is_authenticated and (
            current_user.has_permission("warta.manage") or current_user.has_permission("warta.publish"))):
        abort(404)
    resp = send_from_directory(folder(), berkas, mimetype="image/jpeg", max_age=0)
    # Nama berkas acak dan tidak pernah dipakai ulang, jadi aman di-cache lama.
    resp.headers["Cache-Control"] = ("public, max-age=31536000, immutable" if umum
                                     else "private, max-age=600")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    return resp


@bp.post("/warta/kelola/hero")
@permission_required("warta.publish")
def hero_unggah():
    """Ganti foto latar beranda. Langsung tampil untuk umum, jadi hanya penerbit yang boleh."""
    try:
        baru = siapkan(request.files.get("foto"), "hero")
    except FotoGalat as e:
        flash(str(e), "danger")
        return redirect(url_for("warta.pengumuman_list"))
    if baru is None:
        flash("Pilih foto terlebih dahulu.", "danger")
        return redirect(url_for("warta.pengumuman_list"))
    nama = tulis(baru[0])
    lama = db.session.scalars(select(FotoBeranda).where(FotoBeranda.jenis == "hero")).all()
    usang = [x.berkas for x in lama]
    for x in lama:
        db.session.delete(x)
    db.session.add(FotoBeranda(jenis="hero", berkas=nama, lebar=baru[1], tinggi=baru[2],
                               created_by_id=current_user.id))
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        hapus_berkas(nama)
        raise
    for u in usang:
        hapus_berkas(u)
    flash("Foto latar beranda diperbarui.", "success")
    return redirect(url_for("warta.pengumuman_list"))


@bp.post("/warta/kelola/hero/hapus")
@permission_required("warta.publish")
def hero_hapus():
    lama = db.session.scalars(select(FotoBeranda).where(FotoBeranda.jenis == "hero")).all()
    usang = [x.berkas for x in lama]
    for x in lama:
        db.session.delete(x)
    db.session.commit()
    for u in usang:
        hapus_berkas(u)
    flash("Foto latar beranda dihapus.", "success")
    return redirect(url_for("warta.pengumuman_list"))
