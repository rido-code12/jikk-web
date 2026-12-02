import re
from datetime import date, datetime, timezone

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, selectinload

from app.auth.decorators import permission_required
from app.aset import bp
from app.aset.skor import BATAS_SEDANG, BATAS_TINGGI, BOBOT, hitung
from app.extensions import db
from app.models import Aset, KategoriAset, RiwayatKondisi
from app.models.aset import KONDISI, STATUS_ASET, SUMBER
from app.warta.tabel import format_uang, parse_uang
from app.util import hari_ini, utcnow

PER_HALAMAN = 20
TGL_MIN = date(1900, 1, 1)
POLA_KODE = re.compile(r"^[A-Z0-9][A-Z0-9./_-]{0,39}$")
KONDISI_D, SUMBER_D, STATUS_D = dict(KONDISI), dict(SUMBER), dict(STATUS_ASET)
FIELD = ("kode_barang", "nama", "kategori_id", "lokasi", "nilai_perolehan",
         "tanggal_perolehan", "sumber", "kondisi", "catatan")


def _sekarang():
    return utcnow()


def _kategori():
    return db.session.scalars(select(KategoriAset).order_by(KategoriAset.nama)).all()


def _tanggal(teks):
    """'YYYY-MM-DD' -> date, selain itu None (strptime menerima angka non-ASCII)."""
    if not (teks.isascii() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", teks)):
        return None
    try:
        return date.fromisoformat(teks)
    except ValueError:
        return None


def _baca_form(aset=None):
    """(data mentah, nilai siap simpan, galat). `aset` terisi saat mengubah."""
    data = {k: request.form.get(k, "").strip() for k in FIELD}
    galat = []

    kode = data["kode_barang"].upper()
    if not kode:
        galat.append("Kode barang wajib diisi.")
    elif not POLA_KODE.match(kode):
        galat.append("Kode barang hanya boleh huruf, angka, titik, garis miring, "
                     "garis bawah, dan tanda hubung (maks. 40 karakter).")
    else:
        sama = select(Aset.id).where(Aset.kode_barang == kode)
        if aset is not None:
            sama = sama.where(Aset.id != aset.id)
        if db.session.scalar(sama):
            galat.append(f"Kode barang '{kode}' sudah dipakai aset lain.")

    if not data["nama"]:
        galat.append("Nama aset wajib diisi.")
    elif len(data["nama"]) > 150:
        galat.append("Nama aset maksimal 150 karakter.")

    kategori_id = None
    kt = data["kategori_id"]
    if kt.isascii() and kt.isdigit() and db.session.get(KategoriAset, int(kt)):
        kategori_id = int(kt)
    else:
        galat.append("Pilih kategori aset.")

    if len(data["lokasi"]) > 120:
        galat.append("Lokasi maksimal 120 karakter.")
    if len(data["catatan"]) > 1000:
        galat.append("Catatan maksimal 1000 karakter.")

    nilai = None
    if not data["nilai_perolehan"]:
        galat.append("Nilai perolehan wajib diisi (isi 0 jika tidak bernilai).")
    else:
        try:
            nilai = parse_uang(data["nilai_perolehan"])
            if nilai is None:
                galat.append("Nilai perolehan wajib diisi (isi 0 jika tidak bernilai).")
        except ValueError:
            galat.append("Nilai perolehan harus berupa angka rupiah tanpa minus/desimal, "
                         "contoh: 2.500.000.")

    tgl = None
    if not data["tanggal_perolehan"]:
        galat.append("Tanggal perolehan wajib diisi.")
    else:
        tgl = _tanggal(data["tanggal_perolehan"])
        if tgl is None:
            galat.append("Tanggal perolehan tidak valid.")
        elif tgl > hari_ini():
            galat.append("Tanggal perolehan tidak boleh lebih dari hari ini.")
            tgl = None
        elif tgl < TGL_MIN:
            galat.append("Tanggal perolehan terlalu lama.")
            tgl = None

    if data["sumber"] not in SUMBER_D:
        galat.append("Pilih sumber perolehan.")
    if aset is None and data["kondisi"] not in KONDISI_D:
        galat.append("Pilih kondisi awal aset.")

    hasil = {
        "kode_barang": kode, "nama": data["nama"], "kategori_id": kategori_id,
        "lokasi": data["lokasi"], "nilai_perolehan": nilai, "tanggal_perolehan": tgl,
        "sumber": data["sumber"], "catatan": data["catatan"],
    }
    if aset is None:
        hasil["kondisi"] = data["kondisi"]
    return data, hasil, galat


def _bisa_diedit(a):
    return a.status in ("draf", "ditolak")


@bp.route("/")
@permission_required("aset.view")
def daftar():
    q = request.args.get("q", "").strip()
    kat = request.args.get("kategori", "").strip()
    kon = request.args.get("kondisi", "").strip()
    sts = request.args.get("status", "").strip()
    halaman = request.args.get("page", 1, type=int)

    kondisi = []
    if q:
        kondisi.append(or_(Aset.kode_barang.contains(q, autoescape=True),
                           Aset.nama.contains(q, autoescape=True),
                           Aset.lokasi.contains(q, autoescape=True)))
    if kat.isascii() and kat.isdigit():
        kondisi.append(Aset.kategori_id == int(kat))
    if kon in KONDISI_D:
        kondisi.append(Aset.kondisi == kon)
    if sts in STATUS_D:
        kondisi.append(Aset.status == sts)

    total = db.session.scalar(select(func.count(Aset.id)).where(*kondisi))
    total_halaman = max(1, -(-total // PER_HALAMAN))
    halaman = max(1, min(halaman, total_halaman))
    baris = db.session.scalars(
        select(Aset).where(*kondisi).options(joinedload(Aset.kategori))
        .order_by(Aset.kode_barang).limit(PER_HALAMAN).offset((halaman - 1) * PER_HALAMAN)
    ).all()
    menunggu = db.session.scalar(select(func.count(Aset.id)).where(Aset.status == "diajukan"))
    return render_template(
        "aset/daftar.html", baris=baris, q=q, kat=kat, kon=kon, sts=sts,
        kategori=_kategori(), KONDISI=KONDISI, STATUS=STATUS_ASET, KONDISI_D=KONDISI_D,
        STATUS_D=STATUS_D, total=total, halaman=halaman, total_halaman=total_halaman,
        menunggu=menunggu, format_uang=format_uang,
    )


def _form(judul, data, aset=None):
    return render_template(
        "aset/form.html", judul=judul, data=data, aset=aset, kategori=_kategori(),
        KONDISI=KONDISI, SUMBER=SUMBER, hari=hari_ini().isoformat(),
    )


@bp.route("/tambah", methods=["GET", "POST"])
@permission_required("aset.manage")
def tambah():
    data = {k: "" for k in FIELD}
    data.update(sumber="kas", kondisi="baik")
    if request.method == "POST":
        data, nilai, galat = _baca_form()
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            try:
                kondisi_awal = nilai["kondisi"]
                aset = Aset(**nilai, status="draf", dibuat_oleh_id=current_user.id)
                aset.riwayat.append(RiwayatKondisi(
                    kondisi=kondisi_awal, tanggal=nilai["tanggal_perolehan"],
                    catatan="Kondisi awal", dicatat_oleh_id=current_user.id))
                db.session.add(aset)
                db.session.commit()
                flash("Aset disimpan sebagai draf. Ajukan untuk pengesahan bila sudah benar.",
                      "success")
                return redirect(url_for("aset.detail", aset_id=aset.id))
            except IntegrityError:
                db.session.rollback()
                flash(f"Kode barang '{nilai['kode_barang']}' sudah dipakai aset lain.", "danger")
    return _form("Tambah aset", data)


@bp.route("/<int:aset_id>")
@permission_required("aset.view")
def detail(aset_id):
    aset = db.session.scalar(
        select(Aset).where(Aset.id == aset_id).options(joinedload(Aset.kategori))
    )
    if aset is None:
        abort(404)
    pengesah_boleh = (
        aset.status == "diajukan"
        and current_user.id not in (aset.dibuat_oleh_id, aset.diajukan_oleh_id)
    )
    skor = hitung(aset) if aset.status == "disahkan" else None
    return render_template(
        "aset/detail.html", aset=aset, skor=skor, BOBOT=BOBOT, riwayat=list(reversed(aset.riwayat)),
        KONDISI_D=KONDISI_D, SUMBER_D=SUMBER_D, STATUS_D=STATUS_D,
        format_uang=format_uang, pengesah_boleh=pengesah_boleh,
    )


@bp.route("/<int:aset_id>/ubah", methods=["GET", "POST"])
@permission_required("aset.manage")
def ubah(aset_id):
    aset = db.get_or_404(Aset, aset_id)
    if not _bisa_diedit(aset):
        flash("Aset yang sedang diajukan atau sudah disahkan tidak dapat diubah.", "danger")
        return redirect(url_for("aset.detail", aset_id=aset.id))
    data = {
        "kode_barang": aset.kode_barang, "nama": aset.nama, "kategori_id": str(aset.kategori_id),
        "lokasi": aset.lokasi, "nilai_perolehan": str(aset.nilai_perolehan),
        "tanggal_perolehan": aset.tanggal_perolehan.isoformat(), "sumber": aset.sumber,
        "kondisi": aset.kondisi, "catatan": aset.catatan,
    }
    if request.method == "POST":
        data, nilai, galat = _baca_form(aset)
        if galat:
            data["kondisi"] = aset.kondisi
            for g in galat:
                flash(g, "danger")
        else:
            try:
                for k, v in nilai.items():
                    setattr(aset, k, v)
                if aset.status == "ditolak":
                    aset.status = "draf"
                    aset.alasan_tolak = ""
                # kondisi awal ikut tanggal perolehan bila belum ada riwayat lain
                if len(aset.riwayat) == 1:
                    aset.riwayat[0].tanggal = aset.tanggal_perolehan
                elif aset.riwayat and aset.riwayat[0].tanggal < aset.tanggal_perolehan:
                    db.session.rollback()
                    flash("Tanggal perolehan tidak boleh setelah riwayat kondisi pertama "
                          f"({aset.riwayat[0].tanggal.isoformat()}).", "danger")
                    return _form("Ubah aset", data, aset)
                db.session.commit()
                flash("Aset diperbarui.", "success")
                return redirect(url_for("aset.detail", aset_id=aset.id))
            except IntegrityError:
                db.session.rollback()
                flash(f"Kode barang '{nilai['kode_barang']}' sudah dipakai aset lain.", "danger")
    return _form("Ubah aset", data, aset)


def _kunci(aset_id):
    aset = db.session.get(Aset, aset_id, with_for_update=True)
    if aset is None:
        abort(404)
    return aset


@bp.post("/<int:aset_id>/hapus")
@permission_required("aset.manage")
def hapus(aset_id):
    aset = _kunci(aset_id)
    if not _bisa_diedit(aset):
        db.session.rollback()
        flash("Hanya aset berstatus draf atau ditolak yang dapat dihapus.", "danger")
        return redirect(url_for("aset.detail", aset_id=aset_id))
    db.session.delete(aset)
    db.session.commit()
    flash("Aset dihapus.", "success")
    return redirect(url_for("aset.daftar"))


@bp.post("/<int:aset_id>/ajukan")
@permission_required("aset.manage")
def ajukan(aset_id):
    aset = _kunci(aset_id)
    if not _bisa_diedit(aset):
        db.session.rollback()
        flash("Aset ini tidak dalam status draf atau ditolak.", "danger")
        return redirect(url_for("aset.detail", aset_id=aset_id))
    aset.status = "diajukan"
    aset.diajukan_oleh_id = current_user.id
    aset.diajukan_at = _sekarang()
    aset.alasan_tolak = ""
    db.session.commit()
    flash("Aset diajukan untuk pengesahan.", "success")
    return redirect(url_for("aset.detail", aset_id=aset_id))


def _periksa_pengesah(aset):
    """Pesan galat bila aset tak bisa disahkan/ditolak oleh pengguna ini, atau None."""
    if aset.status != "diajukan":
        return "Aset ini tidak sedang menunggu pengesahan."
    if current_user.id in (aset.dibuat_oleh_id, aset.diajukan_oleh_id):
        return "Anda tidak dapat mengesahkan atau menolak aset yang Anda input/ajukan sendiri."
    return None


@bp.post("/<int:aset_id>/sahkan")
@permission_required("aset.approve")
def sahkan(aset_id):
    aset = _kunci(aset_id)
    pesan = _periksa_pengesah(aset)
    if pesan:
        db.session.rollback()
        flash(pesan, "danger")
        return redirect(url_for("aset.detail", aset_id=aset_id))
    aset.status = "disahkan"
    aset.disahkan_oleh_id = current_user.id
    aset.disahkan_at = _sekarang()
    aset.alasan_tolak = ""
    db.session.commit()
    flash("Aset disahkan.", "success")
    return redirect(url_for("aset.detail", aset_id=aset_id))


@bp.post("/<int:aset_id>/tolak")
@permission_required("aset.approve")
def tolak(aset_id):
    aset = _kunci(aset_id)
    pesan = _periksa_pengesah(aset)
    alasan = request.form.get("alasan", "").strip()
    if not pesan and not alasan:
        pesan = "Alasan penolakan wajib diisi."
    elif not pesan and len(alasan) > 255:
        pesan = "Alasan penolakan maksimal 255 karakter."
    if pesan:
        db.session.rollback()
        flash(pesan, "danger")
        return redirect(url_for("aset.detail", aset_id=aset_id))
    aset.status = "ditolak"
    aset.alasan_tolak = alasan
    aset.disahkan_oleh_id = None
    aset.disahkan_at = None
    db.session.commit()
    flash("Aset ditolak dan dikembalikan ke pengaju.", "success")
    return redirect(url_for("aset.detail", aset_id=aset_id))


@bp.post("/<int:aset_id>/buka")
@permission_required("aset.approve")
def buka(aset_id):
    """Buka kembali aset yang sudah disahkan untuk koreksi data inti (kembali ke draf)."""
    aset = _kunci(aset_id)
    if aset.status != "disahkan":
        db.session.rollback()
        flash("Hanya aset yang sudah disahkan yang dapat dibuka kembali.", "danger")
        return redirect(url_for("aset.detail", aset_id=aset_id))
    aset.status = "draf"
    aset.disahkan_oleh_id = None
    aset.disahkan_at = None
    aset.diajukan_oleh_id = None
    aset.diajukan_at = None
    db.session.commit()
    flash("Aset dibuka kembali sebagai draf. Setelah dikoreksi, ajukan ulang.", "success")
    return redirect(url_for("aset.detail", aset_id=aset_id))


@bp.route("/<int:aset_id>/kondisi", methods=["GET", "POST"])
@permission_required("aset.manage")
def catat_kondisi(aset_id):
    aset = _kunci(aset_id) if request.method == "POST" else db.get_or_404(Aset, aset_id)
    if aset.status == "diajukan":
        db.session.rollback()
        flash("Aset sedang menunggu pengesahan; kondisi belum dapat dicatat.", "danger")
        return redirect(url_for("aset.detail", aset_id=aset_id))
    terakhir = aset.riwayat[-1] if aset.riwayat else None
    data = {"kondisi": "", "tanggal": hari_ini().isoformat(), "catatan": ""}
    if request.method == "POST":
        data = {k: request.form.get(k, "").strip() for k in data}
        galat = []
        if data["kondisi"] not in KONDISI_D:
            galat.append("Pilih kondisi aset.")
        elif terakhir and data["kondisi"] == terakhir.kondisi:
            galat.append(f"Kondisi saat ini sudah '{KONDISI_D[terakhir.kondisi]}'. "
                         "Pilih kondisi yang berbeda.")
        tgl = _tanggal(data["tanggal"])
        if tgl is None:
            galat.append("Tanggal tidak valid.")
        elif tgl > hari_ini():
            galat.append("Tanggal tidak boleh lebih dari hari ini.")
        elif tgl < aset.tanggal_perolehan:
            galat.append("Tanggal tidak boleh sebelum tanggal perolehan aset "
                         f"({aset.tanggal_perolehan.isoformat()}).")
        elif terakhir and tgl < terakhir.tanggal:
            galat.append("Tanggal tidak boleh sebelum catatan kondisi terakhir "
                         f"({terakhir.tanggal.isoformat()}).")
        if len(data["catatan"]) > 255:
            galat.append("Catatan maksimal 255 karakter.")
        if galat:
            db.session.rollback()
            for g in galat:
                flash(g, "danger")
        else:
            aset.riwayat.append(RiwayatKondisi(
                kondisi=data["kondisi"], tanggal=tgl, catatan=data["catatan"],
                dicatat_oleh_id=current_user.id))
            aset.kondisi = data["kondisi"]
            db.session.commit()
            flash("Kondisi aset dicatat.", "success")
            return redirect(url_for("aset.detail", aset_id=aset_id))
    return render_template(
        "aset/kondisi_form.html", aset=aset, data=data, KONDISI=KONDISI,
        KONDISI_D=KONDISI_D, hari=hari_ini().isoformat(),
    )


# ---- Langkah 17: ringkasan, prioritas, cetak ---------------------------------

def _prioritas():
    """Semua aset yang SUDAH DISAHKAN beserta skornya, urut skor tertinggi."""
    daftar = db.session.scalars(
        select(Aset).where(Aset.status == "disahkan")
        .options(joinedload(Aset.kategori), selectinload(Aset.riwayat))
    ).all()
    hasil = [(a, hitung(a)) for a in daftar]
    hasil.sort(key=lambda x: (-x[1].total, x[0].kode_barang))
    return hasil


def _rekap_kategori():
    """[(nama kategori, {baik, perlu_perbaikan, rusak_berat, jumlah, nilai})] untuk
    aset yang sudah disahkan, termasuk kategori kosong; plus total."""
    peta = {k.nama: dict.fromkeys(("baik", "perlu_perbaikan", "rusak_berat", "jumlah", "nilai"), 0)
            for k in _kategori()}
    baris = db.session.execute(
        select(KategoriAset.nama, Aset.kondisi, func.count(Aset.id), func.coalesce(func.sum(Aset.nilai_perolehan), 0))
        .join(Aset, Aset.kategori_id == KategoriAset.id)
        .where(Aset.status == "disahkan").group_by(KategoriAset.nama, Aset.kondisi)
    ).all()
    for nama, kon, n, nilai in baris:
        d = peta[nama]
        d[kon] += n
        d["jumlah"] += n
        d["nilai"] += int(nilai)
    total = {k: sum(d[k] for d in peta.values()) for k in ("baik", "perlu_perbaikan", "rusak_berat", "jumlah", "nilai")}
    return list(peta.items()), total


def _konteks_laporan():
    rekap, total = _rekap_kategori()
    prioritas = _prioritas()
    belum = db.session.scalar(select(func.count(Aset.id)).where(Aset.status != "disahkan"))
    return dict(
        rekap=rekap, total=total, prioritas=prioritas, belum=belum,
        format_uang=format_uang, KONDISI_D=KONDISI_D,
        BATAS_TINGGI=BATAS_TINGGI, BATAS_SEDANG=BATAS_SEDANG, BOBOT=BOBOT,
    )


@bp.route("/ringkasan")
@permission_required("aset.view")
def ringkasan():
    ctx = _konteks_laporan()
    ctx["menunggu"] = db.session.scalar(select(func.count(Aset.id)).where(Aset.status == "diajukan"))
    return render_template("aset/ringkasan.html", **ctx)


@bp.route("/cetak")
@permission_required("aset.view")
def cetak():
    ctx = _konteks_laporan()
    # Daftar pemeliharaan: aset yang tidak baik, atau skornya sedang/tinggi.
    ctx["perlu"] = [(a, s) for a, s in ctx["prioritas"] if a.kondisi != "baik" or s.total >= BATAS_SEDANG]
    return render_template("aset/cetak.html", hari=hari_ini(), **ctx)
