import json, re
from datetime import date, datetime, timedelta, timezone
from app import create_app
from app.extensions import db
from app.models import *
from app.util import hari_ini, utcnow
from app.api import auth as A

app = create_app(); app.config["WTF_CSRF_ENABLED"] = True
ok = gagal = 0
def cek(n, c, info=""):
    global ok, gagal
    if c: ok += 1
    else: gagal += 1; print("GAGAL", n, info)
def J(r): return r.get_json()
cl = app.test_client()
def post(url, body=None, tok=None, raw=None, ctype="application/json"):
    h = {"Authorization": f"Bearer {tok}"} if tok else {}
    if raw is not None: return cl.post(url, data=raw, headers=h, content_type=ctype)
    return cl.post(url, json=body, headers=h)
def get(url, tok=None):
    return cl.get(url, headers={"Authorization": f"Bearer {tok}"} if tok else {})
def masuk(u, p="ujipass123", perangkat="uji"):
    r = post("/api/v1/masuk", {"username": u, "password": p, "perangkat": perangkat}); return r
def tok(u, p="ujipass123"): return J(masuk(u, p))["token"]
def iso(dt): return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

hari = hari_ini(); now = utcnow()
with app.app_context():
    smgt = db.session.scalar(db.select(KategoriJemaat.id).where(KategoriJemaat.kode == "SMGT"))
    ppgt = db.session.scalar(db.select(KategoriJemaat.id).where(KategoriJemaat.kode == "PPGT"))
    kel = Keluarga(no_kk="P1", nama_kepala="Ortu"); db.session.add(kel); db.session.flush(); KEL = kel.id
    def anak(nama, lahir, status="aktif", kat=smgt):
        j = Jemaat(keluarga_id=KEL, nama_lengkap=nama, jenis_kelamin="L", tanggal_lahir=lahir, hubungan="anak", status=status)
        j.keanggotaan.append(KeanggotaanOIG(kategori_id=kat, peran="anggota")); db.session.add(j); db.session.flush(); return j.id
    ID = dict(A=anak("Anak A", date(hari.year-7,1,2)), B=anak("Anak B", date(hari.year-7,2,3)),
              C=anak("Anak C", date(hari.year-10,5,5)), D=anak("Anak D", date(hari.year-7,6,6), status="pindah"),
              X=anak("Bukan SM", date(hari.year-7,1,1), kat=ppgt))
    K = {k.nama: k.id for k in db.session.scalars(db.select(KelasSM))}
    U = {u.username: u.id for u in db.session.scalars(db.select(User))}
    def pert(tgl, kelas):
        p = PertemuanSM(tanggal=tgl, kelas_id=K[kelas], materi="M"); db.session.add(p); db.session.flush(); return p.id
    P1 = pert(hari, "Kecil"); P2 = pert(hari - timedelta(days=7), "Kecil"); PF = pert(hari + timedelta(days=7), "Kecil")
    PX = pert(hari - timedelta(days=200), "Kecil"); PT = pert(hari, "Besar")
    db.session.add(TugasGuruSM(pertemuan_id=P1, user_id=U["gsm1"]))
    db.session.add(TugasGuruSM(pertemuan_id=P2, user_id=U["gsm1"]))
    db.session.add(TugasGuruSM(pertemuan_id=PF, user_id=U["gsm1"]))
    db.session.add(PresensiAnak(pertemuan_id=P2, jemaat_id=ID["D"], status="hadir", diubah_at=now - timedelta(days=3)))
    db.session.commit()
SI = {v: k for k, v in ID.items()}

# ---- ping
r = get("/api/v1/ping"); cek("ping 200", r.status_code == 200 and J(r)["ok"] is True)
cek("ping tanggal", J(r)["tanggal_gereja"] == hari.isoformat() and J(r)["waktu_server"].endswith("Z"))
cek("no-store", r.headers.get("Cache-Control") == "no-store")

# ---- masuk
r = masuk("gsm1"); d = J(r)
cek("masuk ok", r.status_code == 200 and len(d["token"]) >= 40, r.data)
cek("masuk pengguna", d["pengguna"]["username"] == "gsm1" and set(d["pengguna"]["izin"]) == {"sm.view", "sm.presensi"}, d)
cek("berlaku_sampai", d["berlaku_sampai"] > iso(now + timedelta(days=59)))
with app.app_context():
    t = db.session.scalar(db.select(ApiToken))
    cek("hash tersimpan, bukan token", t.token_hash != d["token"] and len(t.token_hash) == 64)
