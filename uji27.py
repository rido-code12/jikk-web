"""Uji foto beranda (Langkah 27): hero, sampul pengumuman, keamanan unggahan. Memakai SQLite di memori:  python uji27.py"""
import os
import re
import sys
import tempfile
from datetime import timedelta
from io import BytesIO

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


from PIL import Image  # noqa: E402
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
app.instance_path = tempfile.mkdtemp(prefix="uji27_")
FOLDER = os.path.join(app.instance_path, "foto_beranda")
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


def gambar(w=1600, h=1000, fmt="JPEG", mode="RGB", warna=(120, 80, 40), **kw):
    b = BytesIO()
    Image.new(mode, (w, h), warna if mode == "RGB" else 1).save(b, fmt, **kw)
    b.seek(0)
    return b


def berkas(isi, nama="foto.jpg"):
    return (isi, nama)


def daftar_berkas():
    return sorted(os.listdir(FOLDER)) if os.path.isdir(FOLDER) else []


def hero(c, isi, nama="h.jpg"):
    return c.post("/warta/kelola/hero", data={"foto": berkas(isi, nama)}, content_type="multipart/form-data",
                  follow_redirects=True)


def baru(c, foto=None, **kw):
    d = {"judul": "Acara", "isi": "", "tanggal_acara": "", "waktu": "", "tempat": ""}
    d.update(kw)
    if foto is not None:
        d["foto"] = foto
    return c.post("/warta/kelola/pengumuman/baru", data=d, content_type="multipart/form-data",
                  follow_redirects=False)


# ---------- hero: izin
cek("anon tak bisa unggah hero", anon.post("/warta/kelola/hero", data={"foto": berkas(gambar())},
    content_type="multipart/form-data").status_code in (302, 401))
cek("penulis (tanpa izin terbit) ditolak hero", pen.post("/warta/kelola/hero", data={"foto": berkas(gambar())},
    content_type="multipart/form-data").status_code == 403)
cek("bendahara ditolak hero", bend.post("/warta/kelola/hero", data={"foto": berkas(gambar())},
    content_type="multipart/form-data").status_code == 403)
cek("tak ada berkas tertulis setelah ditolak", daftar_berkas() == [], daftar_berkas())

# ---------- hero: validasi unggahan
r = hero(sek, BytesIO(b"ini bukan gambar"), "x.jpg")
cek("teks berkedok .jpg ditolak", "Berkas bukan foto yang valid" in teks(r))
r = hero(sek, gambar(1600, 1000, "GIF", "P" if False else "RGB"), "x.gif")
cek("GIF ditolak", "Format foto harus JPG, PNG, atau WebP" in teks(r), teks(r)[:100])
r = hero(sek, gambar(600, 400))
cek("hero terlalu kecil ditolak", "Foto terlalu kecil" in teks(r))
r = hero(sek, BytesIO(b""), "kosong.jpg")
cek("berkas kosong ditolak", "Berkas foto kosong" in teks(r) or "Pilih foto" in teks(r))
besar = BytesIO(os.urandom(9 * 1024 * 1024))
r = hero(sek, besar, "besar.jpg")
cek("lebih dari 8 MB ditolak", "Foto terlalu besar" in teks(r), teks(r)[:100])
raksasa = gambar(7000, 7000, "PNG", "1")
r = hero(sek, raksasa, "raksasa.png")
cek("dimensi raksasa ditolak (bom dekompresi)", "Dimensi foto terlalu besar" in teks(r), teks(r)[:100])
cek("tak ada berkas tertulis setelah semua penolakan", daftar_berkas() == [], daftar_berkas())
r = sek.post("/warta/kelola/hero", data={}, content_type="multipart/form-data", follow_redirects=True)
cek("tanpa berkas -> pesan pilih foto", "Pilih foto terlebih dahulu" in teks(r))

