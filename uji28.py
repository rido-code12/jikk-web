"""Uji susunan kelas Sekolah Minggu baru dan perintah ganti-kelas-sm (Langkah 28). SQLite di memori:  python uji28.py"""
import os
import sys
from datetime import date, timedelta

os.environ.setdefault("SECRET_KEY", "uji")
sys.path.insert(0, ".")
from app.config import Config  # noqa: E402

Config.SQLALCHEMY_DATABASE_URI = "sqlite://"
Config.WTF_CSRF_ENABLED = False
Config.TESTING = True
from sqlalchemy.ext.compiler import compiles  # noqa: E402
from sqlalchemy.dialects.mysql import LONGTEXT, MEDIUMTEXT  # noqa: E402


@compiles(MEDIUMTEXT, "sqlite")
def _m(e, c, **kw):
    return "TEXT"


@compiles(LONGTEXT, "sqlite")
def _l(e, c, **kw):
    return "TEXT"


from sqlalchemy import event  # noqa: E402
from sqlalchemy.engine import Engine  # noqa: E402


@event.listens_for(Engine, "connect")
def _fk(dbapi, _):
    if dbapi.__class__.__module__.startswith("sqlite3"):
        dbapi.execute("PRAGMA foreign_keys=ON")


from app import create_app, models  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models.sm import KELAS_AWAL, KELAS_LAMA  # noqa: E402
from app.sm.peserta import kelas_untuk  # noqa: E402
from app.util import hari_ini  # noqa: E402

ok = gagal = 0


def cek(nama, kondisi, info=""):
    global ok, gagal
    if kondisi:
        ok += 1
    else:
        gagal += 1
        print("GAGAL", nama, str(info)[:300])


app = create_app()
hari = hari_ini()
runner = app.test_cli_runner()


def kelas():
    return {k.nama: (k.id, k.usia_min, k.usia_max) for k in db.session.scalars(db.select(models.KelasSM))}


# ---------- susunan awal baru
cek("KELAS_AWAL = Indria, Kecil, Besar, Remaja", [n for n, _, _ in KELAS_AWAL] == ["Indria", "Kecil", "Besar", "Remaja"])
a = KELAS_AWAL
cek("rentang berurutan tanpa celah dan tanpa tumpang tindih",
    a[0][1] == 0 and all(a[i + 1][1] == a[i][2] + 1 for i in range(3)), a)
cek("susunan lama tetap tersimpan untuk migrasi", [n for n, _, _ in KELAS_LAMA] == ["Balita", "Kecil", "Tengah", "Besar"])

# ---------- instalasi baru: seed membuat kelas baru
with app.app_context():
    db.create_all()
    r = runner.invoke(args=["seed"], input="passwordku123\npasswordku123\n")
    cek("seed berhasil", r.exit_code == 0, r.output[-300:])
    k = kelas()
    cek("seed membuat 4 kelas baru", set(k) == {"Indria", "Kecil", "Besar", "Remaja"}, k)
    cek("rentang hasil seed sesuai", all(k[n][1:] == (lo, hi) for n, lo, hi in KELAS_AWAL), k)
    cek("seed kedua tidak menggandakan kelas", runner.invoke(args=["seed"]).exit_code == 0 and len(kelas()) == 4)

# ---------- pemetaan umur -> kelas
with app.app_context():
    daftar = list(db.session.scalars(db.select(models.KelasSM).order_by(models.KelasSM.usia_min)))
    peta = {u: (kelas_untuk(u, daftar).nama if kelas_untuk(u, daftar) else None) for u in range(0, 20)}
    cek("umur 0 dan 5 = Indria", peta[0] == "Indria" and peta[5] == "Indria", peta)
    cek("umur 6 dan 8 = Kecil", peta[6] == "Kecil" and peta[8] == "Kecil")
    cek("umur 9 dan 12 = Besar", peta[9] == "Besar" and peta[12] == "Besar")
    cek("umur 13 dan 17 = Remaja", peta[13] == "Remaja" and peta[17] == "Remaja")
    cek("umur 18 ke atas tidak punya kelas", peta[18] is None and peta[19] is None)

