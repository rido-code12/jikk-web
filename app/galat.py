"""Halaman galat yang ramah (403, 404, 405, 400 CSRF, 500). Jalur /api/ tetap dilayani handler API."""
from flask import render_template, request
from flask_wtf.csrf import CSRFError

PESAN = {
    400: ("Permintaan tidak dapat diproses", "Ada data yang tidak lengkap atau tidak valid. Kembali ke halaman sebelumnya lalu coba lagi."),
    403: ("Anda tidak punya izin", "Akun Anda tidak boleh membuka halaman ini. Jika menurut Anda ini keliru, hubungi admin gereja."),
    413: ("Berkas terlalu besar", "Ukuran berkas yang dikirim melebihi batas 16 MB. Perkecil berkas lalu coba lagi."),
    404: ("Halaman tidak ditemukan", "Alamat yang Anda buka tidak ada atau datanya sudah dihapus. Periksa kembali alamatnya, atau mulai dari dashboard."),
    405: ("Cara akses tidak diizinkan", "Halaman ini tidak bisa dibuka dengan cara tersebut. Mulai lagi dari dashboard."),
    500: ("Terjadi kesalahan pada sistem", "Permintaan Anda belum berhasil diproses. Coba lagi beberapa saat. Jika terus terjadi, hubungi admin gereja."),
}


def tampil(e, kode=None):
    """Kembalikan halaman galat HTML; untuk /api/ kembalikan bawaan Flask."""
    if request.path.startswith("/api/"):
        return e
    kode = kode or getattr(e, "code", None) or 500
    judul, pesan = PESAN.get(kode, PESAN[500])
    if isinstance(e, CSRFError):
        judul = "Formulir sudah kedaluwarsa"
        pesan = "Halaman formulir terlalu lama terbuka. Muat ulang halaman itu lalu kirim lagi."
    if kode >= 500:
        from app.extensions import db
        try:
            db.session.rollback()
        except Exception:  # noqa: BLE001
            pass
    try:
        return render_template("galat.html", kode=kode, judul=judul, pesan=pesan), kode
    except Exception:  # noqa: BLE001 - basis data mati dsb.: jangan sampai halaman galat ikut galat
        return f"<!doctype html><meta charset=utf-8><title>{judul}</title><h1>{judul}</h1><p>{pesan}</p>", kode


def daftar(app):
    for kode in (400, 403, 413, 500):
        app.register_error_handler(kode, tampil)
    app.register_error_handler(CSRFError, lambda e: tampil(e, 400))