# ---------- hero: berhasil, diperkecil, EXIF dibuang, orientasi diterapkan
exif = Image.Exif()
exif[0x0112] = 6                       # rotasi 90 derajat
exif[0x010F] = "KameraRahasia"         # merek kamera
gps = exif.get_ifd(0x8825)
gps[1], gps[2] = "S", (0.0, 7.0, 0.0)
im = Image.new("RGB", (3000, 2000), (60, 90, 120))
b = BytesIO()
im.save(b, "JPEG", exif=exif)
b.seek(0)
r = hero(sek, b, "gps.jpg")
cek("hero berhasil diunggah", "Foto latar beranda diperbarui" in teks(r))
fl = daftar_berkas()
cek("satu berkas, nama acak 32 heks .jpg", len(fl) == 1 and re.fullmatch(r"[0-9a-f]{32}\.jpg", fl[0]), fl)
hasil = Image.open(os.path.join(FOLDER, fl[0]))
cek("orientasi diterapkan (3000x2000 diputar jadi tinggi)", hasil.height > hasil.width, hasil.size)
cek("diperkecil (sisi maks <= kotak hero)", hasil.width <= 1920 and hasil.height <= 1280, hasil.size)
cek("EXIF/GPS dibuang", len(hasil.getexif()) == 0 and b"KameraRahasia" not in open(os.path.join(FOLDER, fl[0]), "rb").read())
cek("format keluaran JPEG", hasil.format == "JPEG")
hero_lama = fl[0]

# ---------- sajian foto
r = anon.get(f"/beranda/foto/{hero_lama}")
cek("hero tersaji ke umum", r.status_code == 200 and r.mimetype == "image/jpeg")
cek("cache panjang + immutable", "immutable" in r.headers.get("Cache-Control", ""), r.headers.get("Cache-Control"))
cek("nosniff + noindex", r.headers.get("X-Content-Type-Options") == "nosniff" and "noindex" in r.headers.get("X-Robots-Tag", ""))
for jalur in ("../../config.py", "..%2f..%2fconfig.py", "x.jpg", "A" * 32 + ".jpg", "0" * 32 + ".jpg", "0" * 32 + ".png"):
    cek(f"jalur ditolak 404: {jalur[:24]}", anon.get(f"/beranda/foto/{jalur}").status_code == 404)
h = teks(anon.get("/beranda"))
cek("beranda memakai hero", "hero-foto" in h and f"/beranda/foto/{hero_lama}" in h)

# ---------- ganti hero: berkas lama terhapus
r = hero(sek, gambar(2400, 1200))
fl = daftar_berkas()
cek("hero diganti: berkas lama terhapus", len(fl) == 1 and fl[0] != hero_lama, fl)
with app.app_context():
    cek("hanya satu catatan hero", db.session.query(models.FotoBeranda).filter_by(jenis="hero").count() == 1)
cek("hero lama tak lagi tersaji", anon.get(f"/beranda/foto/{hero_lama}").status_code == 404)
r = sek.post("/warta/kelola/hero/hapus", follow_redirects=True)
cek("hero dihapus: berkas hilang", daftar_berkas() == [] and "dihapus" in teks(r))
cek("beranda tanpa hero lagi", "hero-foto" not in teks(anon.get("/beranda")))
cek("penulis tak bisa hapus hero", pen.post("/warta/kelola/hero/hapus").status_code == 403)

# ---------- halaman kelola: kartu hero sesuai izin
h = teks(sek.get("/warta/kelola/pengumuman"))
cek("sekretaris melihat formulir hero", "Foto latar beranda" in h and "/warta/kelola/hero" in h)
h = teks(pen.get("/warta/kelola/pengumuman"))
cek("penulis tak melihat formulir unggah hero", "/warta/kelola/hero" not in h and "hanya dapat diganti oleh penerbit" in h)

# ---------- sampul pengumuman
r = baru(sek, berkas(BytesIO(b"bukan gambar"), "a.jpg"), judul="Gagal")
cek("sampul tak valid: form kembali dengan galat", r.status_code == 200 and "Berkas bukan foto yang valid" in teks(r))
with app.app_context():
    cek("galat foto tidak menyimpan pengumuman", db.session.query(models.Pengumuman).count() == 0)
cek("galat foto tidak meninggalkan berkas", daftar_berkas() == [])
r = baru(sek, berkas(gambar(300, 200), "kecil.jpg"), judul="Gagal")
cek("sampul terlalu kecil (<400) ditolak", "Foto terlalu kecil (lebar minimal 400" in teks(r))
r = baru(sek, berkas(gambar(1000, 700), "a.jpg"), judul="Gagal", alt_foto="a" * 161)
cek("alt terlalu panjang ditolak", "Keterangan foto maksimal 160 karakter." in teks(r))

