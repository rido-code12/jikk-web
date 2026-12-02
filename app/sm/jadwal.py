import re
from datetime import date, timedelta

from flask import abort, flash, redirect, render_template, request, url_for
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, selectinload

from app.auth.decorators import permission_required
from app.extensions import db
from app.models import PertemuanSM, Permission, PresensiAnak, Role, TugasGuruSM, User
from app.sm import bp
from app.sm.peserta import semua_kelas
from app.util import baca_tanggal, hari_ini

TGL_MIN = date(2020, 1, 1)
NAMA_BULAN = ["", "Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
              "Agustus", "September", "Oktober", "November", "Desember"]
NAMA_HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]


def _bulan(teks):
    """'YYYY-MM' -> (tahun, bulan) bila valid, selain itu bulan ini."""
    h = hari_ini()
    if isinstance(teks, str) and teks.isascii() and re.fullmatch(r"\d{4}-\d{2}", teks):
        t, b = int(teks[:4]), int(teks[5:])
        if 2020 <= t <= h.year + 2 and 1 <= b <= 12:
            return t, b
    return h.year, h.month


def calon_guru():
    """Akun aktif yang berhak mencatat presensi SM (pemilik permission sm.presensi)."""
    return db.session.scalars(
        select(User).where(
            User.aktif.is_(True),
            User.roles.any(Role.permissions.any(Permission.kode == "sm.presensi")),
        ).order_by(User.nama_lengkap)
    ).all()


def _hari_ini():
    return hari_ini()


@bp.route("/jadwal")
@permission_required("sm.view")
def jadwal_list():
    t, b = _bulan(request.args.get("bulan", ""))
    awal = date(t, b, 1)
    akhir = date(t + (b == 12), b % 12 + 1, 1)
    sebelum = (awal - timedelta(days=1)).strftime("%Y-%m")
    sesudah = akhir.strftime("%Y-%m")
    baris = db.session.scalars(
        select(PertemuanSM)
        .where(PertemuanSM.tanggal >= awal, PertemuanSM.tanggal < akhir)
        .options(joinedload(PertemuanSM.kelas),
                 selectinload(PertemuanSM.guru).joinedload(TugasGuruSM.user))
        .order_by(PertemuanSM.tanggal, PertemuanSM.kelas_id)
    ).unique().all()
    per_tanggal = {}
    for p in baris:
        per_tanggal.setdefault(p.tanggal, []).append(p)
    return render_template(
        "sm/jadwal_list.html", per_tanggal=per_tanggal, judul_bulan=f"{NAMA_BULAN[b]} {t}",
        sebelum=sebelum, sesudah=sesudah, NAMA_HARI=NAMA_HARI,
    )


def _minggu_depan(hari):
    return hari + timedelta(days=(6 - hari.weekday()) % 7 or 7) if hari.weekday() != 6 else hari


@bp.route("/jadwal/buat", methods=["GET", "POST"])
@permission_required("sm.manage")
def jadwal_buat():
    kelas = semua_kelas()
    if not kelas:
        flash("Buat minimal satu kelas terlebih dahulu.", "danger")
        return redirect(url_for("sm.kelas_list"))
    data = {"tanggal": _minggu_depan(_hari_ini()).isoformat(), "materi": "",
            "kelas": [str(k.id) for k in kelas]}
    if request.method == "POST":
        data = {"tanggal": request.form.get("tanggal", "").strip(),
                "materi": request.form.get("materi", "").strip(),
                "kelas": request.form.getlist("kelas")}
        galat = []
        tgl = baca_tanggal(data["tanggal"])
        if tgl is None:
            galat.append("Tanggal tidak valid.")
        elif tgl < TGL_MIN:
            galat.append("Tanggal terlalu lama.")
        elif tgl > _hari_ini() + timedelta(days=366):
            galat.append("Jadwal hanya dapat dibuat sampai 1 tahun ke depan.")
        pilih = {k.id for k in kelas if str(k.id) in data["kelas"]}
        if not pilih:
            galat.append("Pilih minimal satu kelas.")
        if len(data["materi"]) > 150:
            galat.append("Materi maksimal 150 karakter.")
        if galat:
            for g in galat:
                flash(g, "danger")
        else:
            ada = set(db.session.scalars(
                select(PertemuanSM.kelas_id).where(PertemuanSM.tanggal == tgl)))
            baru = sorted(pilih - ada)
            try:
                for kid in baru:
                    db.session.add(PertemuanSM(tanggal=tgl, kelas_id=kid, materi=data["materi"]))
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                flash("Jadwal tanggal itu baru saja dibuat orang lain. Muat ulang halaman.", "danger")
                return redirect(url_for("sm.jadwal_list", bulan=tgl.strftime("%Y-%m")))
            lewat = len(pilih) - len(baru)
            flash(f"{len(baru)} pertemuan dibuat" + (f", {lewat} kelas dilewati karena sudah ada." if lewat else "."),
                  "success" if baru else "warning")
            if tgl.weekday() != 6:
                flash(f"Catatan: {tgl.strftime('%d-%m-%Y')} jatuh pada hari {NAMA_HARI[tgl.weekday()]}, bukan Minggu.", "info")
            return redirect(url_for("sm.jadwal_list", bulan=tgl.strftime("%Y-%m")))
    return render_template("sm/jadwal_buat.html", kelas=kelas, data=data)


