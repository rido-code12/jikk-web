from urllib.parse import urljoin, urlparse

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import select

from app.api.auth import catat_gagal, cek_password, hapus_gagal, terkunci
from app.auth import bp
from app.extensions import db
from app.models import User


def _aman(target):
    """Hanya terima alamat tujuan di situs yang sama (cegah open redirect)."""
    if not target:
        return False
    ref = urlparse(request.host_url)
    test = urlparse(urljoin(request.host_url, target))
    return test.scheme in ("http", "https") and ref.netloc == test.netloc


@bp.route("/masuk", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        # Pembatasan yang sama dengan API: 5 kegagalan per 15 menit untuk pasangan IP + username.
        if terkunci(username):
            flash("Terlalu banyak percobaan masuk yang gagal. Coba lagi dalam 15 menit.", "danger")
            return render_template("auth/login.html"), 429
        user = db.session.scalar(select(User).where(User.username == username))
        benar = cek_password(user, password)  # selalu menghitung hash agar waktu respons seragam
        if user and user.aktif and benar:
            hapus_gagal(username)
            login_user(user)
            tujuan = request.args.get("next")
            return redirect(tujuan if _aman(tujuan) else url_for("main.dashboard"))
        catat_gagal(username)
        flash("Username atau password salah.", "danger")
    return render_template("auth/login.html")


@bp.route("/keluar", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("Anda telah keluar.", "info")
    return redirect(url_for("auth.login"))



@bp.route("/akun/password", methods=["GET", "POST"])
@login_required
def ganti_password():
    if request.method == "POST":
        lama = request.form.get("password_lama", "")
        baru = request.form.get("password_baru", "")
        ulang = request.form.get("password_ulang", "")
        if not current_user.check_password(lama):
            flash("Password lama salah.", "danger")
        elif not 8 <= len(baru) <= 128:
            flash("Password baru harus 8-128 karakter.", "danger")
        elif baru != ulang:
            flash("Konfirmasi password baru tidak sama.", "danger")
        elif baru == lama:
            flash("Password baru harus berbeda dari password lama.", "danger")
        else:
            user = db.session.get(User, current_user.id)
            user.set_password(baru)
            db.session.commit()
            login_user(user)  # perbarui sesi ini; sesi di perangkat lain berakhir
            flash("Password berhasil diganti.", "success")
            return redirect(url_for("main.dashboard"))
        return render_template("auth/ganti_password.html"), 400
    return render_template("auth/ganti_password.html")