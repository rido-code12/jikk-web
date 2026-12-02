import re
from decimal import Decimal, InvalidOperation

from flask import abort, flash, redirect, render_template, request, url_for
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, selectinload

from app.auth.decorators import permission_required
from app.extensions import db
from app.jemaat import bp
from app.models import Jemaat, KeanggotaanOIG, Keluarga, Lokasi, Sektor
from app.models.jemaat import HUBUNGAN, STATUS

PER_HALAMAN = 20
FIELD = ("no_kk", "nama_kepala", "alamat", "area", "sektor_id", "latitude", "longitude")
# "lat, lng" hasil salin dari Google Maps (klik kanan pada peta). Wajib berdesimal titik
# agar tidak tertukar dengan penulisan desimal koma seperti "-0,5021".
TEMPEL = re.compile(r"^\s*(-?\d+\.\d+)\s*[,;]\s*(-?\d+\.\d+)\s*$")

# Batas wilayah Indonesia: menangkap salah ketik dan latitude/longitude tertukar.
LAT_MIN, LAT_MAX = Decimal("-11.5"), Decimal("6.5")
LNG_MIN, LNG_MAX = Decimal("94.5"), Decimal("141.5")


def _daftar_sektor():
    return db.session.scalars(
        select(Sektor).options(selectinload(Sektor.lokasi)).order_by(Sektor.nama)
    ).all()


def kode_area(keluarga):
    if keluarga.lokasi_id:
        return f"l{keluarga.lokasi_id}"
    return f"s{keluarga.sektor_id}" if keluarga.sektor_id else ""


def _baca_area(data, galat):
    """'l<id>' = lokasi (sektornya ikut otomatis), 's<id>' = sektor saja. Kembalikan (sektor_id, lokasi_id).
    Isian lama `sektor_id` tetap diterima bila `area` tidak ada."""
    a = data["area"] or (f"s{data['sektor_id']}" if data["sektor_id"] else "")
    if not a:
        return None, None
    jenis, teks = a[:1], a[1:]
    if jenis in ("l", "s") and teks.isascii() and teks.isdigit():
        if jenis == "l":
            lok = db.session.get(Lokasi, int(teks))
            if lok:
                return lok.sektor_id, lok.id
        elif db.session.get(Sektor, int(teks)):
            return int(teks), None
    galat.append("Sektor/lokasi tidak valid.")
    return None, None


def _baca_koordinat(teks, nama, lo, hi, galat):
    """Ubah teks jadi Decimal 6 desimal. Pesan salah ditambahkan ke `galat`."""
    if not teks:
        return None
    try:
        nilai = Decimal(teks.replace(",", "."))
    except InvalidOperation:
        galat.append(f"{nama} harus berupa angka, contoh: -0.502100")
        return None
    if not nilai.is_finite() or not (lo <= nilai <= hi):
        galat.append(
            f"{nama} harus antara {lo} dan {hi} (wilayah Indonesia). "
            "Periksa apakah latitude dan longitude tertukar."
        )
        return None
    return nilai.quantize(Decimal("0.000001"))


def _baca_form(keluarga_id=None):
    """Kembalikan (data mentah untuk ditampilkan ulang, nilai siap simpan, galat)."""
    data = {k: request.form.get(k, "").strip() for k in FIELD}
    galat = []

    if not data["no_kk"]:
        galat.append("No. KK wajib diisi.")
    elif len(data["no_kk"]) > 30:
        galat.append("No. KK maksimal 30 karakter.")
    else:
        sama = select(Keluarga.id).where(Keluarga.no_kk == data["no_kk"])
        if keluarga_id:
            sama = sama.where(Keluarga.id != keluarga_id)
        if db.session.scalar(sama):
            galat.append(f"No. KK '{data['no_kk']}' sudah terdaftar.")

    if not data["nama_kepala"]:
        galat.append("Nama kepala keluarga wajib diisi.")
    elif len(data["nama_kepala"]) > 120:
        galat.append("Nama kepala keluarga maksimal 120 karakter.")

    if len(data["alamat"]) > 1000:
        galat.append("Alamat maksimal 1000 karakter.")

    sektor_id, lokasi_id = _baca_area(data, galat)

    if data["longitude"] == "":
        m = TEMPEL.match(data["latitude"])
        if m:
            data["latitude"], data["longitude"] = m.group(1), m.group(2)
    lat = _baca_koordinat(data["latitude"], "Latitude", LAT_MIN, LAT_MAX, galat)
    lng = _baca_koordinat(data["longitude"], "Longitude", LNG_MIN, LNG_MAX, galat)
    if (data["latitude"] == "") != (data["longitude"] == ""):
        galat.append("Latitude dan longitude harus diisi keduanya atau dikosongkan keduanya.")

    nilai = {
        "no_kk": data["no_kk"],
        "nama_kepala": data["nama_kepala"],
        "alamat": data["alamat"],
        "sektor_id": sektor_id,
        "lokasi_id": lokasi_id,
        "latitude": lat,
        "longitude": lng,
    }
    return data, nilai, galat


