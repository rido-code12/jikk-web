import os
import re
from datetime import date, datetime, timedelta, timezone


def baca_tanggal(teks):
    """'YYYY-MM-DD' -> date; selain itu None (menolak digit non-ASCII dan tanggal mustahil)."""
    if not (isinstance(teks, str) and teks.isascii() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", teks)):
        return None
    try:
        return date.fromisoformat(teks)
    except ValueError:
        return None


def utcnow():
    """Waktu UTC tanpa tzinfo; dipakai untuk semua cap waktu yang saling dibandingkan."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _offset_jam():
    try:
        return int(os.environ.get("TZ_OFFSET_JAM", "8"))
    except ValueError:
        return 8


def waktu_lokal(nilai):
    """Cap waktu UTC (tanpa tzinfo, seperti yang disimpan basis data) -> waktu setempat gereja.
    Dipakai sebagai filter Jinja: {{ x.diajukan_at|waktu_lokal }}."""
    if nilai is None:
        return None
    return nilai + timedelta(hours=_offset_jam())


def hari_ini():
    """Tanggal hari ini menurut zona waktu gereja (default WITA = UTC+8), bukan zona server.
    Ubah lewat TZ_OFFSET_JAM di .env bila perlu."""
    return (utcnow() + timedelta(hours=_offset_jam())).date()
