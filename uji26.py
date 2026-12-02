"""Uji beranda publik dan pengumuman (Langkah 26). Memakai SQLite di memori:  python uji26.py"""
import os
import sys
from datetime import timedelta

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
with app.app_context():
    db.create_all()
    izin = {k: models.Permission(kode=k, deskripsi=k) for k in ("warta.manage", "warta.publish")}
    db.session.add_all(izin.values())
    r_sek = models.Role(kode="sekretaris", nama="Sekretaris")
    r_sek.permissions = list(izin.values())
    r_pen = models.Role(kode="penulis", nama="Penulis")
    r_pen.permissions = [izin["warta.manage"]]
    r_bend = models.Role(kode="bendahara", nama="Bendahara")
    db.session.add_all([r_sek, r_pen, r_bend])
    for uname, peran in (("sek", r_sek), ("pen", r_pen), ("bend", r_bend)):
        u = models.User(username=uname, nama_lengkap=uname, aktif=True)
        u.set_password("rahasia123")
        u.roles.append(peran)
        db.session.add(u)
    db.session.commit()


def masuk(u):
    c = app.test_client()
    r = c.post("/masuk", data={"username": u, "password": "rahasia123"})
    assert r.status_code == 302, (u, r.status_code)
    return c


def teks(r):
    return r.get_data(as_text=True)


anon, sek, pen, bend = app.test_client(), masuk("sek"), masuk("pen"), masuk("bend")

# ---- beranda kosong
r = anon.get("/beranda")
cek("beranda 200 tanpa login", r.status_code == 200, r.status_code)
cek("beranda noindex", "noindex" in r.headers.get("X-Robots-Tag", ""))
cek("beranda hero + sambutan", "hero" in teks(r) and "Kampung Kanas" in teks(r))
cek("beranda kosong: pesan", "Belum ada acara atau pengumuman." in teks(r))
cek("beranda tanpa warta: tidak ada kartu warta", "Warta terbaru" not in teks(r).split("Acara dan pengumuman")[0].split("hero-aksi")[-1])
cek("tombol baca warta ada", "/warta" in teks(r))
cek("tanpa foto: tidak hero-foto", "hero-foto" not in teks(r))

# ---- /warta dan /warta/arsip tetap jalan
cek("/warta tetap 200", anon.get("/warta").status_code == 200)
cek("/warta/arsip tetap 200", anon.get("/warta/arsip").status_code == 200)
cek("nav punya Beranda", "Beranda" in teks(anon.get("/warta")))

# ---- akses halaman kelola
cek("anon ke kelola -> login", anon.get("/warta/kelola/pengumuman").status_code in (302, 401))
cek("bendahara ditolak (403)", bend.get("/warta/kelola/pengumuman").status_code == 403)
cek("bendahara tidak bisa baru", bend.get("/warta/kelola/pengumuman/baru").status_code == 403)
cek("sekretaris lihat daftar", sek.get("/warta/kelola/pengumuman").status_code == 200)
cek("menu Pengumuman muncul", "Pengumuman" in teks(sek.get("/")))

# ---- validasi
def kirim(c, **kw):
    d = {"judul": "x", "isi": "", "tanggal_acara": "", "waktu": "", "tempat": ""}
    d.update(kw)
    return c.post("/warta/kelola/pengumuman/baru", data=d, follow_redirects=False)


r = kirim(sek, judul="")
cek("judul kosong ditolak", r.status_code == 200 and "Judul wajib diisi." in teks(r), r.status_code)
cek("judul terlalu panjang", "Judul maksimal 120 karakter." in teks(kirim(sek, judul="a" * 121)))
cek("isi terlalu panjang", "Isi maksimal 1000 karakter." in teks(kirim(sek, isi="a" * 1001)))
cek("tanggal tidak valid", "Tanggal acara tidak valid." in teks(kirim(sek, tanggal_acara="31-02-2026")))
cek("tanggal terlalu jauh", "terlalu jauh di masa depan" in teks(kirim(sek, tanggal_acara=str(hari + timedelta(days=800)))))
cek("tanggal terlalu lama", "terlalu lama di masa lalu" in teks(kirim(sek, tanggal_acara=str(hari - timedelta(days=400)))))
with app.app_context():
    cek("galat tidak menyimpan apa pun", db.session.query(models.Pengumuman).count() == 0)

# ---- penayangan
r = kirim(sek, judul="Perjamuan Kudus", isi="Baris 1\nBaris 2", tanggal_acara=str(hari + timedelta(days=5)),
          waktu="09.00 WITA", tempat="Gedung gereja", terbit="1")