@bp.route("/keluarga")
@permission_required("jemaat.view")
def keluarga_list():
    q = request.args.get("q", "").strip()
    sektor_filter = request.args.get("sektor", "").strip()
    lokasi_filter = request.args.get("lokasi", "").strip()
    halaman = request.args.get("page", 1, type=int)

    kondisi = []
    if q:
        kondisi.append(
            or_(
                Keluarga.no_kk.contains(q, autoescape=True),
                Keluarga.nama_kepala.contains(q, autoescape=True),
            )
        )
    if sektor_filter == "0":
        kondisi.append(Keluarga.sektor_id.is_(None))
    elif sektor_filter.isascii() and sektor_filter.isdigit():
        kondisi.append(Keluarga.sektor_id == int(sektor_filter))
    if lokasi_filter == "0":
        kondisi.append(Keluarga.lokasi_id.is_(None))
    elif lokasi_filter.isascii() and lokasi_filter.isdigit():
        kondisi.append(Keluarga.lokasi_id == int(lokasi_filter))

    total = db.session.scalar(select(func.count(Keluarga.id)).where(*kondisi))
    total_halaman = max(1, -(-total // PER_HALAMAN))
    halaman = max(1, min(halaman, total_halaman))

    jumlah = (
        select(func.count(Jemaat.id))
        .where(Jemaat.keluarga_id == Keluarga.id)
        .correlate(Keluarga)
        .scalar_subquery()
    )
    baris = db.session.execute(
        select(Keluarga, jumlah)
        .where(*kondisi)
        .options(joinedload(Keluarga.sektor), joinedload(Keluarga.lokasi))
        .order_by(Keluarga.nama_kepala, Keluarga.id)
        .limit(PER_HALAMAN)
        .offset((halaman - 1) * PER_HALAMAN)
    ).all()

    return render_template(
        "jemaat/keluarga_list.html",
        baris=baris, q=q, sektor_filter=sektor_filter, lokasi_filter=lokasi_filter,
        daftar_sektor=_daftar_sektor(),
        total=total, halaman=halaman, total_halaman=total_halaman,
    )


@bp.route("/keluarga/tambah", methods=["GET", "POST"])
@permission_required("jemaat.manage")
def keluarga_tambah():
    data = {k: "" for k in FIELD}
    if request.method == "POST":
        data, nilai, galat = _baca_form()
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            try:
                keluarga = Keluarga(**nilai)
                db.session.add(keluarga)
                db.session.commit()
                flash("Keluarga ditambahkan.", "success")
                return redirect(url_for("jemaat.keluarga_detail", keluarga_id=keluarga.id))
            except IntegrityError:
                db.session.rollback()
                flash(f"No. KK '{nilai['no_kk']}' sudah terdaftar.", "danger")
    return render_template(
        "jemaat/keluarga_form.html",
        judul="Tambah keluarga", data=data, daftar_sektor=_daftar_sektor(),
    )


@bp.route("/keluarga/<int:keluarga_id>")
@permission_required("jemaat.view")
def keluarga_detail(keluarga_id):
    keluarga = db.session.scalar(
        select(Keluarga)
        .where(Keluarga.id == keluarga_id)
        .options(
            selectinload(Keluarga.anggota)
            .selectinload(Jemaat.keanggotaan)
            .joinedload(KeanggotaanOIG.kategori)
        )
    )
    if keluarga is None:
        abort(404)
    anggota = sorted(
        keluarga.anggota,
        key=lambda j: (j.tanggal_lahir is None, j.tanggal_lahir or 0, j.id),
    )
    return render_template(
        "jemaat/keluarga_detail.html", keluarga=keluarga, anggota=anggota,
        HUBUNGAN=dict(HUBUNGAN), STATUS=dict(STATUS),
    )


@bp.route("/keluarga/<int:keluarga_id>/ubah", methods=["GET", "POST"])
@permission_required("jemaat.manage")
def keluarga_ubah(keluarga_id):
    keluarga = db.get_or_404(Keluarga, keluarga_id)
    data = {
        "no_kk": keluarga.no_kk,
        "nama_kepala": keluarga.nama_kepala,
        "alamat": keluarga.alamat,
        "area": kode_area(keluarga),
        "sektor_id": "",
        "latitude": "" if keluarga.latitude is None else str(keluarga.latitude),
        "longitude": "" if keluarga.longitude is None else str(keluarga.longitude),
    }
    if request.method == "POST":
        data, nilai, galat = _baca_form(keluarga_id=keluarga.id)
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            try:
                for kolom, isi in nilai.items():
                    setattr(keluarga, kolom, isi)
                db.session.commit()
                flash("Perubahan disimpan.", "success")
                return redirect(url_for("jemaat.keluarga_detail", keluarga_id=keluarga.id))
            except IntegrityError:
                db.session.rollback()
                flash(f"No. KK '{nilai['no_kk']}' sudah terdaftar.", "danger")
    return render_template(
        "jemaat/keluarga_form.html",
        judul="Ubah keluarga", data=data, daftar_sektor=_daftar_sektor(),
        keluarga=keluarga,
    )


@bp.route("/keluarga/<int:keluarga_id>/hapus", methods=["POST"])
@permission_required("jemaat.manage")
def keluarga_hapus(keluarga_id):
    keluarga = db.get_or_404(Keluarga, keluarga_id)
    jumlah = db.session.scalar(
        select(func.count(Jemaat.id)).where(Jemaat.keluarga_id == keluarga.id)
    )
    if jumlah:
        flash(
            f"Keluarga ini masih memiliki {jumlah} anggota. "
            "Hapus atau pindahkan anggotanya dulu.",
            "danger",
        )
        return redirect(url_for("jemaat.keluarga_detail", keluarga_id=keluarga.id))
    nama = keluarga.nama_kepala
    db.session.delete(keluarga)
    db.session.commit()
    flash(f"Keluarga {nama} dihapus.", "success")
    return redirect(url_for("jemaat.keluarga_list"))