tgl = lambda n: str(hari + timedelta(days=n))  # noqa: E731
r = baru(sek, berkas(gambar(1600, 1100), "p1.jpg"), judul="Perjamuan", tanggal_acara=tgl(2), terbit="1",
         alt_foto="Meja perjamuan")
cek("pengumuman + sampul tersimpan", r.status_code == 302, r.status_code)
baru(sek, judul="Tanpa foto", tanggal_acara=tgl(3), terbit="1")
baru(sek, berkas(gambar(1000, 700), "p2.jpg"), judul="Paduan suara", tanggal_acara=tgl(4), terbit="1")
baru(sek, berkas(gambar(1000, 700), "p3.jpg"), judul="Bakti sosial", tanggal_acara=tgl(5), terbit="1")
baru(sek, berkas(gambar(1000, 700), "p4.jpg"), judul="Draf berfoto", tanggal_acara=tgl(6), terbit="")
cek("empat sampul tertulis", len(daftar_berkas()) == 4, daftar_berkas())

h = teks(anon.get("/beranda"))
cek("kartu berfoto memakai kelas dengan-foto", h.count("dengan-foto") == 3, h.count("dengan-foto"))
kelas = re.findall(r'<li class="(acara[^"]*)"', h)
urut = [k for k in kelas if "dengan-foto" in k]
cek("kiri-kanan bergantian (foto 1 normal, 2 balik, 3 normal)",
    ["balik" in k for k in urut] == [False, True, False], kelas)
cek("kartu tanpa foto tetap tampil biasa", any(k == "acara" for k in kelas), kelas)
cek("alt dipakai", 'alt="Meja perjamuan"' in h)
cek("img punya lebar-tinggi dan lazy", re.search(r'<img[^>]+width="\d+" height="\d+" loading="lazy"', h) is not None)
cek("skrip animasi dimuat", "js/beranda.js" in h)
cek("draf berfoto tidak tampil", "Draf berfoto" not in h)

# foto draf: publik 404, pengurus 200
with app.app_context():
    nama_draf = db.session.query(models.FotoBeranda).join(models.Pengumuman).filter(
        models.Pengumuman.judul == "Draf berfoto").one().berkas
    nama_terbit = db.session.query(models.FotoBeranda).join(models.Pengumuman).filter(
        models.Pengumuman.judul == "Perjamuan").one().berkas
cek("foto draf: umum 404", anon.get(f"/beranda/foto/{nama_draf}").status_code == 404)
cek("foto draf: bendahara 404", bend.get(f"/beranda/foto/{nama_draf}").status_code == 404)
cek("foto draf: sekretaris 200", sek.get(f"/beranda/foto/{nama_draf}").status_code == 200)
cek("foto draf: penulis 200", pen.get(f"/beranda/foto/{nama_draf}").status_code == 200)
cek("foto tayang: umum 200", anon.get(f"/beranda/foto/{nama_terbit}").status_code == 200)
cek("foto draf tak di-cache publik", "private" in sek.get(f"/beranda/foto/{nama_draf}").headers.get("Cache-Control", ""))

# alt berisi HTML di-escape
baru(sek, berkas(gambar(1000, 700), "x.jpg"), judul="Uji XSS", terbit="1", alt_foto='"><script>alert(1)</script>')
h = teks(anon.get("/beranda"))
cek("alt di-escape", "<script>alert(1)</script>" not in h and "&lt;script&gt;" in h)

# ---------- ubah: ganti, ubah alt saja, hapus foto
with app.app_context():
    pid = db.session.query(models.Pengumuman).filter_by(judul="Perjamuan").one().id
n0 = len(daftar_berkas())
r = sek.post(f"/warta/kelola/pengumuman/{pid}/ubah", data={
    "judul": "Perjamuan", "terbit": "1", "alt_foto": "Alt baru"}, content_type="multipart/form-data")
cek("ubah tanpa berkas baru: foto tetap, alt berubah",
    r.status_code == 302 and nama_terbit in daftar_berkas() and 'alt="Alt baru"' in teks(anon.get("/beranda")))
