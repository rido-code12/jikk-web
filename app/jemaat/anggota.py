import re
from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.auth.decorators import permission_required
from app.extensions import db
from app.jemaat import bp
from app.models import Jemaat, KategoriJemaat, KeanggotaanOIG, Keluarga, PresensiAnak
from app.models.jemaat import HUBUNGAN, JENIS_KELAMIN, STATUS, STATUS_NIKAH
from app.util import hari_ini

FIELD = (
    "nama_lengkap", "nik", "jenis_kelamin", "tempat_lahir", "tanggal_lahir",
    "hubungan",  "status_pernikahan", "sudah_baptis", "tanggal_baptis", "sudah_sidi", "tanggal_sidi",
    "no_hp", "status",
)
PERAN_OIG = [("", "Bukan anggota"), ("anggota", "Anggota"), ("pengurus", "Pengurus")]
POLA_HP = re.compile(r"^[0-9+\-() ]+$")


def _daftar_kategori():
    return db.session.scalars(select(KategoriJemaat).order_by(KategoriJemaat.id)).all()


def _tanggal(teks, nama, galat):
    """Baca tanggal ISO (YYYY-MM-DD) dari input type=date. Tidak boleh di masa depan."""
    if not teks:
        return None
    try:
        nilai = date.fromisoformat(teks)
    except ValueError:
        galat.append(f"{nama} tidak valid.")
        return None
    if nilai > hari_ini():
        galat.append(f"{nama} tidak boleh di masa depan.")
        return None
    if nilai.year < 1900:
        galat.append(f"{nama} tidak masuk akal (sebelum tahun 1900).")
        return None
    return nilai


def _baca_form(keluarga, kategori, jemaat_id=None):
    """Kembalikan (data mentah, oig mentah, nilai siap simpan, nik, daftar OIG, galat)."""
    boleh_nik = current_user.has_permission("jemaat.sensitive")
    data = {k: request.form.get(k, "").strip() for k in FIELD}
    if not boleh_nik:
        data["nik"] = ""
    galat = []

    if not data["nama_lengkap"]:
        galat.append("Nama lengkap wajib diisi.")
    elif len(data["nama_lengkap"]) > 120:
        galat.append("Nama lengkap maksimal 120 karakter.")

    if data["jenis_kelamin"] not in dict(JENIS_KELAMIN):
        galat.append("Jenis kelamin wajib dipilih.")
    if data["hubungan"] not in dict(HUBUNGAN):
        galat.append("Hubungan dalam keluarga tidak valid.")
    if data["status_pernikahan"] and data["status_pernikahan"] not in dict(STATUS_NIKAH):
           galat.append("Status pernikahan tidak valid.")
    elif data["status_pernikahan"] == "janda" and data["jenis_kelamin"] != "P":
           galat.append("Status 'Janda' hanya untuk jenis kelamin perempuan.")
    elif data["status_pernikahan"] == "duda" and data["jenis_kelamin"] != "L":
           galat.append("Status 'Duda' hanya untuk jenis kelamin laki-laki.")
    if data["status"] not in dict(STATUS):
        galat.append("Status tidak valid.")
    if len(data["tempat_lahir"]) > 80:
        galat.append("Tempat lahir maksimal 80 karakter.")

    if data["no_hp"]:
        if len(data["no_hp"]) > 20 or not POLA_HP.match(data["no_hp"]):
            galat.append("No. HP hanya boleh angka, spasi, + - ( ) dan maksimal 20 karakter.")

    # Satu keluarga hanya punya satu kepala keluarga.
    if data["hubungan"] == "kepala":
        sama = select(Jemaat.id).where(
            Jemaat.keluarga_id == keluarga.id, Jemaat.hubungan == "kepala"
        )
        if jemaat_id:
            sama = sama.where(Jemaat.id != jemaat_id)
        if db.session.scalar(sama):
            galat.append("Keluarga ini sudah punya kepala keluarga.")

    nik = None
    if boleh_nik and data["nik"]:
        if not (data["nik"].isascii() and data["nik"].isdigit() and len(data["nik"]) == 16):
            galat.append("NIK harus tepat 16 digit angka.")
        else:
            sama = select(Jemaat.id).where(Jemaat.nik == data["nik"])
            if jemaat_id:
                sama = sama.where(Jemaat.id != jemaat_id)
            if db.session.scalar(sama):
                galat.append("NIK ini sudah terdaftar pada anggota lain.")
            else:
                nik = data["nik"]

    lahir = _tanggal(data["tanggal_lahir"], "Tanggal lahir", galat)

    baptis = bool(request.form.get("sudah_baptis"))
    sidi = bool(request.form.get("sudah_sidi"))
    data["sudah_baptis"] = "1" if baptis else ""
    data["sudah_sidi"] = "1" if sidi else ""
    tgl_baptis = _tanggal(data["tanggal_baptis"], "Tanggal baptis", galat)
    tgl_sidi = _tanggal(data["tanggal_sidi"], "Tanggal sidi", galat)
    if tgl_baptis and not baptis:
        galat.append("Tanggal baptis diisi, tetapi 'Sudah baptis' tidak dicentang.")
    if tgl_sidi and not sidi:
        galat.append("Tanggal sidi diisi, tetapi 'Sudah sidi' tidak dicentang.")
    if sidi and not baptis:
        galat.append("Sidi mensyaratkan sudah baptis.")
    if lahir and tgl_baptis and tgl_baptis < lahir:
        galat.append("Tanggal baptis tidak boleh sebelum tanggal lahir.")
    if lahir and tgl_sidi and tgl_sidi < lahir:
        galat.append("Tanggal sidi tidak boleh sebelum tanggal lahir.")
    if tgl_baptis and tgl_sidi and tgl_sidi < tgl_baptis:
        galat.append("Tanggal sidi tidak boleh sebelum tanggal baptis.")

    # Keanggotaan OIG: boleh di beberapa OIG, tetapi pengurus hanya di satu.
    oig, oig_valid, pengurus = {}, [], []
    for k in kategori:
        peran = request.form.get(f"oig_{k.id}", "").strip()
        jabatan = request.form.get(f"jabatan_{k.id}", "").strip()
        oig[k.id] = {"peran": peran, "jabatan": jabatan}
        if peran not in ("", "anggota", "pengurus"):
            galat.append(f"Pilihan {k.kode} tidak valid.")
            continue
        if len(jabatan) > 60:
            galat.append(f"Jabatan di {k.kode} maksimal 60 karakter.")
            continue
        if peran == "pengurus":
            pengurus.append(k.kode)
            if not jabatan:
                galat.append(f"Jabatan di {k.kode} wajib diisi untuk pengurus.")
        if peran:
            oig_valid.append((k.id, peran, jabatan if peran == "pengurus" else ""))
    if len(pengurus) > 1:
        galat.append(
            "Satu orang hanya boleh menjadi pengurus di satu OIG "
            f"(dipilih: {', '.join(pengurus)}). Jadikan anggota di OIG lainnya."
        )

    nilai = {
        "nama_lengkap": data["nama_lengkap"],
        "jenis_kelamin": data["jenis_kelamin"],
        "tempat_lahir": data["tempat_lahir"],
        "tanggal_lahir": lahir,
        "hubungan": data["hubungan"],
        "status_pernikahan": data["status_pernikahan"] or None,
        "sudah_baptis": baptis,
        "tanggal_baptis": tgl_baptis if baptis else None,
        "sudah_sidi": sidi,
        "tanggal_sidi": tgl_sidi if sidi else None,
        "no_hp": data["no_hp"],
        "status": data["status"],
    }
    return data, oig, nilai, nik, oig_valid, galat


