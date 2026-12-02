"""Bagian warta berbentuk tabel: pembacaan, validasi, dan penyiapan tampilan.

Format yang disimpan (JSON) di kolom `warta_bagian.data_tabel`:
    {"kolom": [{"judul": "Pos", "uang": false}, {"judul": "Penerimaan", "uang": true}],
     "baris": [["Pundi I", 1000000], ["Pundi II", null]],
     "jumlah": true}
Sel pada kolom uang disimpan sebagai bilangan bulat rupiah (atau null bila kosong).
Baris jumlah TIDAK disimpan: selalu dihitung ulang saat ditampilkan.
"""
import json
import re

MAKS_KOLOM = 6
MAKS_BARIS = 100
MAKS_SEL = 120
MAKS_JUDUL_KOLOM = 40
MAKS_UANG = 10**12

_POLA_UANG = re.compile(r"^([0-9]{1,3}(\.[0-9]{3})+|[0-9]+)$")


def parse_uang(teks: str) -> int | None:
    """'Rp 1.500.000' / '1500000' -> 1500000. Kosong -> None. Selain itu ValueError."""
    t = str(teks).strip()
    if t[:2].lower() == "rp":
        t = t[2:]
    t = t.replace(" ", "").replace("\u00a0", "")
    if not t:
        return None
    if not _POLA_UANG.match(t):
        raise ValueError("bukan angka rupiah yang valid")
    n = int(t.replace(".", ""))
    if n > MAKS_UANG:
        raise ValueError("terlalu besar")
    return n


