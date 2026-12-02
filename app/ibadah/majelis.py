from datetime import date, timedelta

from flask import render_template, request
from flask_login import current_user

from app.auth.decorators import permission_required
from app.ibadah import bp
from app.ibadah.bantu import NAMA_HARI, JENIS, calon_majelis
from app.ibadah.konflik import ambil_rentang, tandai
from app.models.ibadah import PERAN_TUGAS
from app.sm.jadwal import NAMA_BULAN, _bulan

PERAN = dict(PERAN_TUGAS)


@bp.route("/majelis")
@permission_required("jadwal.majelis")
def majelis():
    t, b = _bulan(request.args.get("bulan", ""))
    awal = date(t, b, 1)
    akhir = date(t + (b == 12), b % 12 + 1, 1)
    saya = request.args.get("saya") == "1"
    semua = ambil_rentang(awal, akhir)
    info = tandai(semua)
    per_orang = {}
    for i in semua:
        for tg in i.tugas:
            if saya and tg.user_id != current_user.id:
                continue
            per_orang.setdefault(tg.user, []).append((i, tg))
    urut = sorted(per_orang.items(), key=lambda kv: kv[0].nama_lengkap.lower())
    # beban tugas: ibadah yang dibatalkan tidak dihitung
    beban = {u: sum(1 for i, _ in xs if not i.batal) for u, xs in urut}
    belum = [] if saya else [u for u in calon_majelis() if u not in per_orang]
    # ibadah yang belum punya petugas (selain yang dibatalkan)
    kosong = [i for i in semua if not i.batal and not i.tugas]
    return render_template(
        "ibadah/majelis.html", urut=urut, beban=beban, belum=belum, kosong=kosong, info=info,
        saya=saya, bulan=f"{t:04d}-{b:02d}", judul_bulan=f"{NAMA_BULAN[b]} {t}",
        sebelum=(awal - timedelta(days=1)).strftime("%Y-%m"), sesudah=akhir.strftime("%Y-%m"),
        PERAN=PERAN, JENIS=JENIS, NAMA_HARI=NAMA_HARI,
    )