cek("simpan -> redirect daftar", r.status_code == 302 and r.headers["Location"].endswith("/warta/kelola/pengumuman"), r.status_code)
kirim(sek, judul="Draf rahasia", terbit="")
kirim(sek, judul="Sudah lewat", tanggal_acara=str(hari - timedelta(days=2)), terbit="1")
kirim(sek, judul="Info umum", isi="tanpa tanggal", terbit="1")
kirim(sek, judul="Acara lebih dulu", tanggal_acara=str(hari + timedelta(days=1)), terbit="1")
kirim(sek, judul="Hari ini tayang", tanggal_acara=str(hari), terbit="1")
h = teks(anon.get("/beranda"))
cek("terbit tayang", "Perjamuan Kudus" in h)
cek("draf tidak tayang", "Draf rahasia" not in h)
cek("sudah lewat tidak tayang", "Sudah lewat" not in h)
cek("tanggal hari ini masih tayang", "Hari ini tayang" in h)
cek("tanpa tanggal tayang", "Info umum" in h)
urut = [h.index(x) for x in ("Hari ini tayang", "Acara lebih dulu", "Perjamuan Kudus", "Info umum")]
cek("urutan: tanggal naik, tanpa tanggal terakhir", urut == sorted(urut), urut)
cek("meta waktu dan tempat", "09.00 WITA · Gedung gereja" in h, h[h.find("Perjamuan"):h.find("Perjamuan") + 400])
cek("baris baru dipertahankan di isi", "Baris 1\nBaris 2" in h)
cek("kosong tidak tampil", "Belum ada acara atau pengumuman." not in h)

# ---- XSS
kirim(sek, judul="<script>alert(1)</script>", isi="<img src=x onerror=1>", terbit="1")
h = teks(anon.get("/beranda"))
cek("judul di-escape", "<script>alert(1)</script>" not in h and "&lt;script&gt;" in h)
cek("isi di-escape", "<img src=x" not in h)

# ---- izin: penulis tanpa hak terbit
r = pen.post("/warta/kelola/pengumuman/baru", data={"judul": "Dari penulis", "terbit": "1"})
cek("penulis simpan -> info draf", r.status_code == 302)
cek("penulis tidak bisa menayangkan", "Dari penulis" not in teks(anon.get("/beranda")))
with app.app_context():
    pid = db.session.query(models.Pengumuman).filter_by(judul="Dari penulis").one().id
    cek("tersimpan sebagai draf", db.session.get(models.Pengumuman, pid).terbit is False)
cek("form penulis tanpa kotak tayang", "Tampilkan di beranda" not in teks(pen.get("/warta/kelola/pengumuman/baru")))
cek("form sekretaris ada kotak tayang", "Tampilkan di beranda" in teks(sek.get("/warta/kelola/pengumuman/baru")))

# sekretaris menayangkan, penulis tidak boleh mengubah/hapus yang sudah tayang
r = sek.post(f"/warta/kelola/pengumuman/{pid}/ubah", data={"judul": "Dari penulis", "terbit": "1"})
cek("sekretaris menayangkan", r.status_code == 302 and "Dari penulis" in teks(anon.get("/beranda")))
cek("penulis tidak boleh ubah yang tayang", pen.get(f"/warta/kelola/pengumuman/{pid}/ubah").status_code == 403)
cek("penulis tidak boleh hapus yang tayang", pen.post(f"/warta/kelola/pengumuman/{pid}/hapus").status_code == 403)
# sekretaris menarik: ketika form tanpa centang
r = sek.post(f"/warta/kelola/pengumuman/{pid}/ubah", data={"judul": "Dari penulis"})
cek("tanpa centang = ditarik", "Dari penulis" not in teks(anon.get("/beranda")))
cek("penulis boleh ubah draf", pen.get(f"/warta/kelola/pengumuman/{pid}/ubah").status_code == 200)

# ---- hapus
r = sek.post(f"/warta/kelola/pengumuman/{pid}/hapus")
with app.app_context():
    cek("hapus berhasil", r.status_code == 302 and db.session.get(models.Pengumuman, pid) is None)
cek("ubah id tidak ada -> 404", sek.get("/warta/kelola/pengumuman/99999/ubah").status_code == 404)

# ---- daftar kelola
h = teks(sek.get("/warta/kelola/pengumuman"))
cek("daftar memuat status", "Tayang" in h and "Draf" in h and "Sudah lewat" in h)

# ---- QR menuju beranda
h = teks(sek.get("/warta/kelola/qr"))
cek("QR mengarah ke /beranda", "/beranda" in h and "/warta</code>" not in h, h[h.find("<code>"):h.find("<code>") + 80])

# ---- warta terbaru tampil di beranda
with app.app_context():
    w = models.Warta(judul="Warta Minggu Uji", tema="Tema Uji", tanggal_ibadah=hari, status="terbit")
    w.bagian.append(models.WartaBagian(urutan=1, judul="Isi", tipe="teks", isi="x"))
    db.session.add(w)
    db.session.commit()
h = teks(anon.get("/beranda"))
cek("kartu warta terbaru", "Warta Minggu Uji" in h and "Tema Uji" in h)

# (foto hero kini lewat unggahan: lihat uji27.py)

print(f"UJI 26: {ok} lulus, {gagal} gagal")
sys.exit(1 if gagal else 0)