def _simpan(jemaat, keluarga, nilai, nik, oig_valid):
    """Terapkan nilai ke `jemaat` dan ganti seluruh keanggotaan OIG-nya."""
    boleh_nik = current_user.has_permission("jemaat.sensitive")
    for kolom, isi in nilai.items():
        setattr(jemaat, kolom, isi)
    if boleh_nik:
        jemaat.nik = nik
    jemaat.keluarga = keluarga
    if jemaat.id is not None:
        # Hapus keanggotaan lama LEBIH DULU (flush), karena unit-of-work menjalankan
        # INSERT sebelum DELETE dan itu bisa menabrak UNIQUE jabatan.
        jemaat.keanggotaan.clear()
        db.session.flush()
    for kategori_id, peran, jabatan in oig_valid:
        jemaat.keanggotaan.append(
            KeanggotaanOIG(kategori_id=kategori_id, peran=peran, jabatan=jabatan)
        )
    db.session.add(jemaat)


def _data_awal():
    return {k: "" for k in FIELD} | {"hubungan": "anak", "status": "aktif"}


def _render_form(judul, keluarga, data, oig, kategori, jemaat=None):
    return render_template(
        "jemaat/anggota_form.html",
        judul=judul, keluarga=keluarga, data=data, oig=oig, kategori=kategori,
        jemaat=jemaat, JENIS_KELAMIN=JENIS_KELAMIN, HUBUNGAN=HUBUNGAN,
        STATUS=STATUS, STATUS_NIKAH=STATUS_NIKAH, PERAN_OIG=PERAN_OIG,
    )


