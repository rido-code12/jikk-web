import hashlib
import secrets
import time
from functools import wraps

from flask import g, jsonify, request
from sqlalchemy import select
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.models import ApiToken, User
from app.util import utcnow
from datetime import timedelta

MASA_BERLAKU = timedelta(days=60)
MAKS_TOKEN_AKTIF = 10
GAGAL_MAKS = 5
JENDELA_DETIK = 15 * 60
_gagal: dict[tuple, list[float]] = {}
_HASH_PALSU = generate_password_hash("kata-sandi-palsu")


def galat(kode, pesan, status):
    resp = jsonify({"galat": {"kode": kode, "pesan": pesan}})
    resp.status_code = status
    return resp


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


# ---- pembatasan percobaan login (per IP + username, di memori proses) ----------
def _kunci(username):
    return (request.remote_addr or "", username.lower())


def terkunci(username, sekarang=None):
    sekarang = sekarang if sekarang is not None else time.time()
    k = _kunci(username)
    daftar = [t for t in _gagal.get(k, []) if sekarang - t < JENDELA_DETIK]
    _gagal[k] = daftar
    return len(daftar) >= GAGAL_MAKS


def catat_gagal(username, sekarang=None):
    _gagal.setdefault(_kunci(username), []).append(sekarang if sekarang is not None else time.time())


def hapus_gagal(username):
    _gagal.pop(_kunci(username), None)


def cek_password(user, password):
    """Selalu menghitung hash agar waktu respons tidak membocorkan username yang ada."""
    if user is None:
        check_password_hash(_HASH_PALSU, password)
        return False
    return user.check_password(password)


# ---- token ----------------------------------------------------------------------
def buat_token(user, perangkat):
    # buang token kedaluwarsa/dicabut, batasi jumlah token aktif per akun
    sekarang = utcnow()
    for t in db.session.scalars(select(ApiToken).where(ApiToken.user_id == user.id)).all():
        if t.dicabut or t.expires_at <= sekarang:
            db.session.delete(t)
    aktif = db.session.scalars(
        select(ApiToken).where(ApiToken.user_id == user.id).order_by(ApiToken.created_at, ApiToken.id)
    ).all()
    for t in aktif[: max(0, len(aktif) - (MAKS_TOKEN_AKTIF - 1))]:
        db.session.delete(t)
    mentah = secrets.token_urlsafe(32)
    db.session.add(ApiToken(
        user_id=user.id, token_hash=hash_token(mentah), perangkat=perangkat,
        pw_tail=user.password_hash[-12:], expires_at=sekarang + MASA_BERLAKU,
    ))
    db.session.commit()
    return mentah, sekarang + MASA_BERLAKU


def _ambil_token():
    kepala = request.headers.get("Authorization", "")
    bagian = kepala.split(None, 1)
    if len(bagian) != 2 or bagian[0].lower() != "bearer" or not bagian[1].strip():
        return None
    return bagian[1].strip()


def token_required(*izin):
    """Wajib 'Authorization: Bearer <token>' yang sah; pengguna harus punya SEMUA izin yang disebut."""
    def dekorator(view):
        @wraps(view)
        def bungkus(*a, **kw):
            mentah = _ambil_token()
            if not mentah:
                return galat("tidak_terautentikasi", "Token tidak ada.", 401)
            tok = db.session.scalar(select(ApiToken).where(ApiToken.token_hash == hash_token(mentah)))
            sekarang = utcnow()
            if tok is None or tok.dicabut:
                return galat("token_tidak_valid", "Token tidak valid. Silakan masuk lagi.", 401)
            if tok.expires_at <= sekarang:
                return galat("token_kedaluwarsa", "Token sudah kedaluwarsa. Silakan masuk lagi.", 401)
            user = tok.user
            if not user.aktif or user.password_hash[-12:] != tok.pw_tail:
                return galat("token_tidak_valid", "Token tidak valid. Silakan masuk lagi.", 401)
            if not all(user.has_permission(k) for k in izin):
                return galat("dilarang", "Akun ini tidak memiliki izin untuk tindakan ini.", 403)
            if tok.last_used_at is None or sekarang - tok.last_used_at > timedelta(minutes=5):
                tok.last_used_at = sekarang
                db.session.commit()
            g.api_user, g.api_token = user, tok
            return view(*a, **kw)
        return bungkus
    return dekorator