cek("salah password", masuk("gsm1", "salah").status_code == 401)
r = masuk("tidakada", "x"); cek("user tak ada 401 sama", r.status_code == 401 and J(r)["galat"]["kode"] == "kredensial_salah")
cek("json bukan dict", post("/api/v1/masuk", raw="[1]").status_code == 400)
cek("bukan json", post("/api/v1/masuk", raw="a=b", ctype="application/x-www-form-urlencoded").status_code == 400)
cek("tipe salah", post("/api/v1/masuk", {"username": 1, "password": "x"}).status_code == 400)
cek("kosong", post("/api/v1/masuk", {"username": " ", "password": "x"}).status_code == 400)
cek("tanpa csrf tetap bisa (exempt)", masuk("sekretaris1").status_code == 200)
# batas percobaan
for i in range(5): masuk("gsm1", "salah")
r = masuk("gsm1"); cek("terkunci 429", r.status_code == 429 and J(r)["galat"]["kode"] == "terlalu_banyak_percobaan")
cek("user lain tidak terkunci", masuk("sekretaris1").status_code == 200)
A._gagal.clear()
cek("setelah reset bisa", masuk("gsm1").status_code == 200)
with app.test_request_context("/"):
    for _ in range(5): A.catat_gagal("zzz", 0)
    cek("terkunci pada waktu 0", A.terkunci("zzz", 1)); cek("jendela kedaluwarsa", not A.terkunci("zzz", 10**9))

# ---- autentikasi
T = tok("gsm1"); TS = tok("sekretaris1"); TM = tok("majelis1"); TB = tok("bendahara1"); TA = tok("admin", "adminpass1")
cek("tanpa token 401", get("/api/v1/sm/unduh").status_code == 401)
cek("skema salah 401", cl.get("/api/v1/sm/unduh", headers={"Authorization": "Token abc"}).status_code == 401)
r = get("/api/v1/sm/unduh", "ngawur"); cek("token ngawur", r.status_code == 401 and J(r)["galat"]["kode"] == "token_tidak_valid")
cek("majelis tanpa sm.view 403", get("/api/v1/sm/unduh", TM).status_code == 403)
cek("bendahara 403", get("/api/v1/sm/unduh", TB).status_code == 403)
cek("sekretaris unduh ok", get("/api/v1/sm/unduh", TS).status_code == 200)
cek("sekretaris tak bisa unggah (tanpa sm.presensi)", post("/api/v1/sm/unggah", {}, TS).status_code == 403)
cek("admin unggah ok", post("/api/v1/sm/unggah", {}, TA).status_code == 200)
cek("cookie web tidak berlaku di API", cl.get("/api/v1/sm/unduh").status_code == 401)

# ---- unduh
r = get("/api/v1/sm/unduh", T); d = J(r)
cek("unduh 200", r.status_code == 200)
ids = {p["id"]: p for p in d["pertemuan"]}
cek("jendela default: P1,P2,PF,PT ada; PX tidak", {P1, P2, PF, PT} <= set(ids) and PX not in ids, list(ids))
cek("urut tanggal", [p["tanggal"] for p in d["pertemuan"]] == sorted(p["tanggal"] for p in d["pertemuan"]))
cek("roster Kecil = A,B + D(catatan)", sorted(SI[i] for i in ids[P2]["anak_ids"]) == ["A", "B", "D"], ids[P2]["anak_ids"])
cek("roster hari ini Kecil = A,B", sorted(SI[i] for i in ids[P1]["anak_ids"]) == ["A", "B"])
cek("roster Besar = C", [SI[i] for i in ids[PT]["anak_ids"]] == ["C"])
cek("master anak tanpa X", {a["id"] for a in d["anak"]} == {ID["A"], ID["B"], ID["C"], ID["D"]}, d["anak"])
cek("bisa_diisi", ids[P1]["bisa_diisi"] is True and ids[PF]["bisa_diisi"] is False)
cek("guru dimuat", ids[P1]["guru"][0]["user_id"] == U["gsm1"] and ids[P1]["guru"][0]["status"] is None)
cek("presensi lama dimuat", ids[P2]["presensi"][0]["status"] == "hadir" and ids[P2]["presensi"][0]["waktu"].endswith("Z"))
cek("status daftar", d["status_anak"] == ["alpa", "hadir", "izin", "sakit"] and d["status_guru"] == ["absen", "hadir", "izin"])
dx = J(get(f"/api/v1/sm/unduh?dari={hari - timedelta(days=210)}&sampai={hari - timedelta(days=190)}", T))
cek("rentang khusus", [p["id"] for p in dx["pertemuan"]] == [PX])
for q in ("dari=abc", "dari=2026-02-30", f"dari={hari}&sampai={hari - timedelta(days=1)}", "dari=2020-01-01&sampai=2026-01-01", "sampai=%EF%BC%92"):
    cek("rentang tak valid " + q, get("/api/v1/sm/unduh?" + q, T).status_code == 400)