def _ambil(pertemuan_id):
    p = db.session.scalar(
        select(PertemuanSM).where(PertemuanSM.id == pertemuan_id)
        .options(joinedload(PertemuanSM.kelas),
                 selectinload(PertemuanSM.guru).joinedload(TugasGuruSM.user))
    )
    if p is None:
        abort(404)
    return p


@bp.route("/jadwal/<int:pertemuan_id>")
@permission_required("sm.view")
def jadwal_detail(pertemuan_id):
    p = _ambil(pertemuan_id)
    dipakai = {t.user_id for t in p.guru}
    # guru yang sudah bertugas di kelas lain pada tanggal yang sama tidak ditawarkan
    lain = set(db.session.scalars(
        select(TugasGuruSM.user_id).join(PertemuanSM).where(
            PertemuanSM.tanggal == p.tanggal, PertemuanSM.id != p.id)))
    calon = [u for u in calon_guru() if u.id not in dipakai and u.id not in lain]
    return render_template("sm/jadwal_detail.html", p=p, calon=calon, NAMA_HARI=NAMA_HARI)


def _kembali(pid):
    return redirect(url_for("sm.jadwal_detail", pertemuan_id=pid))


@bp.post("/jadwal/<int:pertemuan_id>/materi")
@permission_required("sm.manage")
def jadwal_materi(pertemuan_id):
    p = db.get_or_404(PertemuanSM, pertemuan_id)
    materi = request.form.get("materi", "").strip()
    if len(materi) > 150:
        flash("Materi maksimal 150 karakter.", "danger")
    else:
        p.materi = materi
        db.session.commit()
        flash("Materi disimpan.", "success")
    return _kembali(p.id)


@bp.post("/jadwal/<int:pertemuan_id>/guru")
@permission_required("sm.manage")
def jadwal_guru_tambah(pertemuan_id):
    p = db.get_or_404(PertemuanSM, pertemuan_id)
    teks = request.form.get("user_id", "").strip()
    user = db.session.get(User, int(teks)) if teks.isascii() and teks.isdigit() else None
    if user is None or user.id not in {u.id for u in calon_guru()}:
        flash("Guru tidak valid.", "danger")
        return _kembali(p.id)
    bentrok = db.session.scalar(
        select(PertemuanSM).join(TugasGuruSM).where(
            PertemuanSM.tanggal == p.tanggal, TugasGuruSM.user_id == user.id).options(joinedload(PertemuanSM.kelas)))
    if bentrok:
        flash(f"{user.nama_lengkap} sudah bertugas di kelas {bentrok.kelas.nama} pada tanggal ini.", "danger")
        return _kembali(p.id)
    try:
        db.session.add(TugasGuruSM(pertemuan_id=p.id, user_id=user.id))
        db.session.commit()
        flash(f"{user.nama_lengkap} ditugaskan.", "success")
    except IntegrityError:
        db.session.rollback()
        flash("Guru itu sudah ditugaskan.", "danger")
    return _kembali(p.id)


@bp.post("/jadwal/<int:pertemuan_id>/guru/<int:tugas_id>/hapus")
@permission_required("sm.manage")
def jadwal_guru_hapus(pertemuan_id, tugas_id):
    t = db.session.get(TugasGuruSM, tugas_id)
    if t is None or t.pertemuan_id != pertemuan_id:
        abort(404)
    if t.status is not None:
        flash("Presensi guru ini sudah dicatat, penugasan tidak dapat dihapus. "
              "Kosongkan statusnya di halaman presensi lebih dulu.", "danger")
        return _kembali(pertemuan_id)
    db.session.delete(t)
    db.session.commit()
    flash("Penugasan dihapus.", "success")
    return _kembali(pertemuan_id)


@bp.post("/jadwal/<int:pertemuan_id>/hapus")
@permission_required("sm.manage")
def jadwal_hapus(pertemuan_id):
    p = db.get_or_404(PertemuanSM, pertemuan_id)
    bulan = p.tanggal.strftime("%Y-%m")
    ada = db.session.scalar(select(PresensiAnak.id).where(PresensiAnak.pertemuan_id == p.id).limit(1))
    if ada or any(t.status is not None for t in p.guru):
        flash("Pertemuan ini sudah memiliki presensi dan tidak dapat dihapus.", "danger")
        return _kembali(p.id)
    db.session.delete(p)
    db.session.commit()
    flash("Pertemuan dihapus.", "success")
    return redirect(url_for("sm.jadwal_list", bulan=bulan))