def format_angka(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def format_uang(n: int) -> str:
    return "Rp " + format_angka(n)


def baca_mentah(teks) -> dict | None:
    """Baca JSON kiriman form secara longgar (untuk menampilkan ulang isian saat ada
    galat). Hasil: {"kolom":[{"judul":str,"uang":bool}], "baris":[[str]], "jumlah":bool}."""
    try:
        d = json.loads(teks)
    except (TypeError, ValueError):
        return None
    if not isinstance(d, dict) or not isinstance(d.get("kolom"), list):
        return None
    kolom = []
    for k in d["kolom"][:MAKS_KOLOM + 1]:
        if not isinstance(k, dict):
            return None
        kolom.append({"judul": str(k.get("judul", "")).strip(), "uang": bool(k.get("uang"))})
    baris_in = d.get("baris", [])
    if not kolom or not isinstance(baris_in, list):
        return None
    baris = []
    for b in baris_in[:MAKS_BARIS + 1]:
        if not isinstance(b, list):
            return None
        sel = ["" if x is None else str(x).strip() for x in b[: len(kolom)]]
        sel += [""] * (len(kolom) - len(sel))
        baris.append(sel)
    return {"kolom": kolom, "baris": baris, "jumlah": bool(d.get("jumlah"))}


def validasi(mentah: dict | None, nama_bagian: str) -> tuple[dict | None, list[str]]:
    """Periksa hasil `baca_mentah`. Kembalikan (data siap simpan | None, galat).
    None tanpa galat berarti tabel kosong (bagian diabaikan)."""
    awal = f"Tabel '{nama_bagian}': "
    if mentah is None:
        return None, [awal + "data tabel rusak, muat ulang halaman lalu coba lagi."]
    galat = []
    kolom, baris = mentah["kolom"], mentah["baris"]

    if len(kolom) > MAKS_KOLOM:
        galat.append(awal + f"maksimal {MAKS_KOLOM} kolom.")
    if len(baris) > MAKS_BARIS:
        galat.append(awal + f"maksimal {MAKS_BARIS} baris.")
    if galat:
        return None, galat

    for i, k in enumerate(kolom, start=1):
        if not k["judul"]:
            galat.append(awal + f"judul kolom {i} wajib diisi.")
        elif len(k["judul"]) > MAKS_JUDUL_KOLOM:
            galat.append(awal + f"judul kolom {i} maksimal {MAKS_JUDUL_KOLOM} karakter.")

    # Buang baris yang seluruh selnya kosong.
    baris = [b for b in baris if any(sel for sel in b)]
    if not baris:
        return (None, galat)

    bersih = []
    for no, b in enumerate(baris, start=1):
        baris_baru = []
        for k, sel in zip(kolom, b):
            if len(sel) > MAKS_SEL:
                galat.append(awal + f"baris {no}, kolom '{k['judul']}' maksimal {MAKS_SEL} karakter.")
                baris_baru.append(sel)
            elif k["uang"]:
                try:
                    baris_baru.append(parse_uang(sel))
                except ValueError:
                    galat.append(
                        awal + f"baris {no}, kolom '{k['judul']}' harus angka bulat "
                        "(mis. 1.500.000), tanpa koma atau huruf."
                    )
                    baris_baru.append(None)
            else:
                baris_baru.append(sel)
        bersih.append(baris_baru)

    if mentah["jumlah"]:
        ada_uang = any(k["uang"] for k in kolom)
        ada_teks = any(not k["uang"] for k in kolom)
        if not (ada_uang and ada_teks):
            galat.append(
                awal + "baris jumlah butuh minimal satu kolom teks (untuk label) "
                "dan satu kolom uang."
            )

    if galat:
        return None, galat
    return {"kolom": kolom, "baris": bersih, "jumlah": mentah["jumlah"]}, []


def untuk_form(data: dict | None) -> dict | None:
    """Data tersimpan -> isian form (sel uang diberi titik ribuan)."""
    if not data:
        return None
    baris = []
    for b in data["baris"]:
        baris.append([
            (format_angka(sel) if (k["uang"] and sel is not None) else ("" if sel is None else str(sel)))
            for k, sel in zip(data["kolom"], b)
        ])
    return {"kolom": data["kolom"], "baris": baris, "jumlah": data["jumlah"]}


def _sel_aman(uang: bool, sel):
    """Data dari database tidak boleh membuat halaman error walau isinya janggal."""
    if sel is None:
        return None
    if uang:
        ok = isinstance(sel, int) and not isinstance(sel, bool) and 0 <= sel <= MAKS_UANG
        return sel if ok else None
    return str(sel)


def muat(teks: str | None) -> dict | None:
    """Baca data_tabel dari database. Rusak -> None (tampilan tidak boleh error)."""
    if not teks:
        return None
    try:
        d = json.loads(teks)
        kolom = [{"judul": str(k["judul"]), "uang": bool(k["uang"])} for k in d["kolom"]]
        baris = []
        for b in d["baris"]:
            b = list(b)[: len(kolom)]
            b += [None] * (len(kolom) - len(b))
            baris.append([_sel_aman(k["uang"], sel) for k, sel in zip(kolom, b)])
        return {"kolom": kolom, "baris": baris, "jumlah": bool(d.get("jumlah"))}
    except (ValueError, KeyError, TypeError):
        return None


def simpan_json(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def tampil(teks: str | None) -> dict | None:
    """Siapkan tabel untuk ditampilkan: sel sudah diformat, baris jumlah dihitung."""
    data = muat(teks)
    if data is None:
        return None
    kolom = data["kolom"]
    baris = []
    for b in data["baris"]:
        baris.append([
            ("" if sel is None else format_uang(sel)) if k["uang"] else ("" if sel is None else str(sel))
            for k, sel in zip(kolom, b)
        ])
    jumlah = None
    if data["jumlah"] and any(k["uang"] for k in kolom):
        total = [
            sum(b[i] or 0 for b in data["baris"] if isinstance(b[i], int)) if k["uang"] else None
            for i, k in enumerate(kolom)
        ]
        label_dipasang = False
        jumlah = []
        for k, tot in zip(kolom, total):
            if k["uang"]:
                jumlah.append(format_uang(tot))
            elif not label_dipasang:
                jumlah.append("Jumlah")
                label_dipasang = True
            else:
                jumlah.append("")
    return {"kolom": kolom, "baris": baris, "jumlah": jumlah}