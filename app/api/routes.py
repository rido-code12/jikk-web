from datetime import datetime, timedelta, timezone

from flask import g, jsonify, request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, selectinload

from app.api import bp
from app.api.auth import (
    buat_token, catat_gagal, cek_password, galat, hapus_gagal, terkunci, token_required,
)
from app.extensions import db
from app.models import PertemuanSM, PresensiAnak, TugasGuruSM, User
from app.models.sm import STATUS_ANAK, STATUS_GURU
from app.sm.peserta import peserta
from app.util import baca_tanggal, hari_ini, utcnow

VERSI_API = 1
MAKS_ITEM = 1000
OK_ANAK = {k for k, _ in STATUS_ANAK}
OK_GURU = {k for k, _ in STATUS_GURU}


def _json():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


def _iso(dt):
    return None if dt is None else dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _baca_waktu(teks):
    """ISO-8601 -> datetime UTC tanpa tzinfo. Tanpa zona dianggap UTC. Waktu di masa depan
    (jam perangkat maju) dipotong ke sekarang agar tidak 'menang' selamanya."""
    if not isinstance(teks, str) or not teks.isascii() or len(teks) > 40:
        return None
    try:
        w = datetime.fromisoformat(teks.strip().replace("Z", "+00:00").replace("z", "+00:00"))
    except ValueError:
        return None
    if w.tzinfo is not None:
        w = w.astimezone(timezone.utc).replace(tzinfo=None)
    return min(w, utcnow())


def _id(nilai):
    return nilai if isinstance(nilai, int) and not isinstance(nilai, bool) and nilai > 0 else None


# --------------------------------------------------------------------------- umum
@bp.get("/ping")
def ping():
    return jsonify({"ok": True, "versi_api": VERSI_API, "waktu_server": _iso(utcnow()),
                    "tanggal_gereja": hari_ini().isoformat()})


@bp.post("/masuk")
def masuk():
    d = _json()
    if d is None:
        return galat("permintaan_salah", "Badan permintaan harus JSON.", 400)
    username, password = d.get("username"), d.get("password")
    perangkat = d.get("perangkat", "")
    if not (isinstance(username, str) and isinstance(password, str) and isinstance(perangkat, str)) \
            or not username.strip() or not password or len(username) > 50 or len(password) > 128:
        return galat("permintaan_salah", "Username dan password wajib diisi.", 400)
    username = username.strip()
    if terkunci(username):
        return galat("terlalu_banyak_percobaan", "Terlalu banyak percobaan. Coba lagi beberapa menit lagi.", 429)
    user = db.session.scalar(select(User).where(User.username == username))
    if not cek_password(user, password) or not user.aktif:
        catat_gagal(username)
        return galat("kredensial_salah", "Username atau password salah.", 401)
    hapus_gagal(username)
    token, berlaku = buat_token(user, perangkat.strip()[:80])
    return jsonify({
        "token": token, "berlaku_sampai": _iso(berlaku),
        "pengguna": {"id": user.id, "username": user.username, "nama": user.nama_lengkap,
                     "izin": sorted({p.kode for r in user.roles for p in r.permissions
                                     if p.kode.startswith("sm.")})},
    })


@bp.post("/keluar")
@token_required()
def keluar():
    g.api_token.dicabut = True
    db.session.commit()
    return jsonify({"ok": True})