@bp.route("/keluarga/<int:keluarga_id>/anggota/tambah", methods=["GET", "POST"])
@permission_required("jemaat.manage")
def anggota_tambah(keluarga_id):
    keluarga = db.get_or_404(Keluarga, keluarga_id)
    kategori = _daftar_kategori()
    data, oig = _data_awal(), {k.id: {"peran": "", "jabatan": ""} for k in kategori}
    if request.method == "POST":
        data, oig, nilai, nik, oig_valid, galat = _baca_form(keluarga, kategori)
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            try:
                jemaat = Jemaat()
                _simpan(jemaat, keluarga, nilai, nik, oig_valid)
                db.session.commit()
                flash(f"{jemaat.nama_lengkap} ditambahkan ke keluarga.", "success")
                return redirect(url_for("jemaat.keluarga_detail", keluarga_id=keluarga.id))
            except IntegrityError:
                db.session.rollback()
                flash("Data bentrok dengan data yang sudah ada (mis. NIK ganda). Periksa kembali.", "danger")
    return _render_form(f"Tambah anggota · keluarga {keluarga.nama_kepala}", keluarga, data, oig, kategori)


@bp.route("/anggota/<int:jemaat_id>")
@permission_required("jemaat.view")
def anggota_detail(jemaat_id):
    jemaat = db.session.scalar(
        select(Jemaat)
        .where(Jemaat.id == jemaat_id)
        .options(selectinload(Jemaat.keanggotaan).joinedload(KeanggotaanOIG.kategori))
    )
    if jemaat is None:
        abort(404)
    return render_template(
        "jemaat/anggota_detail.html", j=jemaat,
        JENIS_KELAMIN=dict(JENIS_KELAMIN),HUBUNGAN=dict(HUBUNGAN), STATUS=dict(STATUS), STATUS_NIKAH=dict(STATUS_NIKAH),
    )


@bp.route("/anggota/<int:jemaat_id>/ubah", methods=["GET", "POST"])
@permission_required("jemaat.manage")
def anggota_ubah(jemaat_id):
    jemaat = db.get_or_404(Jemaat, jemaat_id)
    keluarga = jemaat.keluarga
    kategori = _daftar_kategori()
    data = {
        "nama_lengkap": jemaat.nama_lengkap,
        "nik": jemaat.nik or "",
        "jenis_kelamin": jemaat.jenis_kelamin,
        "tempat_lahir": jemaat.tempat_lahir,
        "tanggal_lahir": jemaat.tanggal_lahir.isoformat() if jemaat.tanggal_lahir else "",
        "hubungan": jemaat.hubungan,
        "status_pernikahan": jemaat.status_pernikahan or "",
        "sudah_baptis": "1" if jemaat.sudah_baptis else "",
        "tanggal_baptis": jemaat.tanggal_baptis.isoformat() if jemaat.tanggal_baptis else "",
        "sudah_sidi": "1" if jemaat.sudah_sidi else "",
        "tanggal_sidi": jemaat.tanggal_sidi.isoformat() if jemaat.tanggal_sidi else "",
        "no_hp": jemaat.no_hp,
        "status": jemaat.status,
    }
    oig = {k.id: {"peran": "", "jabatan": ""} for k in kategori}
    for a in jemaat.keanggotaan:
        oig[a.kategori_id] = {"peran": a.peran, "jabatan": a.jabatan}

    if request.method == "POST":
        data, oig, nilai, nik, oig_valid, galat = _baca_form(
            keluarga, kategori, jemaat_id=jemaat.id
        )
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            try:
                _simpan(jemaat, keluarga, nilai, nik, oig_valid)
                db.session.commit()
                flash("Perubahan disimpan.", "success")
                return redirect(url_for("jemaat.anggota_detail", jemaat_id=jemaat.id))
            except IntegrityError:
                db.session.rollback()
                flash("Data bentrok dengan data yang sudah ada (mis. NIK ganda). Periksa kembali.", "danger")
                jemaat = db.session.get(Jemaat, jemaat_id)
    return _render_form(f"Ubah anggota · {jemaat.nama_lengkap}", keluarga, data, oig, kategori, jemaat)


@bp.route("/anggota/<int:jemaat_id>/hapus", methods=["POST"])
@permission_required("jemaat.manage")
def anggota_hapus(jemaat_id):
    jemaat = db.get_or_404(Jemaat, jemaat_id)
    keluarga_id, nama = jemaat.keluarga_id, jemaat.nama_lengkap
    # Menghapus anggota ikut menghapus seluruh riwayat presensinya (rekap SM jadi berubah).
    # Orang yang sudah pernah dipresensi dipertahankan; ubah statusnya (pindah/meninggal) saja.
    hadir = db.session.scalar(
        select(func.count(PresensiAnak.id)).where(PresensiAnak.jemaat_id == jemaat.id)
    )
    if hadir:
        flash(
            f"{nama} punya {hadir} catatan presensi Sekolah Minggu yang akan ikut hilang. "
            "Ubah statusnya menjadi Pindah atau Meninggal agar riwayat tetap utuh.",
            "danger",
        )
        return redirect(url_for("jemaat.anggota_detail", jemaat_id=jemaat.id))
    db.session.delete(jemaat)
    db.session.commit()
    flash(f"{nama} dihapus.", "success")
    return redirect(url_for("jemaat.keluarga_detail", keluarga_id=keluarga_id))