cek("tak ada data pribadi di unduh", all(set(a) == {"id", "nama"} for a in d["anak"]))

# ---- unggah
def up(body, t=T): return post("/api/v1/sm/unggah", body, t)
def baris(pid):
    with app.app_context():
        return {SI.get(r.jemaat_id, r.jemaat_id): (r.status, r.diubah_at, r.dicatat_oleh_id) for r in db.session.scalars(db.select(PresensiAnak).where(PresensiAnak.pertemuan_id == pid))}
w0 = iso(now - timedelta(minutes=30))
body = {"presensi_anak": [
    {"ref": "a", "pertemuan_id": P1, "jemaat_id": ID["A"], "status": "hadir", "waktu": w0},
    {"ref": "b", "pertemuan_id": P1, "jemaat_id": ID["B"], "status": "sakit", "waktu": w0}],
    "presensi_guru": [{"ref": "g", "pertemuan_id": P1, "user_id": U["gsm1"], "status": "hadir", "waktu": w0}]}
r = up(body); d = J(r)
cek("unggah baru", r.status_code == 200 and [h["status"] for h in d["presensi_anak"]] == ["disimpan"] * 2 and d["presensi_guru"][0]["status"] == "disimpan", d)
cek("ref dikembalikan", [h["ref"] for h in d["presensi_anak"]] == ["a", "b"] and d["presensi_guru"][0]["ref"] == "g")
b = baris(P1)
cek("tersimpan", b["A"][0] == "hadir" and b["B"][0] == "sakit" and b["A"][2] == U["gsm1"])
cek("waktu = waktu perangkat", b["A"][1] == datetime.fromisoformat(w0.replace("Z", "")), b["A"][1])
with app.app_context():
    tg = db.session.scalar(db.select(TugasGuruSM).where(TugasGuruSM.pertemuan_id == P1))
    cek("guru tersimpan", tg.status == "hadir" and tg.status_at == datetime.fromisoformat(w0.replace("Z", "")))
r = up(body); d = J(r)
cek("kirim ulang idempoten", [h["status"] for h in d["presensi_anak"]] == ["sama", "sama"] and d["presensi_guru"][0]["status"] == "sama", d)
with app.app_context(): cek("jumlah baris tetap 2", db.session.scalar(db.select(db.func.count()).select_from(PresensiAnak).where(PresensiAnak.pertemuan_id == P1)) == 2)
# lebih lama diabaikan
w_lama = iso(now - timedelta(hours=2))
r = up({"presensi_anak": [{"pertemuan_id": P1, "jemaat_id": ID["A"], "status": "alpa", "waktu": w_lama}],
        "presensi_guru": [{"pertemuan_id": P1, "user_id": U["gsm1"], "status": "absen", "waktu": w_lama}]}); d = J(r)
cek("lama diabaikan", d["presensi_anak"][0]["status"] == "diabaikan" and d["presensi_anak"][0]["kode"] == "lebih_baru_di_server" and d["presensi_guru"][0]["status"] == "diabaikan", d)
cek("data tetap", baris(P1)["A"][0] == "hadir")
# lebih baru menang
w_baru = iso(now - timedelta(minutes=5))
r = up({"presensi_anak": [{"pertemuan_id": P1, "jemaat_id": ID["A"], "status": "izin", "waktu": w_baru}],
        "presensi_guru": [{"pertemuan_id": P1, "user_id": U["gsm1"], "status": "izin", "waktu": w_baru}]}); d = J(r)