# --------------------------------------------------------------------------- unduh
@bp.get("/sm/unduh")
@token_required("sm.view")
def unduh():
    hari = hari_ini()
    dari = baca_tanggal(request.args.get("dari", "")) if "dari" in request.args else hari - timedelta(days=60)
    sampai = baca_tanggal(request.args.get("sampai", "")) if "sampai" in request.args else hari + timedelta(days=30)
    if dari is None or sampai is None or sampai < dari or (sampai - dari).days > 366:
        return galat("permintaan_salah", "Rentang tanggal tidak valid (format YYYY-MM-DD, maks 366 hari).", 400)

    pertemuan = db.session.scalars(
        select(PertemuanSM).where(PertemuanSM.tanggal >= dari, PertemuanSM.tanggal <= sampai)
        .options(joinedload(PertemuanSM.kelas), selectinload(PertemuanSM.presensi),
                 selectinload(PertemuanSM.guru).joinedload(TugasGuruSM.user))
        .order_by(PertemuanSM.tanggal, PertemuanSM.kelas_id)
    ).unique().all()

    per_tanggal = {}      # tanggal -> [(Jemaat, umur, kelas)]
    master = {}           # jemaat_id -> nama
    daftar = []
    for p in pertemuan:
        if p.tanggal not in per_tanggal:
            per_tanggal[p.tanggal] = peserta(p.tanggal)
        semua = per_tanggal[p.tanggal]
        for j, _u, _k in semua:
            master[j.id] = j.nama_lengkap
        roster = {j.id for j, _u, k in semua if k and k.id == p.kelas_id}
        roster |= {r.jemaat_id for r in p.presensi}
        daftar.append({
            "id": p.id, "tanggal": p.tanggal.isoformat(), "kelas_id": p.kelas_id,
            "kelas": p.kelas.nama, "materi": p.materi,
            "bisa_diisi": p.tanggal <= hari,
            "anak_ids": sorted(roster),
            "guru": [{"user_id": t.user_id, "nama": t.user.nama_lengkap, "status": t.status,
                      "status_at": _iso(t.status_at)} for t in p.guru],
            "presensi": [{"jemaat_id": r.jemaat_id, "status": r.status, "waktu": _iso(r.diubah_at)}
                         for r in sorted(p.presensi, key=lambda r: r.jemaat_id)],
        })
    # anak yang sudah punya catatan tetapi bukan lagi peserta aktif tetap perlu namanya
    hilang = {r["jemaat_id"] for d in daftar for r in d["presensi"]} - set(master)
    if hilang:
        from app.models import Jemaat
        for j in db.session.scalars(select(Jemaat).where(Jemaat.id.in_(hilang))):
            master[j.id] = j.nama_lengkap
    return jsonify({
        "waktu_server": _iso(utcnow()), "tanggal_gereja": hari.isoformat(),
        "dari": dari.isoformat(), "sampai": sampai.isoformat(),
        "status_anak": sorted(OK_ANAK), "status_guru": sorted(OK_GURU),
        "anak": [{"id": i, "nama": n} for i, n in sorted(master.items(), key=lambda x: (x[1], x[0]))],
        "pertemuan": daftar,
    })


# --------------------------------------------------------------------------- unggah
def _hasil(i, ref, status, kode="", pesan=""):
    h = {"indeks": i, "status": status}
    if ref is not None:
        h["ref"] = ref
    if kode:
        h["kode"], h["pesan"] = kode, pesan
    return h


class _Konteks:
    """Cache per permintaan: pertemuan, daftar anak yang boleh, dan peserta per tanggal."""
    def __init__(self):
        self.p, self.boleh, self._peserta = {}, {}, {}

    def pertemuan(self, pid):
        if pid not in self.p:
            self.p[pid] = db.session.scalar(
                select(PertemuanSM).where(PertemuanSM.id == pid)
                .options(selectinload(PertemuanSM.presensi),
                         selectinload(PertemuanSM.guru))
            )
        return self.p[pid]

    def anak_boleh(self, p):
        if p.id not in self.boleh:
            if p.tanggal not in self._peserta:
                self._peserta[p.tanggal] = {j.id for j, _u, _k in peserta(p.tanggal)}
            self.boleh[p.id] = self._peserta[p.tanggal] | {r.jemaat_id for r in p.presensi}
        return self.boleh[p.id]