r = sek.post(f"/warta/kelola/pengumuman/{pid}/ubah", data={
    "judul": "Perjamuan", "terbit": "1", "foto": berkas(gambar(1200, 900), "baru.jpg")},
    content_type="multipart/form-data")
fl = daftar_berkas()
cek("ganti foto: jumlah berkas sama, lama terhapus", len(fl) == n0 and nama_terbit not in fl, (len(fl), n0))
with app.app_context():
    cek("tetap satu catatan foto untuk pengumuman itu",
        db.session.query(models.FotoBeranda).filter_by(pengumuman_id=pid).count() == 1)
    nama_terbit = db.session.get(models.Pengumuman, pid).foto.berkas
r = sek.post(f"/warta/kelola/pengumuman/{pid}/ubah", data={
    "judul": "Perjamuan", "terbit": "1", "hapus_foto": "1"}, content_type="multipart/form-data")
cek("hapus foto: berkas dan catatan hilang", nama_terbit not in daftar_berkas() and
    all(True for _ in [0]))
with app.app_context():
    cek("catatan foto terhapus", db.session.get(models.Pengumuman, pid).foto is None)
cek("halaman ubah menampilkan input file",
    'type="file"' in teks(sek.get(f"/warta/kelola/pengumuman/{pid}/ubah")))

# ---------- penulis boleh pasang foto pada draf, tidak pada yang tayang
r = baru(pen, berkas(gambar(1000, 700), "pen.jpg"), judul="Draf penulis")
with app.app_context():
    pid2 = db.session.query(models.Pengumuman).filter_by(judul="Draf penulis").one().id
    cek("penulis memasang sampul pada drafnya", db.session.get(models.Pengumuman, pid2).foto is not None)
with app.app_context():
    pid_tayang = db.session.query(models.Pengumuman).filter_by(judul="Paduan suara").one().id
r = pen.post(f"/warta/kelola/pengumuman/{pid_tayang}/ubah", data={
    "judul": "Paduan suara", "foto": berkas(gambar(1000, 700), "x.jpg")}, content_type="multipart/form-data")
cek("penulis tak bisa mengubah foto yang sudah tayang (403)", r.status_code == 403)

# ---------- hapus pengumuman: berkas ikut terhapus
with app.app_context():
    nama_hapus = db.session.get(models.Pengumuman, pid2).foto.berkas
r = sek.post(f"/warta/kelola/pengumuman/{pid2}/hapus")
with app.app_context():
    cek("hapus pengumuman: catatan foto ikut hilang",
        db.session.query(models.FotoBeranda).filter_by(pengumuman_id=pid2).count() == 0)
cek("hapus pengumuman: berkas ikut hilang", nama_hapus not in daftar_berkas())

# ---------- tidak ada berkas yatim
with app.app_context():
    tercatat = {f.berkas for f in db.session.query(models.FotoBeranda)}
cek("tiap berkas di folder punya catatan (tanpa yatim)", set(daftar_berkas()) == tercatat,
    (set(daftar_berkas()) ^ tercatat))

# ---------- PNG transparan dan WebP diterima
r = baru(sek, berkas(gambar(1000, 700, "PNG", "RGB"), "t.png"), judul="PNG")
cek("PNG diterima", r.status_code == 302)
b = BytesIO()
Image.new("RGBA", (1000, 700), (255, 0, 0, 0)).save(b, "PNG")
b.seek(0)
r = baru(sek, berkas(b, "t2.png"), judul="PNG alfa")
cek("PNG transparan diterima (dilatarkan putih)", r.status_code == 302)
b = BytesIO()
Image.new("RGB", (1000, 700), (1, 2, 3)).save(b, "WEBP")
b.seek(0)
cek("WebP diterima", baru(sek, berkas(b, "w.webp"), judul="WebP").status_code == 302)

# ---------- batas permintaan global 16 MB -> halaman 413 ramah
r = sek.post("/warta/kelola/hero", data={"foto": berkas(BytesIO(os.urandom(17 * 1024 * 1024)), "g.jpg")},
             content_type="multipart/form-data")
cek("permintaan >16 MB -> 413 halaman ramah", r.status_code == 413 and "Berkas terlalu besar" in teks(r), r.status_code)

print(f"UJI 27: {ok} lulus, {gagal} gagal")
sys.exit(1 if gagal else 0)