cek("baru menang", d["presensi_anak"][0]["status"] == "disimpan" and baris(P1)["A"][0] == "izin")
# waktu sama => diterapkan
r = up({"presensi_anak": [{"pertemuan_id": P1, "jemaat_id": ID["A"], "status": "hadir", "waktu": w_baru}]}); d = J(r)
cek("waktu sama diterapkan", d["presensi_anak"][0]["status"] == "disimpan" and baris(P1)["A"][0] == "hadir")
# offset zona waktu
wita = (now - timedelta(minutes=1)).replace(tzinfo=timezone.utc).astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%dT%H:%M:%S+08:00")
r = up({"presensi_anak": [{"pertemuan_id": P1, "jemaat_id": ID["A"], "status": "sakit", "waktu": wita}]})
cek("offset +08:00 dipahami", J(r)["presensi_anak"][0]["status"] == "disimpan" and baris(P1)["A"][0] == "sakit")
# waktu masa depan dipotong
r = up({"presensi_anak": [{"pertemuan_id": P1, "jemaat_id": ID["B"], "status": "hadir", "waktu": "2099-01-01T00:00:00Z"}]})
b = baris(P1)
cek("masa depan dipotong ke sekarang", J(r)["presensi_anak"][0]["status"] == "disimpan" and b["B"][1] <= utcnow(), b["B"])
# hapus (status null)
r = up({"presensi_anak": [{"pertemuan_id": P1, "jemaat_id": ID["B"], "status": None, "waktu": iso(utcnow())}]})
cek("hapus", J(r)["presensi_anak"][0]["status"] == "disimpan" and "B" not in baris(P1))
r = up({"presensi_anak": [{"pertemuan_id": P1, "jemaat_id": ID["B"], "status": None, "waktu": iso(utcnow())}]})
cek("hapus yang tak ada = sama", J(r)["presensi_anak"][0]["status"] == "sama")
# hapus dengan waktu lebih lama dari server -> diabaikan
r = up({"presensi_anak": [{"pertemuan_id": P2, "jemaat_id": ID["D"], "status": None, "waktu": iso(now - timedelta(days=10))}]})
cek("hapus usang diabaikan", J(r)["presensi_anak"][0]["status"] == "diabaikan" and "D" in baris(P2))
# anak non-aktif yang sudah punya catatan boleh diperbarui
r = up({"presensi_anak": [{"pertemuan_id": P2, "jemaat_id": ID["D"], "status": "izin", "waktu": iso(utcnow())}]})
cek("anak pindah dgn catatan boleh diubah", J(r)["presensi_anak"][0]["status"] == "disimpan" and baris(P2)["D"][0] == "izin")
# anak kelas lain (C, Besar) pada pertemuan Kecil: diizinkan seperti 'tambah' di web
r = up({"presensi_anak": [{"pertemuan_id": P1, "jemaat_id": ID["C"], "status": "hadir", "waktu": iso(utcnow())}]})
cek("anak kelas lain boleh ditambah", J(r)["presensi_anak"][0]["status"] == "disimpan" and baris(P1)["C"][0] == "hadir")

def tolak(item, kode, kunci="presensi_anak"):
    r = up({kunci: [item]}); d = J(r)
    h = d[kunci][0] if r.status_code == 200 else {}
    cek(f"tolak {kode} {item}", h.get("status") == "ditolak" and h.get("kode") == kode, d)
