from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, selectinload

from app.auth.decorators import permission_required
from app.extensions import db
from app.models import Jemaat, PertemuanSM, PresensiAnak, TugasGuruSM
from app.models.sm import STATUS_ANAK, STATUS_GURU
from app.sm import bp
from app.sm.jadwal import NAMA_HARI
from app.sm.peserta import peserta
from app.util import hari_ini, utcnow

OK_ANAK = {k for k, _ in STATUS_ANAK}
OK_GURU = {k for k, _ in STATUS_GURU}


def _pertemuan(pid):
    p = db.session.scalar(
        select(PertemuanSM).where(PertemuanSM.id == pid)
        .options(joinedload(PertemuanSM.kelas), selectinload(PertemuanSM.presensi),
                 selectinload(PertemuanSM.guru).joinedload(TugasGuruSM.user))
    )
    if p is None:
        abort(404)
    return p


def _daftar_anak(p):
    """Anak yang tampil di form: anak sekelas menurut usia pada tanggal pertemuan,
    ditambah siapa pun yang sudah punya catatan. Kembalikan ([(Jemaat, umur)], semua_peserta)."""
    semua = peserta(p.tanggal)
    sekarang = {j.id: (j, u) for j, u, _k in semua}
    kelas_ini = {j.id for j, _u, k in semua if k and k.id == p.kelas_id}
    ada = {r.jemaat_id for r in p.presensi}
    tambahan = [i for i in ada if i not in sekarang]
    lain = {}
    if tambahan:
        for j in db.session.scalars(select(Jemaat).where(Jemaat.id.in_(tambahan))):
            lain[j.id] = (j, None)
    pilihan = {**sekarang, **lain}
    tampil = sorted((pilihan[i] for i in (kelas_ini | ada) if i in pilihan),
                    key=lambda x: (x[0].nama_lengkap, x[0].id))
    return tampil, sekarang, kelas_ini | ada


@bp.route("/jadwal/<int:pertemuan_id>/presensi")
@permission_required("sm.view")
def presensi_form(pertemuan_id):
    p = _pertemuan(pertemuan_id)
    tampil, sekarang, di_form = _daftar_anak(p)
    status = {r.jemaat_id: r.status for r in p.presensi}
    lain = sorted((v for k, v in sekarang.items() if k not in di_form), key=lambda x: x[0].nama_lengkap)
    return render_template(
        "sm/presensi.html", p=p, anak=tampil, status=status, lain=lain, NAMA_HARI=NAMA_HARI,
        STATUS_ANAK=STATUS_ANAK, STATUS_GURU=STATUS_GURU, bisa_isi=p.tanggal <= hari_ini(),
    )


def _kembali(pid):
    return redirect(url_for("sm.presensi_form", pertemuan_id=pid))


@bp.post("/jadwal/<int:pertemuan_id>/presensi")
@permission_required("sm.presensi")
def presensi_simpan(pertemuan_id):
    p = _pertemuan(pertemuan_id)
    if p.tanggal > hari_ini():
        flash("Presensi baru dapat diisi pada hari pertemuan.", "danger")
        return _kembali(p.id)
    _tampil, _sekarang, boleh = _daftar_anak(p)
    ada = {r.jemaat_id: r for r in p.presensi}
    tugas = {t.id: t for t in p.guru}

    baru_anak, baru_guru, galat = {}, {}, []
    for kunci, nilai in request.form.items():
        if kunci.startswith("anak_"):
            idtxt = kunci[5:]
            if not (idtxt.isascii() and idtxt.isdigit()) or int(idtxt) not in boleh:
                galat.append("Ada anak yang tidak termasuk pertemuan ini.")
                continue
            if nilai not in OK_ANAK and nilai != "":
                galat.append("Status presensi anak tidak valid.")
                continue
            baru_anak[int(idtxt)] = nilai
        elif kunci.startswith("guru_"):
            idtxt = kunci[5:]
            if not (idtxt.isascii() and idtxt.isdigit()) or int(idtxt) not in tugas:
                galat.append("Ada guru yang tidak bertugas pada pertemuan ini.")
                continue
            if nilai not in OK_GURU and nilai != "":
                galat.append("Status presensi guru tidak valid.")
                continue
            baru_guru[int(idtxt)] = nilai
    if galat:
        for g in sorted(set(galat)):
            flash(g, "danger")
        return _kembali(p.id)

    if request.form.get("aksi") == "semua_hadir":
        for jid in boleh:
            kini = baru_anak[jid] if jid in baru_anak else (ada[jid].status if jid in ada else "")
            if kini == "":
                baru_anak[jid] = "hadir"

    berubah = 0
    for jid, st in baru_anak.items():
        lama = ada.get(jid)
        if st == "":
            if lama is not None:
                db.session.delete(lama); berubah += 1
        elif lama is None:
            db.session.add(PresensiAnak(pertemuan_id=p.id, jemaat_id=jid, status=st,
                                        dicatat_oleh_id=current_user.id)); berubah += 1
        elif lama.status != st:
            lama.status = st; lama.dicatat_oleh_id = current_user.id; lama.diubah_at = utcnow(); berubah += 1
    for tid, st in baru_guru.items():
        nilai = st or None
        if tugas[tid].status != nilai:
            tugas[tid].status = nilai; tugas[tid].status_at = utcnow(); berubah += 1
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("Presensi baru saja diubah orang lain. Muat ulang halaman lalu coba lagi.", "danger")
        return _kembali(p.id)
    flash(f"Presensi disimpan ({berubah} perubahan)." if berubah else "Tidak ada perubahan.", "success")
    return _kembali(p.id)


@bp.post("/jadwal/<int:pertemuan_id>/presensi/tambah")
@permission_required("sm.presensi")
def presensi_tambah(pertemuan_id):
    """Tambahkan anak SM dari kelas lain / tanpa kelas ke pertemuan ini (status hadir)."""
    p = _pertemuan(pertemuan_id)
    if p.tanggal > hari_ini():
        flash("Presensi baru dapat diisi pada hari pertemuan.", "danger")
        return _kembali(p.id)
    teks = request.form.get("jemaat_id", "").strip()
    _tampil, sekarang, di_form = _daftar_anak(p)
    if not (teks.isascii() and teks.isdigit()) or int(teks) not in sekarang or int(teks) in di_form:
        flash("Anak tidak valid atau sudah ada di daftar.", "danger")
        return _kembali(p.id)
    try:
        db.session.add(PresensiAnak(pertemuan_id=p.id, jemaat_id=int(teks), status="hadir",
                                    dicatat_oleh_id=current_user.id))
        db.session.commit()
        flash(f"{sekarang[int(teks)][0].nama_lengkap} ditambahkan (hadir).", "success")
    except IntegrityError:
        db.session.rollback()
        flash("Anak itu sudah ada di daftar.", "danger")
    return _kembali(p.id)