def _proses(d, user):
    ctx, hasil = _Konteks(), []
    hari = hari_ini()
    for i, it in enumerate(d["presensi_anak"]):
        ref = it.get("ref") if isinstance(it, dict) else None
        if not isinstance(it, dict):
            hasil.append(_hasil(i, None, "ditolak", "item_tidak_valid", "Item harus objek.")); continue
        pid, jid, st = _id(it.get("pertemuan_id")), _id(it.get("jemaat_id")), it.get("status")
        w = _baca_waktu(it.get("waktu"))
        if pid is None or jid is None or (st is not None and st not in OK_ANAK):
            hasil.append(_hasil(i, ref, "ditolak", "item_tidak_valid", "pertemuan_id, jemaat_id, atau status tidak valid.")); continue
        if w is None:
            hasil.append(_hasil(i, ref, "ditolak", "waktu_tidak_valid", "Field waktu wajib ISO-8601.")); continue
        p = ctx.pertemuan(pid)
        if p is None:
            hasil.append(_hasil(i, ref, "ditolak", "pertemuan_tidak_ada", "Pertemuan tidak ditemukan.")); continue
        if p.tanggal > hari:
            hasil.append(_hasil(i, ref, "ditolak", "belum_waktunya", "Presensi baru dapat diisi pada hari pertemuan.")); continue
        if jid not in ctx.anak_boleh(p):
            hasil.append(_hasil(i, ref, "ditolak", "anak_tidak_valid", "Anak bukan peserta Sekolah Minggu aktif.")); continue
        lama = next((r for r in p.presensi if r.jemaat_id == jid), None)
        if lama is not None and lama.diubah_at > w:
            hasil.append(_hasil(i, ref, "diabaikan", "lebih_baru_di_server", "Data di server lebih baru.")); continue
        if st is None:
            if lama is None:
                hasil.append(_hasil(i, ref, "sama")); continue
            db.session.delete(lama); p.presensi.remove(lama)
            hasil.append(_hasil(i, ref, "disimpan")); continue
        if lama is None:
            baru = PresensiAnak(pertemuan_id=p.id, jemaat_id=jid, status=st,
                                dicatat_oleh_id=user.id, diubah_at=w)
            db.session.add(baru); p.presensi.append(baru)
            hasil.append(_hasil(i, ref, "disimpan"))
        elif lama.status == st:
            hasil.append(_hasil(i, ref, "sama"))   # kiriman ulang: tidak mengubah apa pun
        else:
            lama.status, lama.dicatat_oleh_id, lama.diubah_at = st, user.id, w
            hasil.append(_hasil(i, ref, "disimpan"))

    hasil_guru = []
    for i, it in enumerate(d["presensi_guru"]):
        ref = it.get("ref") if isinstance(it, dict) else None
        if not isinstance(it, dict):
            hasil_guru.append(_hasil(i, None, "ditolak", "item_tidak_valid", "Item harus objek.")); continue
        pid, uid, st = _id(it.get("pertemuan_id")), _id(it.get("user_id")), it.get("status")
        w = _baca_waktu(it.get("waktu"))
        if pid is None or uid is None or (st is not None and st not in OK_GURU):
            hasil_guru.append(_hasil(i, ref, "ditolak", "item_tidak_valid", "pertemuan_id, user_id, atau status tidak valid.")); continue
        if w is None:
            hasil_guru.append(_hasil(i, ref, "ditolak", "waktu_tidak_valid", "Field waktu wajib ISO-8601.")); continue
        p = ctx.pertemuan(pid)
        if p is None:
            hasil_guru.append(_hasil(i, ref, "ditolak", "pertemuan_tidak_ada", "Pertemuan tidak ditemukan.")); continue
        if p.tanggal > hari:
            hasil_guru.append(_hasil(i, ref, "ditolak", "belum_waktunya", "Presensi baru dapat diisi pada hari pertemuan.")); continue
        t = next((x for x in p.guru if x.user_id == uid), None)
        if t is None:
            hasil_guru.append(_hasil(i, ref, "ditolak", "guru_tidak_bertugas", "Guru tidak bertugas pada pertemuan ini.")); continue
        if t.status_at is not None and t.status_at > w:
            hasil_guru.append(_hasil(i, ref, "diabaikan", "lebih_baru_di_server", "Data di server lebih baru.")); continue
        if t.status == st:
            hasil_guru.append(_hasil(i, ref, "sama")); continue
        t.status, t.status_at = st, w
        hasil_guru.append(_hasil(i, ref, "disimpan"))
    return hasil, hasil_guru


@bp.post("/sm/unggah")
@token_required("sm.presensi")
def unggah():
    d = _json()
    if d is None:
        return galat("permintaan_salah", "Badan permintaan harus JSON.", 400)
    d.setdefault("presensi_anak", []); d.setdefault("presensi_guru", [])
    if not isinstance(d["presensi_anak"], list) or not isinstance(d["presensi_guru"], list):
        return galat("permintaan_salah", "presensi_anak dan presensi_guru harus berupa larik.", 400)
    if len(d["presensi_anak"]) + len(d["presensi_guru"]) > MAKS_ITEM:
        return galat("terlalu_besar", f"Maksimal {MAKS_ITEM} item per permintaan.", 413)
    user = g.api_user
    for percobaan in (1, 2):
        try:
            hasil, hasil_guru = _proses(d, user)
            db.session.commit()
            break
        except IntegrityError:
            # dua perangkat menyisipkan baris yang sama bersamaan: ulangi sekali, kini jadi pembaruan
            db.session.rollback()
            if percobaan == 2:
                return galat("bentrok", "Terjadi bentrok data. Kirim ulang.", 409)
    return jsonify({"waktu_server": _iso(utcnow()), "presensi_anak": hasil, "presensi_guru": hasil_guru})


@bp.app_errorhandler(404)
def _tak_ada(e):
    if request.path.startswith("/api/"):
        return galat("tidak_ditemukan", "Alamat API tidak ada.", 404)
    from app.galat import tampil
    return tampil(e, 404)


@bp.app_errorhandler(405)
def _metode(e):
    if request.path.startswith("/api/"):
        return galat("metode_tidak_diizinkan", "Metode HTTP tidak diizinkan.", 405)
    from app.galat import tampil
    return tampil(e, 405)