nw = iso(utcnow())
tolak({"pertemuan_id": PF, "jemaat_id": ID["A"], "status": "hadir", "waktu": nw}, "belum_waktunya")
tolak({"pertemuan_id": P1, "jemaat_id": ID["X"], "status": "hadir", "waktu": nw}, "anak_tidak_valid")
tolak({"pertemuan_id": P1, "jemaat_id": ID["D"], "status": "hadir", "waktu": nw}, "anak_tidak_valid")
tolak({"pertemuan_id": P1, "jemaat_id": 99999, "status": "hadir", "waktu": nw}, "anak_tidak_valid")
tolak({"pertemuan_id": 99999, "jemaat_id": ID["A"], "status": "hadir", "waktu": nw}, "pertemuan_tidak_ada")
tolak({"pertemuan_id": P1, "jemaat_id": ID["A"], "status": "ngawur", "waktu": nw}, "item_tidak_valid")
tolak({"pertemuan_id": P1, "jemaat_id": ID["A"], "status": "", "waktu": nw}, "item_tidak_valid")
tolak({"pertemuan_id": P1, "jemaat_id": True, "status": "hadir", "waktu": nw}, "item_tidak_valid")
tolak({"pertemuan_id": "1", "jemaat_id": ID["A"], "status": "hadir", "waktu": nw}, "item_tidak_valid")
tolak({"pertemuan_id": P1, "jemaat_id": ID["A"], "status": "hadir"}, "waktu_tidak_valid")
tolak({"pertemuan_id": P1, "jemaat_id": ID["A"], "status": "hadir", "waktu": "kemarin"}, "waktu_tidak_valid")
tolak({"pertemuan_id": P1, "jemaat_id": ID["A"], "status": "hadir", "waktu": 123}, "waktu_tidak_valid")
tolak("teks", "item_tidak_valid")
tolak({"pertemuan_id": PF, "user_id": U["gsm1"], "status": "hadir", "waktu": nw}, "belum_waktunya", "presensi_guru")
tolak({"pertemuan_id": P1, "user_id": U["admin"], "status": "hadir", "waktu": nw}, "guru_tidak_bertugas", "presensi_guru")
tolak({"pertemuan_id": P1, "user_id": U["gsm1"], "status": "alpa", "waktu": nw}, "item_tidak_valid", "presensi_guru")
tolak({"pertemuan_id": P1, "user_id": U["gsm1"], "status": "hadir"}, "waktu_tidak_valid", "presensi_guru")
# campuran: item buruk tidak menggagalkan yang baik
r = up({"presensi_anak": [{"pertemuan_id": P1, "jemaat_id": ID["X"], "status": "hadir", "waktu": nw},
                          {"pertemuan_id": P1, "jemaat_id": ID["B"], "status": "alpa", "waktu": nw}]}); d = J(r)
cek("campuran per-item", [h["status"] for h in d["presensi_anak"]] == ["ditolak", "disimpan"] and baris(P1)["B"][0] == "alpa")
# bentuk badan
cek("tubuh bukan json", post("/api/v1/sm/unggah", raw="x", tok=T).status_code == 400)
cek("larik salah tipe", up({"presensi_anak": {}}).status_code == 400)
r = up({"presensi_anak": [{"pertemuan_id": P1, "jemaat_id": ID["A"], "status": "hadir", "waktu": nw}] * 1001}); cek("terlalu besar 413", r.status_code == 413)
cek("kosong ok", J(up({}))["presensi_anak"] == [])
cek("GET unggah 405 JSON", (lambda r: r.status_code == 405 and r.get_json()["galat"]["kode"] == "metode_tidak_diizinkan")(get("/api/v1/sm/unggah", T)))
cek("404 API JSON", (lambda r: r.status_code == 404 and r.get_json()["galat"]["kode"] == "tidak_ditemukan")(get("/api/v1/tidak-ada", T)))
cek("404 web tetap HTML", "galat" not in (cl.get("/tidak-ada").get_data(as_text=True)[:20]))

# ---- sinkron balik: unduh memuat hasil unggah
d = J(get("/api/v1/sm/unduh", T)); p1 = {p["id"]: p for p in d["pertemuan"]}[P1]
cek("unduh memuat hasil unggah", {SI[r["jemaat_id"]]: r["status"] for r in p1["presensi"]} == {"A": "sakit", "B": "alpa", "C": "hadir"}, p1["presensi"])
cek("guru status terunduh", p1["guru"][0]["status"] == "izin" and p1["guru"][0]["status_at"].endswith("Z"))

# ---- web mengisi cap waktu yang sama
def token_web(c, url):
    h = c.get(url).get_data(as_text=True); m = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', h); return m.group(1) if m else ""
w = app.test_client(); w.post("/masuk", data={"username": "gsm1", "password": "ujipass123", "csrf_token": token_web(w, "/masuk")})
with app.app_context(): tid = db.session.scalar(db.select(TugasGuruSM.id).where(TugasGuruSM.pertemuan_id == P2))
sebelum = utcnow()
r = w.post(f"/sm/jadwal/{P2}/presensi", data={"csrf_token": token_web(w, f"/sm/jadwal/{P2}/presensi"), f"anak_{ID['A']}": "hadir", f"guru_{tid}": "hadir"})
with app.app_context():
    pa = db.session.scalar(db.select(PresensiAnak).where(PresensiAnak.pertemuan_id == P2, PresensiAnak.jemaat_id == ID["A"]))
    tg = db.session.get(TugasGuruSM, tid)
    cek("web: diubah_at UTC", sebelum - timedelta(seconds=2) <= pa.diubah_at <= utcnow() + timedelta(seconds=2), pa.diubah_at)
    cek("web: status_at terisi", tg.status == "hadir" and tg.status_at is not None and tg.status_at >= sebelum - timedelta(seconds=2))
