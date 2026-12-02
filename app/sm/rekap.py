"""Rekap kehadiran bulanan Sekolah Minggu dan penandaan kehadiran rendah."""
import re
from datetime import date

from flask import render_template, request
from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload

from app.auth.decorators import permission_required
from app.extensions import db
from app.models import Jemaat, PertemuanSM, TugasGuruSM
from app.sm import bp
from app.sm.jadwal import NAMA_BULAN, _bulan
from app.sm.peserta import peserta, semua_kelas
from app.util import hari_ini

BATAS_RENDAH = 50.0     # persen; di bawah ini = kehadiran rendah
MIN_PERTEMUAN = 2       # minimal pertemuan tercatat sebelum anak boleh ditandai


def hitung_rekap(tahun, bulan, kelas_id=None, hari=None):
    """Kembalikan dict(anak=[...], guru=[...], ringkas={...}).

    - Pertemuan dihitung hanya jika sudah lewat/hari ini DAN presensi anak sudah
      dicatat (minimal satu baris); pertemuan yang belum diisi tidak dianggap alpa.
    - Penyebut tiap anak = jumlah pertemuan tercatat di kelasnya (menurut usia pada
      tanggal pertemuan) + pertemuan lain yang ia punya catatannya.
    - Persen = hadir / penyebut. Anak yang belum dicatat pada pertemuan tercatat
      dihitung 'belum' dan tidak menambah hadir."""
    hari = hari or hari_ini()
    awal = date(tahun, bulan, 1)
    akhir = date(tahun + (bulan == 12), bulan % 12 + 1, 1)
    q = (select(PertemuanSM)
         .where(PertemuanSM.tanggal >= awal, PertemuanSM.tanggal < akhir, PertemuanSM.tanggal <= hari)
         .options(joinedload(PertemuanSM.kelas), selectinload(PertemuanSM.presensi),
                  selectinload(PertemuanSM.guru).joinedload(TugasGuruSM.user))
         .order_by(PertemuanSM.tanggal, PertemuanSM.kelas_id))
    if kelas_id:
        q = q.where(PertemuanSM.kelas_id == kelas_id)
    pertemuan = db.session.scalars(q).unique().all()

    roster_cache = {}
    def roster(tgl, kid):
        if tgl not in roster_cache:
            peta = {}
            for j, _u, k in peserta(tgl):
                if k:
                    peta.setdefault(k.id, set()).add(j.id)
            roster_cache[tgl] = peta
        return roster_cache[tgl].get(kid, set())

    stat = {}
    for p in pertemuan:
        if not p.presensi:
            continue
        baris = {r.jemaat_id: r.status for r in p.presensi}
        for jid in roster(p.tanggal, p.kelas_id) | set(baris):
            s = stat.setdefault(jid, dict(jid=jid, total=0, hadir=0, izin=0, sakit=0, alpa=0,
                                          belum=0, kelas=p.kelas.nama, terakhir=p.tanggal))
            s["total"] += 1
            st = baris.get(jid)
            s[st if st else "belum"] += 1
            if p.tanggal >= s["terakhir"]:
                s["kelas"], s["terakhir"] = p.kelas.nama, p.tanggal
    nama = {}
    if stat:
        nama = {j.id: j.nama_lengkap for j in db.session.scalars(select(Jemaat).where(Jemaat.id.in_(list(stat))))}
    anak = []
    for s in stat.values():
        s["nama"] = nama.get(s["jid"], "(data dihapus)")
        s["persen"] = round(s["hadir"] * 100 / s["total"], 1)
        s["rendah"] = s["total"] >= MIN_PERTEMUAN and s["hadir"] * 100 / s["total"] < BATAS_RENDAH
        anak.append(s)
    anak.sort(key=lambda s: (not s["rendah"], s["persen"], s["nama"]))

    guru = {}
    for p in pertemuan:
        for t in p.guru:
            g = guru.setdefault(t.user_id, dict(nama=t.user.nama_lengkap, tugas=0, hadir=0, izin=0, absen=0, belum=0))
            g["tugas"] += 1
            g[t.status or "belum"] += 1
    guru = sorted(guru.values(), key=lambda g: g["nama"])

    total_p = sum(s["total"] for s in anak)
    ringkas = dict(
        pertemuan=sum(1 for p in pertemuan if p.presensi),
        anak=len(anak),
        rendah=sum(1 for s in anak if s["rendah"]),
        rata=round(sum(s["hadir"] for s in anak) * 100 / total_p, 1) if total_p else None,
    )
    return dict(anak=anak, guru=guru, ringkas=ringkas)


@bp.route("/rekap")
@permission_required("sm.view")
def rekap():
    t, b = _bulan(request.args.get("bulan", ""))
    kf = request.args.get("kelas", "").strip()
    kelas_id = int(kf) if kf.isascii() and kf.isdigit() and len(kf) < 10 else None
    hasil = hitung_rekap(t, b, kelas_id)
    sebelum = f"{t - (b == 1)}-{(b - 2) % 12 + 1:02d}"
    sesudah = f"{t + (b == 12)}-{b % 12 + 1:02d}"
    return render_template(
        "sm/rekap.html", hasil=hasil, bulan=f"{t}-{b:02d}", judul_bulan=f"{NAMA_BULAN[b]} {t}",
        sebelum=sebelum, sesudah=sesudah, kelas=semua_kelas(), kf=str(kelas_id or ""),
        BATAS=BATAS_RENDAH, MIN=MIN_PERTEMUAN,
    )