# ---------- migrasi data lama (basis data baru yang masih berisi kelas lama)
app2 = create_app()
runner2 = app2.test_cli_runner()
with app2.app_context():
    db.create_all()
    for n, lo, hi in KELAS_LAMA:
        db.session.add(models.KelasSM(nama=n, usia_min=lo, usia_max=hi))
    db.session.commit()
    awal = kelas()
    pert = {}
    for n, selisih in (("Balita", 1), ("Kecil", 2), ("Tengah", 3), ("Besar", 4)):
        p = models.PertemuanSM(tanggal=hari - timedelta(days=selisih), kelas_id=awal[n][0], materi="uji " + n)
        db.session.add(p)
        db.session.flush()
        pert[n] = p.id
    kel = models.Keluarga(no_kk="K1", nama_kepala="Ortu")
    db.session.add(kel)
    db.session.flush()
    j = models.Jemaat(keluarga_id=kel.id, nama_lengkap="Anak", jenis_kelamin="L", tanggal_lahir=date(hari.year - 10, 1, 1),
                      hubungan="anak", status="aktif")
    db.session.add(j)
    db.session.flush()
    db.session.add(models.PresensiAnak(pertemuan_id=pert["Tengah"], jemaat_id=j.id, status="hadir"))
    db.session.commit()

    r = runner2.invoke(args=["ganti-kelas-sm"])
    cek("perintah ganti-kelas-sm berhasil", r.exit_code == 0, r.output)
    baru = kelas()
    cek("nama kelas sekarang baru", set(baru) == {"Indria", "Kecil", "Besar", "Remaja"}, baru)
    cek("rentang usia sesuai KELAS_AWAL", all(baru[n][1:] == (lo, hi) for n, lo, hi in KELAS_AWAL), baru)
    cek("id kelas dipertahankan (diubah di tempat)",
        baru["Indria"][0] == awal["Balita"][0] and baru["Kecil"][0] == awal["Kecil"][0]
        and baru["Besar"][0] == awal["Tengah"][0] and baru["Remaja"][0] == awal["Besar"][0])
    nama_kelas_pert = {n: db.session.get(models.PertemuanSM, i).kelas.nama for n, i in pert.items()}
    cek("pertemuan ikut ke kelas barunya",
        nama_kelas_pert == {"Balita": "Indria", "Kecil": "Kecil", "Tengah": "Besar", "Besar": "Remaja"}, nama_kelas_pert)
    cek("presensi lama tidak hilang", db.session.query(models.PresensiAnak).count() == 1)
    cek("pesan memuat susunan baru", "Indria" in r.output and "Remaja" in r.output and "13" in r.output)

    r = runner2.invoke(args=["ganti-kelas-sm"])
    cek("dijalankan ulang: tidak mengubah apa pun", r.exit_code == 0 and "sudah sesuai" in r.output and kelas() == baru, r.output)

# ---------- kelas buatan sendiri tidak disentuh
app3 = create_app()
runner3 = app3.test_cli_runner()
with app3.app_context():
    db.create_all()
    db.session.add_all([models.KelasSM(nama="Balita", usia_min=0, usia_max=4), models.KelasSM(nama="Pra-remaja", usia_min=5, usia_max=12)])
    db.session.commit()
    sebelum = kelas()
    r = runner3.invoke(args=["ganti-kelas-sm"])
    cek("susunan kustom ditolak", r.exit_code != 0 and "bukan susunan lama" in r.output, r.output)
    cek("susunan kustom tidak berubah", kelas() == sebelum)

# ---------- halaman kelas tetap tampil dengan kelas baru
with app2.app_context():
    izin = {k: models.Permission(kode=k, deskripsi=k) for k in ("sm.view", "sm.manage")}
    db.session.add_all(izin.values())
    peran = models.Role(kode="guru", nama="Guru", permissions=list(izin.values()))
    u = models.User(username="guru", nama_lengkap="Guru", aktif=True)
    u.set_password("rahasia123")
    u.roles.append(peran)
    db.session.add_all([peran, u])
    db.session.commit()
c = app2.test_client()
c.post("/masuk", data={"username": "guru", "password": "rahasia123"})
h = c.get("/sm/kelas").get_data(as_text=True)
cek("halaman kelas menampilkan kelas baru", all(n in h for n in ("Indria", "Kecil", "Besar", "Remaja")) and "Tengah" not in h and "Balita" not in h, h[:200])

print(f"UJI 28: {ok} lulus, {gagal} gagal")
sys.exit(1 if gagal else 0)