# perangkat dengan data lama tidak menimpa hasil web
r = up({"presensi_anak": [{"pertemuan_id": P2, "jemaat_id": ID["A"], "status": "alpa", "waktu": iso(sebelum - timedelta(minutes=10))}]})
cek("web lebih baru dari perangkat -> diabaikan", J(r)["presensi_anak"][0]["status"] == "diabaikan" and baris(P2)["A"][0] == "hadir")

# ---- keluar / cabut / kedaluwarsa / password / nonaktif
T2 = tok("gsm1")
cek("keluar", post("/api/v1/keluar", None, T2).status_code == 200)
cek("token dicabut ditolak", get("/api/v1/sm/unduh", T2).status_code == 401)
cek("keluar tanpa token", post("/api/v1/keluar").status_code == 401)
T3 = tok("gsm1")
with app.app_context():
    t = db.session.scalar(db.select(ApiToken).where(ApiToken.token_hash == A.hash_token(T3))); t.expires_at = utcnow() - timedelta(seconds=1); db.session.commit()
r = get("/api/v1/sm/unduh", T3); cek("kedaluwarsa", r.status_code == 401 and J(r)["galat"]["kode"] == "token_kedaluwarsa")
T4 = tok("gsm1"); cek("token lain masih hidup", get("/api/v1/sm/unduh", T4).status_code == 200)
with app.app_context():
    u = db.session.get(User, U["gsm1"]); lama = u.password_hash; u.set_password("ujipass456"); db.session.commit()
cek("ganti password mematikan token", get("/api/v1/sm/unduh", T4).status_code == 401)
cek("password lama ditolak", masuk("gsm1").status_code == 401)
T5 = tok("gsm1", "ujipass456"); cek("password baru ok", get("/api/v1/sm/unduh", T5).status_code == 200)
with app.app_context(): db.session.get(User, U["gsm1"]).aktif = False; db.session.commit()
cek("nonaktif: token mati", get("/api/v1/sm/unduh", T5).status_code == 401)
cek("nonaktif: tak bisa masuk", masuk("gsm1", "ujipass456").status_code == 401)
with app.app_context(): db.session.get(User, U["gsm1"]).aktif = True; db.session.commit()
# izin dicabut saat token masih hidup
T6 = tok("gsm1", "ujipass456")
from sqlalchemy import text
with app.app_context():
    db.session.execute(text("delete rp from role_permissions rp join roles r on r.id=rp.role_id join permissions p on p.id=rp.permission_id where r.kode='gsm' and p.kode='sm.presensi'")); db.session.commit()
cek("izin dicabut -> 403", post("/api/v1/sm/unggah", {}, T6).status_code == 403 and get("/api/v1/sm/unduh", T6).status_code == 200)
with app.app_context():
    db.session.execute(text("insert into role_permissions(role_id,permission_id) select r.id,p.id from roles r, permissions p where r.kode='gsm' and p.kode='sm.presensi'")); db.session.commit()
cek("izin dipulihkan", post("/api/v1/sm/unggah", {}, T6).status_code == 200)
# batas token aktif
for i in range(14): tok("admin", "adminpass1")
with app.app_context(): cek("maks 10 token per akun", db.session.scalar(db.select(db.func.count()).select_from(ApiToken).where(ApiToken.user_id == U["admin"])) <= 10)
# hari_ini
import os
os.environ["TZ_OFFSET_JAM"] = "-5"; cek("TZ_OFFSET_JAM", hari_ini() == (utcnow() - timedelta(hours=5)).date())
os.environ["TZ_OFFSET_JAM"] = "abc"; cek("TZ salah -> default 8", hari_ini() == (utcnow() + timedelta(hours=8)).date())
del os.environ["TZ_OFFSET_JAM"]
print(f"\n=== uji20: {ok} lulus, {gagal} gagal")
